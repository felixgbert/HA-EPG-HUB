"""Mehrheitsentscheid anhand echter Programmdaten (keine Home-Assistant-Imports).

1. probe_sources: Jede Quelle einmal streamen; fuer jeden Kandidaten zaehlen, wie viele Sendungen im Zeitfenster
   liegen, und die naechsten 3 Sendungen (ab jetzt) merken.
2. mark_copies: Programmdaten, die eine Quelle identisch fuer mehrere verschiedene Sender liefert, sind
   Fuellmaterial ("Mañaneros 360" auf RT France, Eurosport 3, Classica ...) und zaehlen nicht.
3. decide: Leere Kandidaten und reine Platzhalter ("No Data", "SIGN OFF", "TimeShift 12") verwerfen. Uebrige
   Kandidaten vergleichen: Stimmen die naechsten Sendungen (Startzeit +-5 min und Titel) ueberein, zeigen sie auf
   denselben Sender. Die Gruppe, hinter der die meisten unabhaengigen Quellen stehen, gewinnt ("2 Quellen sagen X,
   1 sagt Y -> X"). Gespiegelte Quellen (gleiche ID, gleiche Daten) zaehlen dabei nur einmal.
"""
from __future__ import annotations

import heapq
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from difflib import SequenceMatcher
from functools import lru_cache

from .matcher import RANK, Cand, Group
from .scan import ChannelFilter, Utf8Reader, scan_programmes, title_of
from .xmltv import READ_ERRORS, open_xml, timed

_LOGGER = logging.getLogger(__name__)
MAX_VOTERS = 5  # stimmberechtigte Quellen je Kanal (ungerade: kein Gleichstand zwischen zwei Lagern)
UPCOMING = 6  # gemerkt; verglichen/angezeigt werden die ersten SHOWN (Rest faengt Doppel-Eintraege ab)
SHOWN = 3
TIME_TOLERANCE = 300  # Sekunden
TZ_OFFSETS = (3600, -3600, 7200, -7200)
LOOP_GAP = 3 * 3600
_NON_WORD = re.compile(r"[\W_]+")
PLACEHOLDER_RE = re.compile(
    r"^\W*(?:[^\W\d_][\w+ ]{1,14}:\s*)?"  # optionales Kuerzel: "myTeamTV: Momentan kein Programm"
    r"(?:(?:momentan|derzeit|zurzeit|aktuell|heute) )?kein(?:e)? (?:programm|sendung|[uü]bertragung)|"
    r"^\W*(?:no ?data|no ?(?:epg|information|info|programme?|program)(?: available)?|sign ?off|off ?air|"
    r"time ?shift(?: ?\d+)?|tba|tbc|tbd|to be (?:announced|confirmed)|n/?a|dummy|epg|closedown|"
    r"keine (?:daten|informationen|sendung|programminformationen?)|programm|programme?|"
    r"sin (?:datos|informaci[oó]n|programaci[oó]n)|informaci[oó]n no disponible|pas de programme|"
    r"aucun programme|nessun programma|geen (?:informatie|programma)|no events?(?: today| scheduled)?|"
    r"no (?:live )?broadcast|coming soon|stay tuned)\W*$", re.I)
# Echte, aber nichtssagende Titel: zaehlen beim Abgleich nur halb (sonst "stimmen" alle Sky-Kanaele in der
# Sendepause ueberein) und verlieren bei Stimmengleichstand gegen echtes Programm
WEAK_RE = re.compile(r"^\W*(?:sendepause|programmpause|pause|off air|end of transmission|fin des programmes|"
                     r"cierre de emisi[oó]n|es folgt.*|in k[uü]rze.*|up next.*)\W*$", re.I)


def is_weak(title: str) -> bool:
    return bool(WEAK_RE.match((title or "").strip()))


@lru_cache(maxsize=1 << 16)  # Serientitel wiederholen sich tausendfach
def is_placeholder(title: str) -> bool:
    return not _NON_WORD.sub("", title or "") or bool(PLACEHOLDER_RE.match((title or "").strip()))


