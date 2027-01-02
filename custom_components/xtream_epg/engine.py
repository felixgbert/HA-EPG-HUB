"""Orchestrierung (blockierend, im Executor ausfuehren):
indexieren -> Kandidaten suchen -> Programme proben -> Mehrheitsentscheid -> XMLTV bauen -> Report.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import time
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any

from . import catalog
from .consensus import UPCOMING, Decision, agree, decide, mark_copies, probe_sources
from .debug import write_debug
from .matcher import (COUNTRY_CODES, OutChannel, ProviderChannel, Suggester, classify, clean_epg_id, clean_name, country_hint,
                      family, find_candidates, infer_source_countries, name_keys, plain_text, split_prefix, shared_junk_ids)
from .events import EVENT_LENGTH, parse_event, parse_undated, programmes, undated_programmes, when_label
from .sports import Enricher, FixtureIndex, guess_sport, league_from_text
from .util import dump_json
from .xmltv import build_xmltv, index_source

_LOGGER = logging.getLogger(__name__)
# (Phase, Anteil 0..1, Text[, Live-Zaehler fuers Panel])
Progress = Callable[..., None]
MAX_SUGGEST = 30000
# Stand der Zuordnungsregeln: erhoehen, wenn sich Zuordnungen aendern sollen. Der naechste Start rechnet dann alles neu,
# sichert den bisherigen Stand (…_zuordnung_vorher.json) und haelt fest, was sich geaendert hat (…_korrekturen.json).
MATCH_RULES = 3
# FAST-/Streaming-Dienste: dieselben Kanaele weltweit mit gleichem Programm (auslaendisches EPG bei exaktem Treffer)
FAST_RE = re.compile(r"\b(?:prime(?: video)?|joyn|pluto(?: ?tv)?|samsung(?: tv plus)?|rakuten|roku|tubi|plex|xumo|"
                     r"freevee|lg channels|fast|wedo ?tv)\b")


def run_build(
    *,
    channels: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    overrides: dict[str, str],
    opts: dict[str, Any],
    out_path: str,
    gz_path: str,
    report_path: str,
    categories: list[list[str]] | None = None,
    excluded_categories: set[str] | frozenset[str] | None = None,
    progress: Progress | None = None,
    now: datetime | None = None,
    debug_path: str | None = None,
    meta: dict[str, Any] | None = None,
    fixtures: dict[str, list] | None = None,
    configured_urls: list[str] | None = None,
    work_dir: str | None = None,
) -> dict[str, Any]:
    """`sources`: Dicts mit mindestens `path` und `name`; alle weiteren Schluessel landen in den Quellen-Statistiken.

    `fixtures`: Spielplaene (sports.fetch_fixtures) - damit werden allgemeine Sporttitel um die Paarung ergaenzt."""
    # Arbeitsordner fuer die verkleinerten Quellen (nur Programme der Kandidaten), wird immer wieder geloescht
    work = work_dir or os.path.dirname(os.path.abspath(out_path))
    _remove_stale_slim(work)
    slim_dir = None
    if opts.get("slim", True):
        try:
            slim_dir = tempfile.mkdtemp(prefix=SLIM_PREFIX, dir=work)
        except OSError as err:  # z. B. schreibgeschuetzt - dann wie bisher ohne Arbeitsdateien
            _LOGGER.debug("Kein Arbeitsordner fuer verkleinerte Quellen: %s", err)
    try:
        return _run_build(channels=channels, sources=sources, overrides=overrides, opts=opts, out_path=out_path,
                          gz_path=gz_path, report_path=report_path, categories=categories,
                          excluded_categories=excluded_categories, progress=progress, now=now, debug_path=debug_path,
                          meta=meta, fixtures=fixtures, configured_urls=configured_urls, slim_dir=slim_dir)
    finally:
        if slim_dir:
            shutil.rmtree(slim_dir, ignore_errors=True)


SLIM_PREFIX = "xepg-slim-"
SLIM_STALE_SECONDS = 6 * 3600


def _remove_stale_slim(folder: str) -> None:
    """Arbeitsordner eines abgebrochenen Laufs (Absturz, Stromausfall) entfernen - laufende Builds sind juenger."""
    cutoff = time.time() - SLIM_STALE_SECONDS
    try:
        for name in os.listdir(folder):
            full = os.path.join(folder, name)
            if name.startswith(SLIM_PREFIX) and os.path.isdir(full) and os.path.getmtime(full) < cutoff:
                shutil.rmtree(full, ignore_errors=True)
    except OSError:
        pass


def _run_build(*, channels, sources, overrides, opts, out_path, gz_path, report_path, categories,
               excluded_categories, progress, now, debug_path, meta, fixtures, configured_urls, slim_dir):
    now = now or datetime.now(timezone.utc)
    prog: Progress = progress or (lambda *a: None)
    lo = now - timedelta(days=int(opts.get("days_past", 1)))
    hi = now + timedelta(days=int(opts.get("days_ahead", 7)))
    files = {i: s["path"] for i, s in enumerate(sources)}
    labels = {i: s["name"] for i, s in enumerate(sources)}
    timings: dict[str, float] = {}
    t0 = time.monotonic()

    def lap(name: str) -> None:
        nonlocal t0
        now_t = time.monotonic()
        timings[name] = round(now_t - t0, 1)
        t0 = now_t

    # 1. Kanallisten der Quellen
    indexes, src_stats = [], []
    src_channels = 0
    for i, src in enumerate(sources):
        prog("index", i / len(sources), src["name"], {"step": [i + 1, len(sources)], "source_channels": src_channels})
        idx = index_source(src["path"], i, src["name"])
        idx.provider = src.get("kind") == "provider"
        src_channels += len(idx.ids)
        indexes.append(idx)
        src_stats.append({**{k: v for k, v in src.items() if k != "path"}, "channels": len(idx.ids),
                          "size_mb": round(os.path.getsize(src["path"]) / 1048576, 1)})
    infer_source_countries(indexes)  # Quellen ohne Laenderangaben (guiaiptv) bekommen ihr Land
    lap("index")
    prog("index", 1.0, "", {"run": {"source_channels": src_channels}})

    # 2. Kandidaten in jeder Quelle (ausgeschlossene Kategorien werden gar nicht erst gesucht)
    excluded = set(excluded_categories or ())
    cat_names = {str(cid): name for cid, name in (categories or [])}
    included = [i for i, c in enumerate(channels) if str(c.get("cat") or "") not in excluded]
    prog("match", 0, f"{len(included)} Kanäle", {"run": {"included": len(included)}})
    cat_hint = {cid: split_prefix(name)[0] or "" for cid, name in cat_names.items()}  # "DE| PRIME" -> de
    provider = [
        ProviderChannel(c.get("id"), c.get("name") or "", c.get("epg") or "", c.get("icon") or "",
                        cat_hint.get(str(c.get("cat") or ""), ""))
        for c in (channels[i] for i in included)
    ]
    kinds = [classify(channels[i].get("name") or "", cat_names.get(str(channels[i].get("cat") or ""), ""))
             for i in included]
    junk_ids = shared_junk_ids(provider, kinds)
    prefer = COUNTRY_CODES.get(str(opts.get("country") or "").lower())  # Land der HA-Installation ("DE" -> de)
    groups, assign = find_candidates(
        provider, indexes, overrides, bool(opts.get("fuzzy", True)), float(opts.get("fuzzy_threshold", 0.9)),
        kinds=kinds, junk=junk_ids, prefer=prefer,
    )
    for n, gi in enumerate(assign):  # FAST-Sender: Kategorie oder Name nennt den Dienst
        ch = channels[included[n]]
        if not groups[gi].fast and FAST_RE.search(plain_text(f"{cat_names.get(str(ch.get('cat') or ''), '')} "
                                                             f"{ch.get('name') or ''}")):
            groups[gi].fast = True
    lap("match")
    prog("match", 1.0, "", {"run": {"groups": len(groups), "candidates": sum(len(g.cands) for g in groups)}})

    # 3. Programme aller Kandidaten proben (Anzahl + naechste 3 Sendungen)
    probe_ids: dict[int, set[str]] = {}
    for g in groups:
        for si, lid in g.cands:
            probe_ids.setdefault(si, set()).add(lid)
    slim: dict[int, tuple[str, frozenset[str]]] = {}
    max_shift = max((g.shift for g in groups), default=0)  # Timeshift-Kanaele brauchen aeltere Sendungen
    probes = probe_sources(files, probe_ids, now, lo, hi, prog, labels, slim_dir=slim_dir, slim_out=slim,
                           slim_lo=lo - timedelta(seconds=max_shift))

    def display_key(si: int, lid: str) -> str:
        idx = indexes[si]
        cid = idx.ids.get(lid, lid)
        return family(idx.display.get(cid) or cid.rsplit(".", 1)[0]) or cid.lower()

    copies = mark_copies(probes, display_key)
    lap("probe")

    # 4. Entscheidung je Gruppe; Gruppen mit gleicher Ziel-ID werden zusammengefuehrt
    prog("decide", 0, f"{len(groups)} EPG-Kanäle", {"step": [0, len(groups)]})
    split_quality(groups, assign, probes)
    decisions: list[Decision] = [decide(g, probes) for g in groups]

    # Vorschlaege ("aehnliche Kanaele") fuer echte Kanaele ohne jeden Treffer - nur Anzeige im Panel
    suggestions: dict[int, list] = {}
    # Echte Kanaele zuerst, danach Events/PPV (haben manchmal doch EPG, z. B. Magenta Sport PPV)
    todo = [gi for gi, (g, d) in enumerate(zip(groups, decisions)) if g.kind == "channel" and not d.chosen]
    todo += [gi for gi, (g, d) in enumerate(zip(groups, decisions)) if g.kind == "event" and not d.chosen]
    if todo:
        prog("decide", 0.3, f"Vorschläge für {len(todo)} Kanäle",
             {"step": [0, len(todo)], "run": {"with_match": sum(1 for d in decisions if d.chosen)}})
        sug = Suggester(indexes)
        for n, gi in enumerate(todo[:MAX_SUGGEST]):
            res = sug.suggest(groups[gi].names)
            if res:
                suggestions[gi] = [[si, cid, indexes[si].display.get(cid, ""), score] for si, cid, score in res]
            if n % 2000 == 0:
                prog("decide", 0.3 + 0.7 * n / len(todo), f"Vorschläge {n}/{len(todo)}", {"step": [n, len(todo)]})
        del sug
    lap("decide")
    out_by_id: dict[str, OutChannel] = {}
    group_out: list[str] = [""] * len(groups)
    # Gruppen mit eigener Anbieter-ID zuerst: ihnen gehoert diese ID in der Ausgabe
    for gi in sorted(range(len(groups)), key=lambda i: not groups[i].epg_id):
        g, d = groups[gi], decisions[gi]
        if g.kind == "header":  # Trennzeilen kommen nicht ins EPG
            continue
        out_id = g.epg_id or (d.chosen[0].src_id if d.chosen else f"xtream.{g.stream_ids[0]}")
        if g.shift and d.chosen and not g.epg_id:
            out_id = f"{out_id}+{g.shift // 3600}h"  # eigene ID: das unverschobene EPG gehoert dem Hauptsender
        oc = out_by_id.get(out_id.lower())
        chosen = {c.key for c in d.chosen}
        if oc is not None and (not chosen or not oc.cands or d.chosen[0].key not in {c.key for c in oc.cands}
                               or oc.shift != (g.shift if d.chosen else 0)):
            # Gleiche Ziel-ID, aber andere Quellen: eigener Sender mit eigener ID - sonst fuellen die Quellen des
            # einen die Luecken des anderen
            base, n = f"{out_id}@{g.hint or g.stream_ids[0]}", 2
            out_id = base
            while out_id.lower() in out_by_id:
                out_id, n = f"{base}-{n}", n + 1
            oc = None
        if oc is None:
            oc = out_by_id[out_id.lower()] = OutChannel(id=out_id, shift=g.shift if d.chosen else 0)
        for n in g.names:
            if n not in oc.names:
                oc.names.append(n)
        if not oc.cands:
            oc.cands = sorted(d.chosen, key=lambda c: c.source_idx)
        if not oc.icon:
            oc.icon = g.icon
        group_out[gi] = oc.id
    out_channels = list(out_by_id.values())
    for oc in out_channels:
        if oc.cands:
            first = oc.cands[0]
            disp = indexes[first.source_idx].display.get(first.src_id)
            if disp and disp not in oc.names:
                oc.names.append(disp)
            if not oc.icon:
                oc.icon = next((ic for c in oc.cands if (ic := indexes[c.source_idx].icons.get(c.src_id))), "")

    # 4b. Events/PPV ohne Treffer: EPG aus dem Kanalnamen ("LIVE | A - B | Fri 18 Dec 14:50 CET | DE: DYN PPV 1")
    extra, event_info, event_log = _event_programmes(groups, decisions, group_out, out_by_id, opts, now, lo, hi,
                                                     fixtures)

    # 5. XMLTV bauen (nur gewaehlte Kandidaten; Folgequellen fuellen Luecken)
    wanted: dict[int, dict[str, list[str]]] = {}
    for oc in out_channels:
        for c in oc.cands:
            wanted.setdefault(c.source_idx, {}).setdefault(c.src_id.lower(), []).append(oc.id)
    enricher = Enricher(fixtures) if fixtures else None
    # Verkleinerte Quelle nur, wenn sie ALLE hier benoetigten Kanaele enthaelt - sonst wie bisher das Original
    build_files = {si: slim[si][0] if si in slim and set(wanted.get(si, ())) <= slim[si][1] else path
                   for si, path in files.items()}
    slim_used = sum(1 for si in wanted if build_files[si] != files[si])
    build = build_xmltv(out_path, gz_path, out_channels, build_files, wanted, now,
                        int(opts.get("days_past", 1)), int(opts.get("days_ahead", 7)),
                        progress=prog, labels=labels, transform=enricher, extra=extra,
                        shifts={oc.id: oc.shift for oc in out_channels if oc.shift})
    lap("build")

    # 6. Statistik + Report
    matched_per_source = Counter(c.source_idx for oc in out_channels for c in oc.cands)
    # Kanaele, die nur diese Quelle mit EPG versorgt (fuer automatische Quellen: bringt sie etwas Neues?)
    only_source = Counter(next(iter(ids)) for oc in out_channels
                          if oc.id in build["with_epg"] and len(ids := {c.source_idx for c in oc.cands}) == 1)
    for i, st in enumerate(src_stats):
        st["programmes_used"] = build["per_source"].get(i, 0)
        st["matched"] = matched_per_source.get(i, 0)
        st["exclusive"] = only_source.get(i, 0)
        why_count = Counter(why for d in decisions for c, why in d.rejected if c.source_idx == i)
        st["empty_hits"] = why_count.get("empty", 0)
        st["placeholder_hits"] = why_count.get("placeholder", 0)
        st["copy_hits"] = why_count.get("copy", 0)

    with_epg = build["with_epg"]
    unmatched = [{"id": oc.id, "name": oc.names[0] if oc.names else ""} for oc in out_channels if not oc.cands]
    # Abdeckung nur ueber "echte" Kanaele: Events/PPV/24-7/Radio haben meist gar kein EPG
    kind_of: dict[str, str] = {}
    for g, out_id in zip(groups, group_out):
        if out_id and kind_of.get(out_id) != "channel":
            kind_of[out_id] = g.kind
    relevant = [oc.id for oc in out_channels if kind_of.get(oc.id) == "channel"]
    relevant_epg = sum(1 for oid in relevant if oid in with_epg)
    no_prog = [{"id": oc.id, "name": oc.names[0] if oc.names else ""}
               for oc in out_channels if oc.cands and oc.id not in with_epg]
    total = len(out_channels)
    kind_count = Counter(kinds)
    summary = {
        "provider_channels": len(channels),
        "included_channels": len(included),
        "excluded_channels": len(channels) - len(included),
        "header_channels": kind_count.get("header", 0),
        "event_channels": kind_count.get("event", 0),
        "unique_channels": total,
        "relevant_channels": len(relevant),
        "matched": total - len(unmatched),
        "with_epg": len(with_epg),
        "coverage": round(100 * relevant_epg / len(relevant), 1) if relevant else 0.0,
        "coverage_all": round(100 * len(with_epg) / total, 1) if total else 0.0,
        "by_method": dict(Counter(oc.cands[0].method for oc in out_channels if oc.cands)),
        "confidence": dict(Counter(d.confidence for g, d in zip(groups, decisions) if g.kind != "header")),
        "timeshifted": sum(1 for oc in out_channels if oc.shift),
        "programmes": build["programmes"],
        "invalid_programmes": build["invalid"],  # kaputte Eintraege in Quellen, uebersprungen
        "slim_sources": [slim_used, len(wanted)],  # Build aus verkleinerten Quellen / Quellen mit Treffern
        "sources": src_stats,
        "unmatched_count": len(unmatched),
        "sports_enriched": enricher.count if enricher else 0,
        "sports_matches": sum(len(v) for v in (fixtures or {}).values()),
        "events_generated": len(extra),
        "events_without": dict(Counter(why for _n, why, _t in event_log if why)),
        "missing_sources": _missing_sources(provider, kinds, assign, group_out, with_epg,
                                            [cat_names.get(str(channels[i].get("cat") or ""), "") for i in included],
                                            indexes, sources, configured_urls),
        "unmatched_sample": [u["name"] or u["id"] for u in unmatched[:40]],
        "report_file": report_path,
        "match_rules": MATCH_RULES,
    }

    def cand_row(c, reason: str | None = None) -> list:
        p = probes.get(c.key)
        nxt = [[ts, title[:60]] for ts, title in p.upcoming()] if p else []
        return [c.source_idx, c.src_id, c.method, p.count if p else 0, nxt, reason or ""]

    epg_detail: dict[str, dict[str, Any]] = {}
    for gi, (g, d, out_id) in enumerate(zip(groups, decisions, group_out)):
        if not out_id:
            continue
        e = epg_detail.setdefault(out_id, {"m": [], "r": [], "c": d.confidence, "v": list(d.votes),
                                           "ov": g.override or "", **({"amb": 1} if g.ambiguous else {}), "p": build["per_channel"].get(out_id, {}),
                                           "q": _search_terms(g), "s": suggestions.get(gi, []),
                                           "sp": sorted(build["enriched"].get(out_id, []))[:40]})
        seen = {(r[0], r[1].lower()) for r in e["m"] + e["r"]}
        e["m"] += [cand_row(c) for c in d.chosen if c.key not in seen]
        e["r"] += [cand_row(c, why) for c, why in d.rejected if c.key not in seen]

    for out_id, info in event_info.items():
        if out_id in epg_detail:
            epg_detail[out_id].update(info)

    detail = {
        "source_names": [s["name"] for s in sources],
        "categories": categories or [],
        "channels": _channel_rows(channels, included, assign, kinds, group_out, groups),
        "epg": epg_detail,
        "format": 2,
    }
    try:
        corrections = record_corrections(report_path, detail)
    except Exception:  # noqa: BLE001 - nur Dokumentation, darf den Lauf nie scheitern lassen
        _LOGGER.exception("Korrigierte Zuordnungen nicht festgehalten")
        corrections = {}
    if corrections:
        summary["corrections"] = {k: v for k, v in corrections.items() if k != "items"}
    tmp = f"{report_path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            dump_json({**summary, "unmatched": unmatched, "matched_without_programmes": no_prog, **detail}, fh)
        os.replace(tmp, report_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    lap("report")

    if debug_path:
        try:
            write_debug(debug_path, {
                "summary": summary, "groups": groups, "decisions": decisions, "group_out": group_out,
                "channels": channels, "included": included, "kinds": kinds, "assign": assign,
                "indexes": indexes, "probes": probes, "suggestions": suggestions, "with_epg": with_epg,
                "cat_names": cat_names, "source_names": [s["name"] for s in sources], "excluded": excluded,
                "opts": opts, "timings": timings, "meta": meta, "override_count": len(overrides or {}),
                "junk_ids": junk_ids, "copies": copies,
                "sports_samples": enricher.samples if enricher else [],
                "sports_skipped": dict(enricher.skipped) if enricher else {},
                "sports_skip_samples": enricher.skip_samples if enricher else {},
                "sports_leagues": {k: len(v) for k, v in (fixtures or {}).items()},
                "corrections": corrections,
                "enriched": build["enriched"], "now": now, "event_log": event_log,
            })
        except Exception:  # noqa: BLE001 - Debug darf den Build nie scheitern lassen
            _LOGGER.exception("Debug-Report konnte nicht geschrieben werden")
    return summary


CORRECTIONS_SHOWN = 400


def _aux_path(report_path: str, name: str) -> str:
    return f"{report_path.removesuffix('.json').removesuffix('_report')}_{name}.json"


def _load(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _store(path: str, data: dict[str, Any]) -> None:
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            dump_json(data, fh)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _links(report: dict[str, Any]) -> dict[str, tuple[str, str, tuple[str, ...]]]:
    """Stream-ID -> (Name, Ausgabe-ID, verwendete Quell-Kanaele)."""
    names = report.get("source_names") or []
    epg = report.get("epg") or {}
    used = {out: tuple(f"{names[m[0]] if m[0] < len(names) else m[0]}: {m[1]}" for m in e.get("m") or [])
            for out, e in epg.items()}
    return {str(c.get("sid")): (c.get("name") or "", c.get("out") or "", used.get(c.get("out"), ()))
            for c in report.get("channels") or [] if c.get("k") == "channel" and c.get("out")}


def record_corrections(report_path: str, detail: dict[str, Any]) -> dict[str, Any]:
    """Umstellung auf neue Zuordnungsregeln: bisherigen Stand sichern und vergleichen. In spaeteren Laeufen mit denselben
    Regeln bleibt das Ergebnis der Umstellung stehen. Zuordnungen werden nie von Hand umgeschrieben - sie entstehen in
    jedem Lauf neu; die Sicherung zeigt den alten Stand, manuelle Zuordnungen bleiben unangetastet."""
    path = _aux_path(report_path, "korrekturen")
    known = _load(path)
    if known.get("rules") == MATCH_RULES:
        return known if "items" in known else {}
    old_report = _load(report_path)
    if not old_report.get("channels") or old_report.get("match_rules") == MATCH_RULES:
        # nichts zu vergleichen (Neuinstallation): merken, sonst laedt jeder Lauf den grossen alten Report ganz ein
        _store(path, {"rules": MATCH_RULES})
        return {}
    old, new = _links(old_report), _links(detail)
    del old_report
    _store(_aux_path(report_path, "zuordnung_vorher"), {"rules": MATCH_RULES - 1, "channels": old})
    shared_old: dict[str, set[str]] = {}
    for sid, (_n, out, _m) in old.items():
        shared_old.setdefault(out, set()).add(sid)
    now_split = {out for out, sids in shared_old.items() if len({new[s][1] for s in sids if s in new}) > 1}
    items: dict[tuple, int] = {}
    for sid, (name, out, used) in old.items():
        now = new.get(sid)
        if now is None or not used or set(u.lower() for u in used) & set(u.lower() for u in now[2]):
            continue  # weiterhin derselbe Quell-Kanal
        kind = ("getrennt" if out in now_split else "anderer Kanal") if now[2] else "ohne EPG"
        key = (name, used[0], now[2][0] if now[2] else "", kind)
        items[key] = items.get(key, 0) + 1
    result = {"rules": MATCH_RULES, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "channels": sum(items.values()),
              "kinds": dict(Counter(k[3] for k, n in items.items() for _ in range(n))),
              "items": [list(k) for k in items]}
    _store(path, result)
    return result


def _event_programmes(groups, decisions, group_out, out_by_id, opts, now, lo, hi, fixtures=None):
    """-> (Programme je Ausgabe-ID, Panel-Info je Ausgabe-ID, [(Name, Grund oder "", Titel)] fuer den Debug-Report)."""
    extra: dict[str, list[tuple]] = {}
    info: dict[str, dict] = {}
    log: list[tuple[str, str, str]] = []
    if not opts.get("event_epg", True):
        return extra, info, log
    local = str(opts.get("tz") or "Europe/Berlin")
    index = FixtureIndex(fixtures)

    def panel(items: list[tuple]) -> dict:
        return {"g": [[int(it[0].timestamp()), int(it[1].timestamp()), it[2], it[3]] for it in items]}

    for g, d, out_id in zip(groups, decisions, group_out):
        if g.kind != "event" or d.chosen or not out_id or out_id in info or not g.names:
            continue
        oc = out_by_id.get(out_id.lower())
        if oc is None or oc.cands:  # Ausgabe-ID hat schon echtes EPG
            continue
        name = g.names[0]
        ev, why = parse_event(name, now, local)
        undated = False
        fx = None
        if ev is None and why == "kein Termin im Namen":
            ev = parse_undated(name)
            if ev is not None:
                # Termin aus dem Spielplan (beide Teams, naechstes Spiel um jetzt), sonst "Sendezeit unbekannt"
                fx = _nearest_fixture(index, f"{ev.title} {ev.sub}", now, lo, hi)
                if fx:
                    ev.start = fx[0].kickoff
                else:
                    undated = True
        if ev is None:
            info[out_id] = {"x": why}
            log.append((name, why, ""))
            continue
        sport, league = sport_and_league(index, f"{ev.title} {ev.sub}", name, ev.start, fx)
        tag = f" [{' · '.join(x for x in (sport, league) if x)}]" if sport or league else ""
        if undated:
            items = undated_programmes(ev, now, lo, hi, sport, league)
            if items:
                extra[out_id], info[out_id] = items, panel(items)
                log.append((name, "", f"Zeit unbekannt: {ev.title}{tag}"))
            continue
        items = programmes(ev, lo, hi, local, sport, league)
        if items:
            extra[out_id], info[out_id] = items, panel(items)
            log.append((name, "", f"{when_label(ev.start, local)} {ev.title}{tag}"))
            continue
        why = "Termin vorbei" if ev.start < now else "Termin nach dem EPG-Zeitraum"
        info[out_id] = {"x": f"{why} ({when_label(ev.start, local)}) – der Anbieter hat den Namen noch nicht aktualisiert"
                        if ev.start < now else f"{why} ({when_label(ev.start, local)})"}
        log.append((name, why, ""))
    return extra, info, log


_NO_FOOTBALL = re.compile(r"\bdyn\b", re.I)  # Dyn zeigt Handball, Basketball, Eishockey, Volleyball ...


def sport_and_league(index: FixtureIndex, text: str, name: str, start, fx=None) -> tuple[str, str]:
    """Sportart und Wettbewerb eines Events - in dieser Reihenfolge, die erste sichere Quelle gewinnt:
    1. Spielplan: Paarung zum Termin (oder irgendwann in den geladenen Wochen - Teams gehoeren zur Liga),
    2. Wettbewerb im Namen ("Investec Champions Cup" -> Rugby),
    3. ein bekanntes Team (alle Treffer dieselbe Sportart), 4. Stichworte ("Basketball Löwen" -> Basketball)."""
    word = guess_sport(name)
    strong = word if word and word != "Fußball" else ""  # "Handball", "HSG", "Slalom" im Namen: eindeutig
    if fx is None and start is not None:
        fx = index.find(text, start, timedelta(hours=6))
    fx = fx or index.find(text, start)
    if fx and (not strong or fx[2] == strong):
        return fx[2], fx[1]
    league, sport = league_from_text(name)
    if strong:
        return strong, league if sport in ("", strong) else ""
    # Staedtenamen ("Hamburg", "Magdeburg") verraten keine Sportart - bei Dyn (kein Fussball) nicht raten
    guess = sport or index.sport_of(text) or word
    return ("" if guess == "Fußball" and _NO_FOOTBALL.search(name) else guess), league


def _nearest_fixture(fixtures, text: str, now, lo, hi):
    """Spiel zu einem Titel ohne Termin: erst nahe jetzt suchen, dann bis zum Ende des EPG-Zeitraums.
    Nur laufende oder kommende Spiele - ein vergangenes Hinspiel derselben Teams waere ein falscher Termin."""
    index = fixtures if isinstance(fixtures, FixtureIndex) else FixtureIndex(fixtures)
    hits = [h for h in index.matches(text) if h[0].kickoff + EVENT_LENGTH > now and h[0].kickoff < hi]
    if not hits:
        return None
    span = max(hi - now, timedelta(hours=1))
    for window in (timedelta(hours=6), timedelta(hours=24), timedelta(hours=72), span):
        near = [h for h in hits if abs(h[0].kickoff - now) <= min(window, span)]
        if near:
            return min(near, key=lambda h: abs(h[0].kickoff - now))
    return None


MIN_GAP = 15  # erst ab so vielen Kanaelen ohne EPG lohnt eine Empfehlung


def _missing_sources(provider, kinds, assign, group_out, with_epg, cat_of, indexes, sources,
                     configured_urls=None) -> list[dict]:
    """Welche Laender/Dienste haben die meisten Kanaele ohne EPG - und welche freie Quelle wuerde helfen?"""
    def same(u: str) -> str:  # "epg-us.xml" und "epg-us.xml.gz" sind dieselbe Quelle
        u = str(u).strip().lower()
        return u[:-3] if u.endswith(".gz") else u

    configured = {same(u) for u in [*(configured_urls or ()), *(s.get("source") for s in sources)] if u}
    suffix_count: Counter = Counter()
    for idx in indexes:
        suffix_count.update(cid.rsplit(".", 1)[1].lower() for cid in idx.ids if "." in cid)
    stats: dict[str, Counter] = {}
    seen: set[tuple[str, int]] = set()
    for n, ch in enumerate(provider):
        if kinds[n] != "channel":
            continue
        gi = assign[n]
        if not group_out[gi]:
            continue
        ok = group_out[gi] in with_epg
        cc = country_hint(ch.name, clean_epg_id(ch.epg_id).lower(), ch.hint) or ""
        keys = [cc] if cc else []
        text = plain_text(f"{cat_of[n]} {ch.name}")
        for skey, _label, rx, scc, _urls in catalog.SERVICES:
            if (scc is None or scc == cc) and rx.search(text):
                keys.append(f"svc:{skey}")
                break
        for k in keys:
            if (k, gi) in seen:
                continue
            seen.add((k, gi))
            c = stats.setdefault(k, Counter())
            c["total"] += 1
            c["missing"] += not ok
    services = {f"svc:{k}": (label, urls) for k, label, _rx, _cc, urls in catalog.SERVICES}
    out = []
    for key, c in stats.items():
        if c["missing"] < MIN_GAP:
            continue
        if key in services:
            label, urls = services[key]
            kind, have = "service", None
        else:
            label, urls, kind = catalog.country_name(key), catalog.country_urls(key), "country"
            have = sum(suffix_count.get(sfx, 0) for sfx in catalog.id_suffixes(key))
        out.append({"key": key, "label": label, "kind": kind, "missing": c["missing"], "total": c["total"],
                    "source_channels": have,
                    "urls": [{"url": u, "configured": same(u) in configured} for u in urls]})
    out.sort(key=lambda e: -e["missing"])
    return out[:20]


def _channel_rows(channels, included, assign, kinds, group_out, groups=()) -> list[dict[str, Any]]:
    """Alle Provider-Kanaele fuer das Panel; k = channel | event | header | excluded."""
    pos = {ci: n for n, ci in enumerate(included)}
    rows = []
    for ci, c in enumerate(channels):
        row = {"sid": c.get("id"), "name": c.get("name") or "", "cat": str(c.get("cat") or ""),
               "epg": c.get("epg") or "", "out": "", "k": "excluded"}
        n = pos.get(ci)
        if n is not None:
            row["out"] = group_out[assign[n]]
            row["k"] = kinds[n]
            if groups and groups[assign[n]].variant:
                row["sep"] = groups[assign[n]].variant  # eigener Sender trotz gleichem Namen (HD-Fassung)
            if groups and groups[assign[n]].hint:
                row["cc"] = groups[assign[n]].hint
        rows.append(row)
    return rows


_HD_NAME_RE = re.compile(r"(?<![a-z0-9])(?:hd|fhd|uhd|4k|8k|hevc|720p|1080p|2160p|3840p)(?![a-z0-9])", re.I)


def is_hd_name(name: str) -> bool:
    return bool(_HD_NAME_RE.search(unicodedata.normalize("NFKC", name)))


def split_quality(groups, assign, probes) -> int:
    """"SPORT1" und "SPORT1 HD" sind fast immer derselbe Sender in anderer Bildqualitaet. Fuehrt aber eine Quelle beide
    als zwei Kanaele MIT VERSCHIEDENEM Programm, sind es zwei Sender: dann bekommt jeder die passende Fassung.
    Aendert groups/assign -> Anzahl getrennter Gruppen."""
    split = 0
    for gi in range(len(groups)):
        g = groups[gi]
        if g.kind != "channel" or g.epg_id or g.override or g.shift or len(g.cands) < 2:
            continue
        pairs: dict[int, dict[bool, list]] = {}
        for c in g.cands.values():
            p = probes.get(c.key)
            if c.method == "name" and not c.foreign and p and p.real >= 4:
                hd = bool(re.search(r"(?:^|[ ._(-])hd(?:$|[ ._)-])", c.src_id, re.I))
                pairs.setdefault(c.source_idx, {}).setdefault(hd, []).append(c)
        differ = [v for v in pairs.values() if len(v) == 2
                  and v[True][0].country == v[False][0].country
                  and not any(agree(probes[a.key].upcoming(UPCOMING), probes[b.key].upcoming(UPCOMING))
                              for a in v[True] for b in v[False])]
        if not differ:
            continue
        drop = {hd: {c.key for v in differ for c in v[not hd]} for hd in (True, False)}
        members = {hd: [m for m in g.members if is_hd_name(m[1]) is hd] for hd in (True, False)}
        parts = [hd for hd in (False, True) if members[hd]]
        for hd in parts[1:]:  # HD-Sender in eine eigene Gruppe
            moved = set(m[0] for m in members[hd])
            new = replace(g, members=members[hd], names=_names_of(members[hd]), variant="hd",
                          stream_ids=[sid for sid, m in zip(g.stream_ids, g.members) if m[0] in moved],
                          cands={k: c for k, c in g.cands.items() if k not in drop[hd]})
            g.stream_ids = [sid for sid, m in zip(g.stream_ids, g.members) if m[0] not in moved]
            g.members = members[False]
            g.names = _names_of(g.members)
            groups.append(new)
            for ci in moved:
                assign[ci] = len(groups) - 1
            split += 1
        g.cands = {k: c for k, c in g.cands.items() if k not in drop[parts[0]]}
    return split


def _names_of(members) -> list[str]:
    return list(dict.fromkeys(n for _, name in members for n in (name, clean_name(name)) if n))


def _search_terms(g) -> list[str]:
    """Wonach gesucht wurde (fuer die Diagnose im Panel)."""
    terms: list[str] = []
    if g.epg_id:
        terms.append(g.epg_id)
    for n in g.names[:2]:
        for k in name_keys(n):
            if k not in terms:
                terms.append(k)
    return terms[:6]
