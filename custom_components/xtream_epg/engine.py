"""Orchestrierung (blockierend, im Executor ausfuehren):
indexieren -> Kandidaten suchen -> Programme proben -> Mehrheitsentscheid -> XMLTV bauen -> Report.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from .consensus import Decision, decide, mark_copies, probe_sources
from .debug import write_debug
from .matcher import (OutChannel, ProviderChannel, Suggester, classify, family, find_candidates, name_keys,
                      split_prefix, shared_junk_ids)
from .xmltv import build_xmltv, index_source

_LOGGER = logging.getLogger(__name__)
Progress = Callable[[str, float, str], None]
MAX_SUGGEST = 30000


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
) -> dict[str, Any]:
    """`sources`: Dicts mit mindestens `path` und `name`; alle weiteren Schluessel landen in den Quellen-Statistiken."""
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
    for i, src in enumerate(sources):
        prog("index", i / len(sources), src["name"])
        idx = index_source(src["path"], i, src["name"])
        indexes.append(idx)
        src_stats.append({**{k: v for k, v in src.items() if k != "path"}, "channels": len(idx.ids),
                          "size_mb": round(os.path.getsize(src["path"]) / 1048576, 1)})
    lap("index")

    # 2. Kandidaten in jeder Quelle (ausgeschlossene Kategorien werden gar nicht erst gesucht)
    excluded = set(excluded_categories or ())
    cat_names = {str(cid): name for cid, name in (categories or [])}
    included = [i for i, c in enumerate(channels) if str(c.get("cat") or "") not in excluded]
    prog("match", 0, f"{len(included)} Kanäle")
    cat_hint = {cid: split_prefix(name)[0] or "" for cid, name in cat_names.items()}  # "DE| PRIME" -> de
    provider = [
        ProviderChannel(c.get("id"), c.get("name") or "", c.get("epg") or "", c.get("icon") or "",
                        cat_hint.get(str(c.get("cat") or ""), ""))
        for c in (channels[i] for i in included)
    ]
    kinds = [classify(channels[i].get("name") or "", cat_names.get(str(channels[i].get("cat") or ""), ""))
             for i in included]
    junk_ids = shared_junk_ids(provider, kinds)
    groups, assign = find_candidates(
        provider, indexes, overrides, bool(opts.get("fuzzy", True)), float(opts.get("fuzzy_threshold", 0.9)),
        kinds=kinds, junk=junk_ids,
    )
    lap("match")

    # 3. Programme aller Kandidaten proben (Anzahl + naechste 3 Sendungen)
    probe_ids: dict[int, set[str]] = {}
    for g in groups:
        for si, lid in g.cands:
            probe_ids.setdefault(si, set()).add(lid)
    probes = probe_sources(files, probe_ids, now, lo, hi, prog, labels)

    def display_key(si: int, lid: str) -> str:
        idx = indexes[si]
        cid = idx.ids.get(lid, lid)
        return family(idx.display.get(cid) or cid.rsplit(".", 1)[0]) or cid.lower()

    copies = mark_copies(probes, display_key)
    lap("probe")

    # 4. Entscheidung je Gruppe; Gruppen mit gleicher Ziel-ID werden zusammengefuehrt
    prog("decide", 0, f"{len(groups)} EPG-Kanäle")
    decisions: list[Decision] = [decide(g, probes) for g in groups]

    # Vorschlaege ("aehnliche Kanaele") fuer echte Kanaele ohne jeden Treffer - nur Anzeige im Panel
    suggestions: dict[int, list] = {}
    # Echte Kanaele zuerst, danach Events/PPV (haben manchmal doch EPG, z. B. Magenta Sport PPV)
    todo = [gi for gi, (g, d) in enumerate(zip(groups, decisions)) if g.kind == "channel" and not d.chosen]
    todo += [gi for gi, (g, d) in enumerate(zip(groups, decisions)) if g.kind == "event" and not d.chosen]
    if todo:
        prog("decide", 0.3, f"Vorschläge für {len(todo)} Kanäle")
        sug = Suggester(indexes)
        for n, gi in enumerate(todo[:MAX_SUGGEST]):
            res = sug.suggest(groups[gi].names)
            if res:
                suggestions[gi] = [[si, cid, indexes[si].display.get(cid, ""), score] for si, cid, score in res]
            if n % 2000 == 0:
                prog("decide", 0.3 + 0.7 * n / len(todo), f"Vorschläge {n}/{len(todo)}")
        del sug
    lap("decide")
    out_by_id: dict[str, OutChannel] = {}
    group_out: list[str] = []
    for g, d in zip(groups, decisions):
        if g.kind == "header":  # Trennzeilen kommen nicht ins EPG
            group_out.append("")
            continue
        out_id = g.epg_id or (d.chosen[0].src_id if d.chosen else f"xtream.{g.stream_ids[0]}")
        oc = out_by_id.get(out_id.lower())
        if oc is None:
            oc = out_by_id[out_id.lower()] = OutChannel(id=out_id)
        for n in g.names:
            if n not in oc.names:
                oc.names.append(n)
        known = {c.key for c in oc.cands}
        oc.cands = sorted(oc.cands + [c for c in d.chosen if c.key not in known], key=lambda c: c.source_idx)
        if not oc.icon:
            oc.icon = g.icon
        group_out.append(oc.id)
    out_channels = list(out_by_id.values())
    for oc in out_channels:
        if oc.cands:
            first = oc.cands[0]
            disp = indexes[first.source_idx].display.get(first.src_id)
            if disp and disp not in oc.names:
                oc.names.append(disp)
            if not oc.icon:
                oc.icon = next((ic for c in oc.cands if (ic := indexes[c.source_idx].icons.get(c.src_id))), "")

    # 5. XMLTV bauen (nur gewaehlte Kandidaten; Folgequellen fuellen Luecken)
    wanted: dict[int, dict[str, list[str]]] = {}
    for oc in out_channels:
        for c in oc.cands:
            wanted.setdefault(c.source_idx, {}).setdefault(c.src_id.lower(), []).append(oc.id)
    build = build_xmltv(out_path, gz_path, out_channels, files, wanted, now,
                        int(opts.get("days_past", 1)), int(opts.get("days_ahead", 7)),
                        progress=prog, labels=labels)
    lap("build")

    # 6. Statistik + Report
    matched_per_source = Counter(c.source_idx for oc in out_channels for c in oc.cands)
    for i, st in enumerate(src_stats):
        st["programmes_used"] = build["per_source"].get(i, 0)
        st["matched"] = matched_per_source.get(i, 0)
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
        "programmes": build["programmes"],
        "sources": src_stats,
        "unmatched_count": len(unmatched),
        "unmatched_sample": [u["name"] or u["id"] for u in unmatched[:40]],
        "report_file": report_path,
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
                                           "ov": g.override or "", "p": build["per_channel"].get(out_id, {}),
                                           "q": _search_terms(g), "s": suggestions.get(gi, [])})
        seen = {(r[0], r[1].lower()) for r in e["m"] + e["r"]}
        e["m"] += [cand_row(c) for c in d.chosen if c.key not in seen]
        e["r"] += [cand_row(c, why) for c, why in d.rejected if c.key not in seen]

    detail = {
        "source_names": [s["name"] for s in sources],
        "categories": categories or [],
        "channels": _channel_rows(channels, included, assign, kinds, group_out),
        "epg": epg_detail,
        "format": 2,
    }
    tmp = f"{report_path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({**summary, "unmatched": unmatched, "matched_without_programmes": no_prog, **detail},
                      fh, ensure_ascii=False, separators=(",", ":"))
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
            })
        except Exception:  # noqa: BLE001 - Debug darf den Build nie scheitern lassen
            _LOGGER.exception("Debug-Report konnte nicht geschrieben werden")
    return summary


def _channel_rows(channels, included, assign, kinds, group_out) -> list[dict[str, Any]]:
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
        rows.append(row)
    return rows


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