@dataclass
class Probe:
    count: int = 0  # Sendungen im Zeitfenster
    real: int = 0  # davon echte Sendungen (keine Platzhalter wie "No Data")
    heap: list = field(default_factory=list)  # (-start_ts, title) -> die fruehesten kommenden
    copy: bool = False  # gleiche Daten wie bei mehreren anderen Sendern derselben Quelle
    desc: int = 0  # echte Sendungen mit Beschreibung (bei gleichem Programm: die ausfuehrlichere Quelle zuerst)

    def detail(self) -> int:
        """Anteil der Sendungen mit Beschreibung in Vierteln (0-4) - grob, damit nur deutliche Unterschiede zaehlen."""
        return self.desc * 4 // self.real if self.real else 0

    def upcoming(self, n: int = SHOWN) -> list[tuple[int, str]]:
        return sorted((-ts, t) for ts, t in self.heap)[:n]

    def fingerprint(self) -> tuple:
        return tuple(self.upcoming())

    def is_loop(self) -> bool:
        """Endlosschleife: immer derselbe Titel in grossen Abstaenden ("Disfruta de DAZN en Movistar Plus"
        alle 4 h) - Fuellprogramm. Serienmarathons (gleicher Titel alle 25 min) bleiben unberuehrt."""
        ups = self.upcoming(UPCOMING)
        if len(ups) < 4 or len({_norm_title(t) for _, t in ups}) != 1 or is_weak(ups[0][1]):  # Sendepause: eigene Regel
            return False
        return all(b[0] - a[0] >= LOOP_GAP for a, b in zip(ups, ups[1:]))


def probe_sources(
    files: dict[int, str],
    wanted: dict[int, set[str]],
    now: datetime,
    lo: datetime,
    hi: datetime,
    progress: Callable[..., None] | None = None,
    labels: dict[int, str] | None = None,
    slim_dir: str | None = None,
    slim_out: dict[int, tuple[str, frozenset[str]]] | None = None,
    slim_lo: datetime | None = None,
) -> dict[tuple[int, str], Probe]:
    """Programme der Kandidaten proben. Mit `slim_dir`: im selben Durchlauf alle Programme der Kandidaten
    (unveraendert, in Quell-Reihenfolge) in eine kleine Arbeitsdatei je Quelle schreiben - der Build liest dann
    nur noch diese statt der kompletten Quelle. `slim_out[si] = (Pfad, enthaltene Kanal-IDs)` nur fuer
    vollstaendig gelesene Quellen; bei Lese- oder Schreibfehlern wird die Arbeitsdatei verworfen.
    In die Arbeitsdatei kommen nur Sendungen, die im Zeitfenster [slim_lo, hi) liegen (slim_lo < lo fuer
    zeitversetzte Kanaele).

    Gelesen wird mit dem Byte-Scanner (scan.py): Sendungen anderer Kanaele werden ohne Parsen uebersprungen."""
    prog = progress or (lambda *a: None)
    now_ts = now.timestamp()
    probes: dict[tuple[int, str], Probe] = {}
    todo = [si for si in sorted(files) if wanted.get(si)]
    scanned = 0
    for step, si in enumerate(todo):
        ids = wanted[si]
        label = (labels or {}).get(si, f"#{si}")
        prog("probe", step / len(todo), label, {"step": [step + 1, len(todo)], "scanned": scanned})
        seen = [0]
        slim = _SlimWriter(os.path.join(slim_dir, f"{si}.xml")) if slim_dir is not None else None
        keep_lo = min(slim_lo or lo, lo)
        try:
            size = max(os.path.getsize(files[si]), 1)
            with open_xml(files[si]) as raw:
                fh = Utf8Reader(raw)

                def read_progress(n: int, step=step, label=label, fh=fh, size=size) -> None:
                    seen[0] = n
                    prog("probe", (step + min(fh.position() / size, 1.0)) / len(todo), label, {"scanned": scanned + n})
                for cid, _tag, block, start, end in timed(scan_programmes(fh, ChannelFilter(ids), read_progress)):
                    if start >= hi or end <= keep_lo:
                        continue  # ausserhalb des Zeitfensters: weder Probe noch Arbeitsdatei
                    if slim is not None:
                        slim.add(block)
                    if end > lo:
                        p = probes.get((si, cid))
                        if p is None:
                            p = probes[(si, cid)] = Probe()
                        p.count += 1
                        title = title_of(block)[:80]
                        if not is_placeholder(title):
                            p.real += 1
                            if b"<desc" in block:
                                p.desc += 1
                        if end.timestamp() > now_ts:
                            item = (-int(start.timestamp()), title)
                            if any(h[0] == item[0] for h in p.heap):
                                pass  # doppelter Eintrag mit gleicher Startzeit (kommt in Quellen vor)
                            elif len(p.heap) < UPCOMING:
                                heapq.heappush(p.heap, item)
                            elif item > p.heap[0]:  # frueher als der bisher spaeteste
                                heapq.heapreplace(p.heap, item)
        except READ_ERRORS as err:
            _LOGGER.warning("Quelle %s: Probe abgebrochen (%s)", label, err)
            if slim is not None:
                slim.discard()  # Build liest dann wie bisher die Originaldatei
        else:
            if slim is not None and slim.finish() and slim_out is not None:
                slim_out[si] = (slim.path, frozenset(ids))
        finally:
            if slim is not None:
                slim.close()
        scanned += seen[0]
    return probes


