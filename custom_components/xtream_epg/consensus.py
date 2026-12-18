"""Mehrheitsentscheid anhand echter Programmdaten (keine Home-Assistant-Imports).

1. probe_sources: Jede Quelle einmal streamen; fuer jeden Kandidaten zaehlen, wie viele Sendungen im Zeitfenster
   liegen, und die naechsten 3 Sendungen (ab jetzt) merken.
2. decide: Leere Kandidaten verwerfen. Uebrige Kandidaten vergleichen: Stimmen die naechsten Sendungen
   (Startzeit +-5 min und Titel) ueberein, zeigen sie auf denselben Sender. Die Gruppe, hinter der die meisten
   Quellen stehen, gewinnt ("2 Quellen sagen X, 1 sagt Y -> X").
"""
from __future__ import annotations

import heapq
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher

from defusedxml.ElementTree import iterparse as safe_iterparse

from .matcher import RANK, Cand, Group
from .xmltv import READ_ERRORS, open_xml, parse_time

_LOGGER = logging.getLogger(__name__)
UPCOMING = 3
TIME_TOLERANCE = 300  # Sekunden
TZ_OFFSETS = (3600, -3600, 7200, -7200)
_NON_WORD = re.compile(r"[\W_]+")


@dataclass
class Probe:
    count: int = 0  # Sendungen im Zeitfenster
    heap: list = field(default_factory=list)  # (-start_ts, title) -> die 3 fruehesten kommenden

    def upcoming(self) -> list[tuple[int, str]]:
        return sorted((-ts, t) for ts, t in self.heap)


def probe_sources(
    files: dict[int, str],
    wanted: dict[int, set[str]],
    now: datetime,
    lo: datetime,
    hi: datetime,
    progress: Callable[[str, float, str], None] | None = None,
    labels: dict[int, str] | None = None,
) -> dict[tuple[int, str], Probe]:
    prog = progress or (lambda *a: None)
    now_ts = now.timestamp()
    probes: dict[tuple[int, str], Probe] = {}
    todo = [si for si in sorted(files) if wanted.get(si)]
    for step, si in enumerate(todo):
        ids = wanted[si]
        label = (labels or {}).get(si, f"#{si}")
        prog("probe", step / len(todo), label)
        seen = 0
        root = None
        try:
            size = max(os.path.getsize(files[si]), 1)
            with open_xml(files[si]) as fh:
                for event, elem in safe_iterparse(fh, events=("start", "end")):
                    if root is None:
                        root = elem
                    if event == "start" or elem.tag != "programme":
                        continue
                    seen += 1
                    if seen % 20000 == 0:
                        prog("probe", (step + min(fh.position() / size, 1.0)) / len(todo), label)
                    cid = (elem.get("channel") or "").lower()
                    if cid in ids:
                        start = parse_time(elem.get("start"))
                        stop = parse_time(elem.get("stop"))
                        end = stop or start
                        if start and start < hi and end > lo:
                            p = probes.get((si, cid))
                            if p is None:
                                p = probes[(si, cid)] = Probe()
                            p.count += 1
                            if end.timestamp() > now_ts:
                                title = (elem.findtext("title") or "").strip()[:80]
                                item = (-int(start.timestamp()), title)
                                if any(h[0] == item[0] for h in p.heap):
                                    pass  # doppelter Eintrag mit gleicher Startzeit (kommt in Quellen vor)
                                elif len(p.heap) < UPCOMING:
                                    heapq.heappush(p.heap, item)
                                elif item > p.heap[0]:  # frueher als der bisher spaeteste
                                    heapq.heapreplace(p.heap, item)
                    elem.clear()
                    root.clear()
        except READ_ERRORS as err:
            _LOGGER.warning("Quelle %s: Probe abgebrochen (%s)", label, err)
    return probes


def _norm_title(t: str) -> str:
    return _NON_WORD.sub("", t.lower())


def titles_match(a: str, b: str) -> bool:
    a, b = _norm_title(a), _norm_title(b)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 5 and long_.startswith(short):  # "Tagesschau" vs "Tagesschau 20 Uhr"
        return True
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.85


def agreement(a: list[tuple[int, str]], b: list[tuple[int, str]], titles_only: bool = False) -> float:
    """Punkte: gleiche Startzeit + aehnlicher Titel = 1, nur gleiche Startzeit = 0.5 (nicht bei titles_only)."""
    score, used = 0.0, set()
    for ts, title in a:
        best, best_j = 0.0, -1
        for j, (ts2, title2) in enumerate(b):
            if j in used or abs(ts - ts2) > TIME_TOLERANCE:
                continue
            s = 1.0 if titles_match(title, title2) else (0.0 if titles_only else 0.5)
            if s > best:
                best, best_j = s, j
        if best_j >= 0:
            used.add(best_j)
            score += best
    return score


