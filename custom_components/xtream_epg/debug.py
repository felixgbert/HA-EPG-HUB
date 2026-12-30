"""Debug-Report: kompakte Textdatei zum Kopieren/Einfuegen fuer die Fehleranalyse (keine HA-Imports).

Enthaelt KEINE Zugangsdaten, keinen URL-Token und nicht den Host des Anbieters - nur Kanal-/Kategorienamen,
Quellen-IDs und Statistiken.
"""
from __future__ import annotations

import os
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from .matcher import _tokens, name_keys, split_prefix

MAX_CHARS = 90_000
_SHAPE = str.maketrans({c: "A" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"}
                       | {c: "9" for c in "0123456789"})


def _shape(name: str) -> str:
    """Form des Namensanfangs: 'DE ▎ RTL' -> 'AA ▎ AAA' - zeigt unbekannte Praefix-Formate."""
    return (name or "")[:9].translate(_SHAPE)


def _hhmm(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M")


def _clip(text: str, n: int = 60) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def write_debug(path: str, ctx: dict[str, Any]) -> None:
    text = render_debug(ctx)
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def render_debug(ctx: dict[str, Any]) -> str:  # noqa: C901 - bewusst linear, ein Abschnitt nach dem anderen
    summary = ctx["summary"]
    groups, decisions, group_out = ctx["groups"], ctx["decisions"], ctx["group_out"]
    channels, included, kinds, assign = ctx["channels"], ctx["included"], ctx["kinds"], ctx["assign"]
    indexes, probes, suggestions = ctx["indexes"], ctx["probes"], ctx["suggestions"]
    with_epg, cat_names, names = ctx["with_epg"], ctx["cat_names"], ctx["source_names"]
    meta = ctx.get("meta") or {}
    out: list[str] = []
    w = out.append

    w("# Xtream IPTV Hub – Debug-Report")
    w(f"Version {meta.get('version', '?')} · HA {meta.get('ha_version', '?')} · "
      f"erstellt {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC")
    w(f"Optionen: {ctx.get('opts')}")
    w("Phasen (s): " + ", ".join(f"{k}={v}" for k, v in (ctx.get("timings") or {}).items()))
    slim = (ctx.get("summary") or {}).get("slim_sources")
    if slim:
        w(f"Build aus verkleinerten Quellen: {slim[0]} von {slim[1]}")
    w("")

    # ---------- Zusammenfassung ----------
    w("## Zusammenfassung")
    keys = ("provider_channels", "included_channels", "excluded_channels", "header_channels", "event_channels",
            "unique_channels", "relevant_channels", "matched", "with_epg", "coverage", "coverage_all",
            "unmatched_count", "programmes", "timeshifted", "invalid_programmes")
    w(" · ".join(f"{k}={summary.get(k)}" for k in keys))
    w(f"Methoden: {summary.get('by_method')} · Sicherheit: {summary.get('confidence')}")
    w(f"Kategorien gesamt {len(cat_names)}, ausgeschlossen {len(ctx.get('excluded') or ())} · "
      f"manuelle Zuordnungen {ctx.get('override_count', 0)}")
    w("")

    # ---------- Quellen ----------
    w("## Quellen (Reihenfolge = Prioritaet)")
    for i, st in enumerate(summary.get("sources") or []):
        w(f"{i + 1}. {st.get('name')} [{st.get('kind')}] status={st.get('status')} "
          f"{'fehler=' + str(st.get('error')) + ' ' if st.get('error') else ''}"
          f"kanaele={st.get('channels')} zugeordnet={st.get('matched')} leer={st.get('empty_hits')} "
          f"platzhalter={st.get('placeholder_hits', 0)} kopie={st.get('copy_hits', 0)} "
          f"programme={st.get('programmes_used')} mb={st.get('size_mb', '?')} download_s={st.get('seconds', '?')}")
        if st.get("kind") != "provider":
            w(f"   url: {st.get('source')}")
    for idx in indexes:
        sample = list(idx.ids.values())[:8]
        w(f"   Beispiel-IDs {names[idx.idx]}: " + "; ".join(
            f"{cid}=\"{_clip(idx.display.get(cid, ''), 30)}\"" for cid in sample))
    w("")

    # ---------- Erkennungen ----------
    w("## Erkennungen")
    junk = sorted(ctx.get("junk_ids") or ())
    w(f"Ignorierte Anbieter-EPG-IDs (fuer viele verschiedene Sender vergeben): {len(junk)}"
      + (" – " + ", ".join(junk[:30]) if junk else ""))
    w(f"Kandidaten mit kopiertem Fuellprogramm: {ctx.get('copies', 0)}")
    id_sets = {idx.idx: set(idx.ids) for idx in indexes}
    mirrors = []
    for a in id_sets:
        for b in id_sets:
            if a < b and id_sets[a] and id_sets[b]:
                common = len(id_sets[a] & id_sets[b])
                small = min(len(id_sets[a]), len(id_sets[b]))
                if small >= 20 and common / small >= 0.9:
                    mirrors.append(f"{names[a]} ~ {names[b]} ({common}/{small} IDs gleich)")
    w("Quellen mit (fast) gleichen Kanal-IDs (Spiegel/Teilmenge, zaehlen bei gleichen Daten nur 1 Stimme): "
      + ("; ".join(mirrors) if mirrors else "keine"))
    w(f"Sport: {summary.get('sports_matches', 0)} Spiele geladen, {summary.get('sports_enriched', 0)} Sendungen "
      "um Paarungen ergaenzt")
    leagues = ctx.get("sports_leagues") or {}
    if leagues:
        w("   Spiele je Liga: " + ", ".join(f"{k.split('/')[-1]}={v}" for k, v in sorted(leagues.items())))
    for before, after in (ctx.get("sports_samples") or [])[:10]:
        w(f"   {_clip(before, 50)} -> {_clip(after, 90)}")
    skipped = ctx.get("sports_skipped") or {}
    if skipped:
        w("   Liga erkannt, aber NICHT ergaenzt (Grund: Anzahl – Beispiele):")
        for reason, n in sorted(skipped.items(), key=lambda kv: -kv[1]):
            ex = "; ".join(f"{t} '{_clip(x, 40)}'" for t, x in (ctx.get("sports_skip_samples") or {}).get(reason, []))
            w(f"   - {reason}: {n} – {ex}")
    w("")

    fixed = ctx.get("corrections") or {}
    if fixed:
        w(f"## Korrigierte Zuordnungen (Umstellung am {str(fixed.get('time'))[:16]}): {fixed.get('channels', 0)} Kanaele "
          + ", ".join(f"{k} {n}" for k, n in (fixed.get("kinds") or {}).items()))
        for name, before, after, kind in (fixed.get("items") or [])[:120]:
            w(f"   {_clip(name, 50)}: {_clip(before, 50)} -> {_clip(after, 50) or '-'} ({kind})")
        w("")

    # ---------- Events/PPV: EPG aus dem Kanalnamen ----------
    elog = ctx.get("event_log") or []
    if elog:
        made = [(n, t) for n, why, t in elog if not why]
        w(f"## Events/PPV ohne Treffer: {len(made)} mit EPG aus dem Kanalnamen, {len(elog) - len(made)} ohne")
        for n, t in made[:8]:
            w(f"   ok: {_clip(n, 70)} -> {_clip(t, 60)}")
        by_why: dict[str, list[str]] = defaultdict(list)
        for n, why, _t in elog:
            if why:
                by_why[why].append(n)
        for why, ns in sorted(by_why.items(), key=lambda kv: -len(kv[1])):
            w(f"   - {why}: {len(ns)} – " + "; ".join(_clip(x, 60) for x in ns[:4]))
        w("")

    # ---------- Kontrollkanaele ----------
    _control_channels(w, ctx)

    # ---------- Laenderfremde Zuordnungen ----------
    foreign = [(g, c) for g, d in zip(groups, decisions) for c in d.chosen if getattr(c, "foreign", False)]
    w(f"## Laenderfremde Kandidaten gewaehlt (ID-Endung passt nicht zum Land des Kanals): {len(foreign)}")
    for g, c in foreign[:12]:
        w(f"- {_clip(g.names[0] if g.names else g.epg_id, 50)} -> {names[c.source_idx]}:{c.src_id} ({c.method})")
    w("")
    only = [(g, d) for g, d in zip(groups, decisions) if d.confidence == "foreign"]
    w(f"## Nur EPG aus anderem Land – nicht verwendet (kein internationaler Sender erkannt): {len(only)}")
    for g, d in only[:15]:
        cands = ", ".join(f"{names[c.source_idx]}:{c.src_id} [{c.country or '?'}]" for c, _ in d.rejected[:4])
        w(f"- {_clip(g.names[0] if g.names else g.epg_id, 50)} -> {cands}")
    w("")

    # ---------- Fehlende Quellen ----------
    w("## Fehlende Quellen (Land/Dienst | ohne EPG / gesamt | Kanaele in Quellen | Vorschlag)")
    for e in summary.get("missing_sources") or []:
        urls = ", ".join(u["url"] + (" (schon eingetragen)" if u["configured"] else "") for u in e["urls"])
        have = "-" if e.get("source_channels") is None else e["source_channels"]
        w(f"{e['label']} | {e['missing']}/{e['total']} | {have} | {urls or 'keine freie Quelle bekannt'}")
    w("")

    # ---------- Kategorien ----------
    cat_stat: dict[str, Counter] = defaultdict(Counter)
    for n, ci in enumerate(included):
        k = kinds[n]
        if k == "header":
            continue
        d = decisions[assign[n]]
        oid = group_out[assign[n]]
        cat = str(channels[ci].get("cat") or "")
        state = "event" if k == "event" and not d.chosen else (
            "ok" if oid in with_epg else "noprog" if d.chosen else "none")
        cat_stat[cat][state] += 1
    w("## Kategorien mit den meisten Kanaelen ohne Treffer (nur aufgenommene)")
    w("kategorie | gesamt | ok | ohne_programme | kein_treffer | events")
    for cat, c in sorted(cat_stat.items(), key=lambda kv: -kv[1]["none"])[:40]:
        w(f"{_clip(cat_names.get(cat, cat or '-'), 40)} | {sum(c.values())} | {c['ok']} | {c['noprog']} | "
          f"{c['none']} | {c['event']}")
    w("")

    # ---------- Kanaele ohne Treffer: Musteranalyse ----------
    unmatched = [gi for gi, (g, d) in enumerate(zip(groups, decisions)) if g.kind == "channel" and not d.chosen]
    first_name = {gi: (groups[gi].names[0] if groups[gi].names else "") for gi in unmatched}
    w(f"## Kanaele ohne Treffer: Musteranalyse ({len(unmatched)} EPG-Kanaele)")
    shapes = Counter()
    shape_ex: dict[str, str] = {}
    prefix = Counter()
    rest_shapes = Counter()
    rest_ex: dict[str, str] = {}
    toks = Counter()
    for gi in unmatched:
        n = first_name[gi]
        sh = _shape(n)
        shapes[sh] += 1
        shape_ex.setdefault(sh, n)
        code, rest = split_prefix(n)
        prefix[code or "(kein Laender-Praefix)"] += 1
        rsh = _shape(rest.strip())
        rest_shapes[rsh] += 1
        rest_ex.setdefault(rsh, f"{n} -> {rest.strip()}")
        toks.update(set(_tokens(n)))
    w("Namensanfang-Form (A=Buchstabe, 9=Ziffer) | Anzahl | Beispiel")
    for sh, cnt in shapes.most_common(25):
        w(f"`{sh}` | {cnt} | {_clip(shape_ex[sh], 50)}")
    w("Form NACH Praefix-Entfernung (zeigt nicht erkannte Kuerzel) | Anzahl | Beispiel")
    for sh, cnt in rest_shapes.most_common(15):
        w(f"`{sh}` | {cnt} | {_clip(rest_ex[sh], 70)}")
    w("Erkannte Laender-Praefixe: " + ", ".join(f"{k}={v}" for k, v in prefix.most_common(25)))
    w("Haeufigste Woerter: " + ", ".join(f"{k}={v}" for k, v in toks.most_common(50)))
    w("")

    # ---------- Stichprobe ohne Treffer (pro Kategorie verteilt) ----------
    w("## Stichprobe ohne Treffer: name | epg_id | gesucht | bester Vorschlag")
    by_cat: dict[str, list[int]] = defaultdict(list)
    gi_cat: dict[int, str] = {}
    for n, ci in enumerate(included):
        gi = assign[n]
        if gi not in gi_cat:
            gi_cat[gi] = str(channels[ci].get("cat") or "")
    for gi in unmatched:
        by_cat[gi_cat.get(gi, "")].append(gi)
    order = sorted(by_cat, key=lambda c: -len(by_cat[c]))
    picked: list[int] = []
    round_ = 0
    while len(picked) < 150 and any(len(by_cat[c]) > round_ for c in order):
        for c in order:
            if round_ < len(by_cat[c]) and len(picked) < 150:
                picked.append(by_cat[c][round_])
        round_ += 1
    for gi in picked:
        g = groups[gi]
        sug = suggestions.get(gi) or []
        s_txt = "; ".join(f"{names[si]}:{cid} \"{_clip(disp, 30)}\" {score}" for si, cid, disp, score in sug[:2])
        w(f"[{_clip(cat_names.get(gi_cat.get(gi, ''), '-'), 25)}] {_clip(first_name[gi], 50)} | {g.epg_id or '-'} | "
          f"{','.join(name_keys(first_name[gi]))} | {s_txt or '-'}")
    w("")

    # ---------- Konflikte ----------
    def cand_line(c, why: str) -> str:
        p = probes.get(c.key)
        nxt = ", ".join(f"{_hhmm(ts)} {_clip(t, 25)}" for ts, t in (p.upcoming() if p else []))
        land = f"{getattr(c, 'country', '') or '?'}{'≠' if c.foreign else ''}"
        return f"   {why:10} {names[c.source_idx]}:{c.src_id} ({c.method}, {land}, {p.count if p else 0} progr.) {nxt}"

    conflicts = [gi for gi, d in enumerate(decisions) if d.confidence == "conflict"][:25]
    w(f"## Konflikte (Stichprobe {len(conflicts)} von "
      f"{sum(1 for d in decisions if d.confidence == 'conflict')})")
    for gi in conflicts:
        g, d = groups[gi], decisions[gi]
        w(f"- {_clip(g.names[0] if g.names else '', 50)} | epg={g.epg_id or '-'} | stimmen={d.votes}")
        for c in d.chosen[:6]:
            w(cand_line(c, "gewaehlt"))
        other = [c for c, why in d.rejected if why == "disagree"]
        for c in other[:8]:
            w(cand_line(c, "abweichend"))
        if len(d.chosen) > 6 or len(other) > 8:
            w(f"   … +{max(len(d.chosen) - 6, 0) + max(len(other) - 8, 0)} weitere")
    w("")

    # ---------- Leere Treffer ----------
    empties = [gi for gi, d in enumerate(decisions)
               if d.confidence == "empty" or any(why == "empty" for _, why in d.rejected)][:20]
    w("## Leere Treffer (Kanal in Quelle, aber kein Programm im Zeitfenster) – Stichprobe")
    for gi in empties:
        g, d = groups[gi], decisions[gi]
        empty_c = [c for c, why in d.rejected if why == "empty"] + (d.chosen if d.confidence == "empty" else [])
        ids = ", ".join(f"{names[c.source_idx]}:{c.src_id}" for c in empty_c[:8])
        if len(empty_c) > 8:
            ids += f" (+{len(empty_c) - 8})"
        chosen = "" if d.confidence == "empty" else ", ".join(
            names[c.source_idx] + ":" + c.src_id for c in d.chosen[:6])
        w(f"- {_clip(g.names[0] if g.names else '', 50)} -> leer: {ids} | gewaehlt: {chosen or '-'}")
    w("")

    # ---------- Platzhalter / Kopien ----------
    pc = [gi for gi, d in enumerate(decisions) if any(why in ("placeholder", "copy") for _, why in d.rejected)]
    w(f"## Verworfen als Platzhalter/Kopie – Stichprobe 15 von {len(pc)}")
    for gi in pc[:15]:
        g, d = groups[gi], decisions[gi]
        w(f"- {_clip(g.names[0] if g.names else '', 50)}")
        for c, why in [r for r in d.rejected if r[1] in ("placeholder", "copy")][:4]:
            w(cand_line(c, "kopie" if why == "copy" else "platzhalter"))

    text = "\n".join(out) + "\n"
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n… (gekuerzt)\n"
    return text


CONTROL_RE = re.compile(r"\b(?:dazn|sky sport|magenta|eurosport|sportdigital|sport1|bein|wow)\b", re.I)


def _control_channels(w, ctx) -> None:
    """Typische deutsche Sport-Kanaele im Detail: Quelle, Sicherheit, naechste Sendungen (wie im EPG)."""
    groups, decisions, group_out = ctx["groups"], ctx["decisions"], ctx["group_out"]
    probes, names = ctx["probes"], ctx["source_names"]
    enriched = ctx.get("enriched") or {}
    now = ctx.get("now")
    now_ts = int(now.timestamp()) if now else 0
    rows, seen = [], set()
    for g, d, oid in zip(groups, decisions, group_out):
        if not oid or oid in seen or g.kind == "header" or not g.names:
            continue
        name = g.names[0]
        if not CONTROL_RE.search(name) or not re.search(r"\b(?:de|at|ch|sky ?go|wow|magenta)\b", name, re.I):
            continue
        seen.add(oid)
        rows.append((g, d, oid))
    w(f"## Kontrollkanaele (DAZN/Sky/Magenta/Eurosport …, Zeiten UTC): {len(rows)}, gezeigt {min(len(rows), 40)}")
    for g, d, oid in rows[:40]:
        src = ", ".join(f"{names[c.source_idx]}:{c.src_id}" for c in d.chosen[:3]) or "-"
        w(f"- {_clip(g.names[0], 45)} [{g.kind}] | {d.confidence} {tuple(d.votes)} | {src}")
        if d.chosen:
            p = probes.get(d.chosen[0].key)
            if p:
                w("   roh:   " + ", ".join(f"{_hm(ts)} {_clip(t, 30)}" for ts, t in p.upcoming()))
        sp = [x for x in sorted(enriched.get(oid, [])) if x[0] >= now_ts - 4 * 3600][:3]
        if sp:
            w("   sport: " + ", ".join(f"{_hm(ts)} {_clip(t, 50)}" for ts, t in sp))
    w("")


def _hm(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%a %H:%M")