class _SlimWriter:
    """Arbeitsdatei mit den Programmen der Kandidaten einer Quelle. Schreibfehler (Platte voll …) brechen nie den
    Lauf ab - die Datei wird dann verworfen und der Build nimmt die Originalquelle."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.ok = True
        try:
            self._fh = open(path, "wb")  # noqa: SIM115 - wird in finish()/discard() geschlossen
            self._fh.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n')
        except OSError as err:
            _LOGGER.debug("Arbeitsdatei %s nicht anlegbar: %s", path, err)
            self._fh = None
            self.discard()

    def add(self, block: bytes) -> None:
        """Block unveraendert (UTF-8) uebernehmen - geprueft wird erst beim Schreiben ins EPG."""
        if not self.ok:
            return
        try:
            self._fh.write(block)
            self._fh.write(b"\n")
        except (OSError, ValueError) as err:
            _LOGGER.debug("Arbeitsdatei %s verworfen: %s", self.path, err)
            self.discard()

    def finish(self) -> bool:
        if self.ok:
            try:
                self._fh.write(b"</tv>\n")
                self._fh.close()
            except OSError as err:
                _LOGGER.debug("Arbeitsdatei %s verworfen: %s", self.path, err)
                self.discard()
        return self.ok

    def discard(self) -> None:
        self.ok = False
        self.close()
        try:
            os.remove(self.path)
        except OSError:
            pass

    def close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None


def mark_copies(probes: dict[tuple[int, str], Probe], display_key: Callable[[int, str], str]) -> int:
    """Markiert Kandidaten, deren naechste Sendungen in derselben Quelle bei >= 3 verschiedenen Sendern
    identisch sind (Fuellmaterial/kaputte Quelle). Sendepausen o. ae. (nur ein Titel) bleiben unberuehrt.

    `display_key` liefert die Senderfamilie ('wdr', 'mdr', 'cbs'): Regionalfenster und US-Network-Affiliates
    senden legitim dasselbe Programm und sind damit KEINE Kopie - nur >= 3 verschiedene Familien zaehlen."""
    by_fp: dict[tuple, list[tuple[int, str]]] = {}
    for key, p in probes.items():
        fp = p.fingerprint()
        if len(fp) >= 2 and len({_norm_title(t) for _, t in fp if not is_weak(t)}) >= 2:
            by_fp.setdefault((key[0], fp), []).append(key)
    marked = 0
    for keys in by_fp.values():
        if len(keys) < 3:
            continue
        names = {display_key(si, cid) for si, cid in keys}
        if len(names) >= 3:  # Aliasse desselben Senders ("Das Erste", "ARD") sind keine Kopie
            for k in keys:
                probes[k].copy = True
                marked += 1
    return marked


def _norm_title(t: str) -> str:
    return _NON_WORD.sub("", t.lower())


# Woerter, die in Sport-/Sendungstiteln vieler Sender stehen - zaehlen beim Wort-Abgleich nicht
_GENERIC_WORDS = frozenset("""
live fussball football soccer futbol bundesliga liga league premier serie ligue champions europa conference
eishockey hockey basketball handball tennis darts golf motorsport formel formula sport sports spieltag runde
konferenz highlights magazin news nachrichten folge staffel episode teil part season the der die das und and
von vom mit for with game spiel match vorbericht studio sendung show live2 heute today tonight special
""".split())
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


@lru_cache(maxsize=1 << 16)
def _words(t: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[^\W_]{4,}", t.lower().translate(_UMLAUTS)) if w not in _GENERIC_WORDS)


def titles_match(a: str, b: str) -> bool:
    na, nb = _norm_title(a), _norm_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 5 and long_.startswith(short):  # "Tagesschau" vs "Tagesschau 20 Uhr"
        return True
    if SequenceMatcher(None, na, nb, autojunk=False).ratio() >= 0.85:
        return True
    # Unterschiedliche Schreibweise derselben Sendung: "Fußball: Bundesliga - FC Bayern München - Werder"
    # vs. "Live BL: FC Bayern München - SV Werder Bremen" -> mind. 2 gemeinsame, nicht allgemeine Woerter
    wa, wb = _words(a), _words(b)
    common = wa & wb
    return len(common) >= 2 and len(common) * 2 >= min(len(wa), len(wb))


def agreement(a: list[tuple[int, str]], b: list[tuple[int, str]], titles_only: bool = False) -> float:
    """Punkte: gleiche Startzeit + aehnlicher Titel = 1, nur gleiche Startzeit = 0.5 (nicht bei titles_only)."""
    score, used = 0.0, set()
    for ts, title in a:
        best, best_j = 0.0, -1
        for j, (ts2, title2) in enumerate(b):
            if j in used or abs(ts - ts2) > TIME_TOLERANCE:
                continue
            if titles_match(title, title2):
                s = 0.5 if is_weak(title) else 1.0
            else:
                s = 0.0 if titles_only else 0.5
            if s > best:
                best, best_j = s, j
        if best_j >= 0:
            used.add(best_j)
            score += best
    return score


def _need(a: list, b: list) -> int:
    return min(2, len(a), len(b))  # bei 3 Sendungen: mind. 2 Titel-Treffer (oder 1 Titel + 2 Zeiten)


def same_times(a: list[tuple[int, str]], b: list[tuple[int, str]]) -> bool:
    """Wie agree, aber ohne Nachsicht bei falscher Zeitzone."""
    return bool(a and b) and any(agreement(x, y) >= _need(a, b) for x, y in ((a[:SHOWN], b), (b[:SHOWN], a)))


def agree(a: list[tuple[int, str]], b: list[tuple[int, str]]) -> bool:
    """a/b: die naechsten Sendungen (bis UPCOMING). Verglichen werden die ersten SHOWN der einen Seite mit allen
    der anderen - so stoeren doppelte/zusaetzliche Eintraege (12:49 + 12:53 'Bob Esponja') nicht."""
    if not a or not b:
        return False
    need = _need(a, b)
    for x, y in ((a[:SHOWN], b), (b[:SHOWN], a)):
        if agreement(x, y) >= need:
            return True
        # Haeufiger Quellenfehler: falsche Zeitzone -> gleiche Titel, um volle Stunden verschoben
        for off in TZ_OFFSETS:
            if agreement(x, [(t + off, title) for t, title in y], titles_only=True) >= need:
                return True
    return False


def vote_count(members: list[Cand], probes: dict[tuple[int, str], Probe]) -> int:
    """Unabhaengige Stimmen: Quellen, die denselben Kanal (gleiche ID) mit identischen Daten liefern, sind
    Spiegel (z. B. free-epg.de und www.free-epg.de) und zaehlen zusammen nur einmal."""
    parent: dict[int, int] = {}

    def find(x: int) -> int:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    first: dict[tuple, int] = {}
    for c in members:
        if c.foreign:  # "DAZN2.es" bestaetigt keinen deutschen DAZN 2
            continue
        find(c.source_idx)
        p = probes.get(c.key)
        ident = (c.src_id.lower(), p.count if p else 0, p.fingerprint() if p else ())
        if ident in first:
            parent[find(c.source_idx)] = find(first[ident])
        else:
            first[ident] = c.source_idx
    return len({find(x) for x in parent})


MIN_COUNTRIES = 2  # internationaler Sender: dasselbe Programm in so vielen Laendern


def international(members: list[Cand]) -> bool:
    """Liefern mindestens zwei Laender zur selben Zeit dasselbe Programm ("CNN International" UK + US), ist es ein
    internationaler Sender - dann passt auch das EPG eines anderen Landes."""
    return len({c.country for c in members if c.country}) >= MIN_COUNTRIES


def wrong_zone(members: list[Cand], probes: dict[tuple[int, str], Probe], votes: Callable[[list[Cand]], int]) -> list[Cand]:
    """Kandidaten mit demselben Programm, aber um volle Stunden verschoben (Quelle mit falscher Zeitzone). Sie bestaetigen
    den Sender, duerfen aber weder das EPG liefern noch Luecken fuellen. Welche Zeit stimmt, sagt die Mehrheit der
    unabhaengigen Quellen, bei Gleichstand die Quelle mit der hoechsten Prioritaet."""
    camps: list[list[Cand]] = []
    ups = {c.key: probes[c.key].upcoming(UPCOMING) for c in members}
    for c in members:
        hits = [camp for camp in camps if any(same_times(ups[c.key], ups[o.key]) for o in camp)]
        camps = [camp for camp in camps if camp not in hits] + [[c, *(o for camp in hits for o in camp)]]
    if len(camps) < 2:
        return []
    main = max(camps, key=lambda camp: (any(c.method == "override" for c in camp), votes(camp),
                                        -min(c.source_idx for c in camp)))
    return [c for camp in camps if camp is not main and any(agree(ups[a.key], ups[b.key]) for a in camp for b in main)
            for c in camp]


@dataclass
class Decision:
    chosen: list[Cand]  # Prioritaetsreihenfolge (Quelle 0 zuerst) = Primaer + Lueckenfueller
    rejected: list[tuple[Cand, str]]  # Grund: empty | disagree | duplicate | override | foreign | foreign_only
    confidence: str  # override | consensus | single | conflict | empty | foreign | none
    votes: tuple[int, int]  # (Quellen fuer Gewinner, Quellen mit Programmdaten)


def decide(group: Group, probes: dict[tuple[int, str], Probe]) -> Decision:
    cands = group.sorted_cands()
    if not cands:
        return Decision([], [], "none", (0, 0))

    live = [c for c in cands if (p := probes.get(c.key)) and p.count > 0]
    rejected: list[tuple[Cand, str]] = [(c, "empty") for c in cands if c not in live]
    # Nur Platzhalter ("No Data") oder kopiertes Fuellmaterial -> wie leer behandeln
    for c in list(live):
        p = probes[c.key]
        if p.real == 0 or p.copy:
            live.remove(c)
            rejected.append((c, "copy" if p.copy and p.real else "placeholder"))
    # Endlosschleifen nur verwerfen, wenn es etwas Besseres gibt - ein Sender, dessen einzige Quelle
    # "Radio XY" im 6-h-Takt liefert, behaelt dieses Mindest-EPG
    loops = [c for c in live if probes[c.key].is_loop()]
    if loops and len(loops) < len(live):
        for c in loops:
            live.remove(c)
            rejected.append((c, "placeholder"))
    # Aehnliche Namen nur, wenn kein genauer Treffer Programm hat: sonst ueberstimmen zwei unscharfe Treffer
    # ("Sky Sport F1" fuer "Sky Sport Bundesliga 1") die richtigen
    if any(c.method != "fuzzy" for c in live):
        for c in [c for c in live if c.method == "fuzzy"]:
            live.remove(c)
            rejected.append((c, "fuzzy"))
    # Kennt eine Quelle den Sender im eigenen Land ("SPORT1.at" fuer SPORT1 in AT), bestaetigen Quellen aus
    # Nachbarlaendern ("SPORT1.de") nur noch - sonst ueberstimmen fuenf deutsche Quellen die eine oesterreichische.
    if group.hint and any(c.hint and c.method in ("id", "name") for c in live):
        near = {c.key for c in live if c.country and not c.hint and not c.foreign and c.method not in ("override", "id")}
        if near:
            cands = [replace(c, foreign=True) if c.key in near else c for c in cands]
            live = [replace(c, foreign=True) if c.key in near else c for c in live]
    # Ebenso Namensvarianten ("Comedy" aus "OSN Comedy" fuer "Comedy TV"): zuerst ohne sie entscheiden, wenn ein
    # genauer Treffer Programm hat. Faellt der danach weg (nur aus fremdem Land), zaehlen die Varianten doch -
    # sonst bekaeme der Sender gar kein EPG, obwohl eine passende Variante da ist.
    variants = [c for c in live if c.method == "variant"]
    if variants and any(c.method in ("override", "id", "name") for c in live):
        strict = _finish(group, cands, probes, [c for c in live if c not in variants],
                         rejected + [(c, "variant") for c in variants])
        if strict.chosen:
            return strict
    return _finish(group, cands, probes, live, rejected)


def _finish(group: Group, cands: list[Cand], probes: dict[tuple[int, str], Probe], live: list[Cand],
            rejected: list[tuple[Cand, str]]) -> Decision:
    rejected = list(rejected)

    def best_of(items: list[Cand]) -> Cand:
        return min(items, key=lambda c: (c.sort_key(), c.source_idx))

    overrides = [c for c in cands if c.method == "override"]

    if overrides and not any(c.method == "override" for c in live):
        # Manuelle Zuordnung gilt immer - auch wenn die Quelle gerade leer ist
        keep = best_of(overrides)
        return Decision([keep], [(c, "empty" if c not in live else "override") for c in cands if c is not keep],
                        "override", (0, len({c.source_idx for c in live})))

    if not live:
        # Treffer vorhanden, aber ueberall leer: bester Kandidat bleibt fuer ID/Anzeigename.
        # Kopiertes Fuellmaterial (Programm eines anderen Senders) wird dagegen nie verwendet.
        pool = overrides or [c for c in cands if not ((p := probes.get(c.key)) and p.copy)]
        if not pool:
            return Decision([], rejected, "none", (0, 0))
        keep = best_of(pool)
        return Decision([keep], [r for r in rejected if r[0] is not keep],
                        "override" if overrides else "empty", (0, 0))

    # Union-Find: Kandidaten mit uebereinstimmenden naechsten Sendungen gehoeren zusammen
    parent = list(range(len(live)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ups = [probes[c.key].upcoming(UPCOMING) for c in live]
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            if find(i) != find(j) and agree(ups[i], ups[j]):
                parent[find(i)] = find(j)
    clusters: dict[int, list[Cand]] = {}
    for i, c in enumerate(live):
        clusters.setdefault(find(i), []).append(c)

    # Stimmberechtigt sind nur die MAX_VOTERS unabhaengigen Quellen mit hoechster Prioritaet, die den Kanal mit
    # echtem Programm liefern - ungerade Zahl, damit zwei Lager nie gleichauf liegen. Weitere Quellen fuellen nur
    # Luecken, wenn sie dem Gewinner zustimmen.
    voters: set[int] = set()
    for c in sorted((c for c in live if not c.foreign), key=lambda c: c.source_idx):
        if c.source_idx in voters:
            continue
        trial = voters | {c.source_idx}
        if vote_count([x for x in live if x.source_idx in trial], probes) > MAX_VOTERS:
            break
        voters = trial

    def votes(members: list[Cand]) -> int:
        return vote_count([c for c in members if c.source_idx in voters], probes)

    def informative(members: list[Cand]) -> bool:
        return any(not is_weak(t) for c in members for _, t in probes[c.key].upcoming())

    def richness(members: list[Cand]) -> int:
        """Grobe Datenmenge (Zweierpotenz der echten Sendungen): bei sonst gleichem Stand gewinnt der Kandidat mit
        deutlich mehr Programm - nicht die Quelle, die nur zwei "Sendepause"-Eintraege fuer die Woche hat."""
        return max(probes[c.key].real for c in members).bit_length()

    def score(members: list[Cand]) -> tuple:
        b = best_of(members)
        return (
            any(c.method == "override" for c in members),
            votes(members),  # unabhaengige Quellen = Stimmen
            # Gleichstand: eigene EPG-ID bzw. passendes Land vor fremdem Land - sonst gewinnt "Sky Sport 6 NZ"
            # mit echtem Programm gegen die deutsche Sendepause
            any(c.hint or c.method == "id" for c in members),
            informative(members),  # dann: echtes Programm vor "Sendepause"
            -RANK[b.method], b.hint, b.score,
            richness(members),
            -min(c.source_idx for c in members),  # Gleichstand: hoechste Quellen-Prioritaet
        )

    ranked = sorted(clusters.values(), key=score, reverse=True)
    winner = ranked[0]
    win_votes = votes(winner)
    runner_up = votes(ranked[1]) if len(ranked) > 1 else 0

    # Gleiches Programm aus fremdem Land ("Cartoonito.hu" neben "Cartoonito.de") bestaetigt nur - geschrieben wird
    # es nicht, sonst stehen ungarische Titel im deutschen EPG, wenn die fremde Quelle die hoehere Prioritaet hat
    domestic = [c for c in winner if not c.foreign]
    exact = [c for c in winner if c.method in ("id", "name")] if group.fast else []
    if not domestic and not international(winner) and not exact:
        # Nur ein anderes Land kennt den Sender ("DE: Sky Sport NFL" -> "Sky Sports NFL" UK, "DE: E!" -> E! USA):
        # fast immer ein anderes Programm. Lieber kein EPG als ein falsches - manuell zuordnen geht weiterhin.
        # Ausnahme FAST-Sender ("DE: Prime: Crime Time", Joyn, Pluto): dieselben Kanaele laufen weltweit mit
        # demselben Programm - bei exakt gleichem Namen oder gleicher ID passt das EPG des anderen Landes.
        rejected += [(c, "foreign_only") for c in live]
        return Decision([], rejected, "foreign", (0, 0))
    usable = domestic or (winner if international(winner) else exact)
    rejected += [(c, "foreign") for c in winner if c not in usable]
    late = wrong_zone(usable, probes, votes) if len(usable) > 1 else []
    if late:
        rejected += [(c, "zone") for c in late]
        usable = [c for c in usable if c not in late]
    chosen: list[Cand] = []
    for si in sorted({c.source_idx for c in usable}):
        pick = best_of([c for c in usable if c.source_idx == si])
        chosen.append(pick)
        rejected += [(c, "duplicate") for c in usable if c.source_idx == si and c is not pick]
    # Quellen mit demselben Programm: eine deutlich ausfuehrlichere (Beschreibungen mit Paarung, Stadion ...) geht
    # vor - sonst steht "LaLiga 26/27" ohne Text statt "FC Barcelona - Real Sociedad". Der Build fuellt in
    # Quellen-Reihenfolge (spaetere nur nach dem Ende der frueheren), daher fallen die knapperen davor weg -
    # nur wenn die ausfuehrliche fast genauso weit reicht, sonst gingen Tage verloren.
    if len(chosen) > 1 and not any(c.method == "override" for c in chosen):  # manuelle Zuordnung gilt immer
        detail = {c.source_idx: probes[c.key].detail() for c in chosen}
        top = max(chosen, key=lambda c: (detail[c.source_idx], -c.source_idx))
        if top is not chosen[0] and probes[top.key].real * 5 >= max(probes[c.key].real for c in chosen) * 4:
            weaker = [c for c in chosen if c.source_idx < top.source_idx and detail[c.source_idx] < detail[top.source_idx]]
            chosen = [c for c in chosen if c not in weaker]
            rejected += [(c, "detail") for c in weaker]
    for members in ranked[1:]:
        rejected += [(c, "disagree") for c in members]

    if any(c.method == "override" for c in winner):
        confidence = "override"
    elif len(ranked) == 1:
        confidence = "consensus" if win_votes > 1 else "single"
    elif win_votes > runner_up:
        # z. B. 2 Quellen sagen X, 1 sagt Y; 1 gegen 0 (nur fremdes Land widerspricht) ist keine Bestaetigung
        confidence = "consensus" if win_votes > 1 else "single"
    elif not any(informative(m) for m in ranked):
        # Ueberall nur "Sendepause" mit verschobenen Zeiten (Sky-Sportkanaele ohne Live-Spiel) - kein echter Konflikt
        confidence = "single"
    else:
        confidence = "conflict"  # Gleichstand -> entschieden nach Methode/Prioritaet
    return Decision(chosen, rejected, confidence, (win_votes, votes(live)))