def agree(a: list[tuple[int, str]], b: list[tuple[int, str]]) -> bool:
    if not a or not b:
        return False
    need = min(2, len(a), len(b))  # bei 3 Sendungen: mind. 2 Titel-Treffer (oder 1 Titel + 2 Zeiten)
    if agreement(a, b) >= need:
        return True
    # Haeufiger Quellenfehler: falsche Zeitzone -> gleiche Titel, um volle Stunden verschoben
    for off in TZ_OFFSETS:
        if agreement(a, [(t + off, title) for t, title in b], titles_only=True) >= need:
            return True
    return False


@dataclass
class Decision:
    chosen: list[Cand]  # Prioritaetsreihenfolge (Quelle 0 zuerst) = Primaer + Lueckenfueller
    rejected: list[tuple[Cand, str]]  # Grund: empty | disagree | duplicate | override
    confidence: str  # override | consensus | single | conflict | empty | none
    votes: tuple[int, int]  # (Quellen fuer Gewinner, Quellen mit Programmdaten)


def decide(group: Group, probes: dict[tuple[int, str], Probe]) -> Decision:
    cands = group.sorted_cands()
    if not cands:
        return Decision([], [], "none", (0, 0))

    def best_of(items: list[Cand]) -> Cand:
        return min(items, key=lambda c: (c.sort_key(), c.source_idx))

    live = [c for c in cands if (p := probes.get(c.key)) and p.count > 0]
    rejected: list[tuple[Cand, str]] = [(c, "empty") for c in cands if c not in live]
    overrides = [c for c in cands if c.method == "override"]

    if overrides and not any(c.method == "override" for c in live):
        # Manuelle Zuordnung gilt immer - auch wenn die Quelle gerade leer ist
        keep = best_of(overrides)
        return Decision([keep], [(c, "empty" if c not in live else "override") for c in cands if c is not keep],
                        "override", (0, len({c.source_idx for c in live})))

    if not live:
        # Treffer vorhanden, aber ueberall leer: bester Kandidat bleibt fuer ID/Anzeigename
        keep = best_of(overrides or cands)
        return Decision([keep], [r for r in rejected if r[0] is not keep],
                        "override" if overrides else "empty", (0, 0))

    # Union-Find: Kandidaten mit uebereinstimmenden naechsten Sendungen gehoeren zusammen
    parent = list(range(len(live)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ups = [probes[c.key].upcoming() for c in live]
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            if find(i) != find(j) and agree(ups[i], ups[j]):
                parent[find(i)] = find(j)
    clusters: dict[int, list[Cand]] = {}
    for i, c in enumerate(live):
        clusters.setdefault(find(i), []).append(c)

    def score(members: list[Cand]) -> tuple:
        b = best_of(members)
        return (
            any(c.method == "override" for c in members),
            len({c.source_idx for c in members}),  # Anzahl Quellen = Stimmen
            -RANK[b.method], b.hint, b.score,
            -min(c.source_idx for c in members),  # Gleichstand: hoechste Quellen-Prioritaet
        )

    ranked = sorted(clusters.values(), key=score, reverse=True)
    winner = ranked[0]
    win_sources = {c.source_idx for c in winner}
    live_sources = {c.source_idx for c in live}
    runner_up = len({c.source_idx for c in ranked[1]}) if len(ranked) > 1 else 0

    chosen: list[Cand] = []
    for si in sorted(win_sources):
        pick = best_of([c for c in winner if c.source_idx == si])
        chosen.append(pick)
        rejected += [(c, "duplicate") for c in winner if c.source_idx == si and c is not pick]
    for members in ranked[1:]:
        rejected += [(c, "disagree") for c in members]

    if any(c.method == "override" for c in winner):
        confidence = "override"
    elif len(ranked) == 1:
        confidence = "consensus" if len(win_sources) > 1 else "single"
    elif len(win_sources) > runner_up:
        confidence = "consensus"  # z. B. 2 Quellen sagen X, 1 sagt Y
    else:
        confidence = "conflict"  # Gleichstand -> entschieden nach Methode/Prioritaet
    return Decision(chosen, rejected, confidence, (len(win_sources), len(live_sources)))
