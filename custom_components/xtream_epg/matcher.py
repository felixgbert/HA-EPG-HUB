"""Kanalnamen-Normalisierung und Kandidatensuche (keine Home-Assistant-Imports).

Ablauf: Provider-Kanaele werden zu Gruppen (= spaeterer EPG-Kanal) zusammengefasst, dann wird fuer jede Gruppe
in JEDER Quelle nach Kandidaten gesucht (manuell, EPG-ID, Name, unscharfer Name). Welcher Kandidat gewinnt,
entscheidet `consensus.decide` anhand der tatsaechlichen Programmdaten.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

COUNTRY_CODES = {
    "de": "de", "ger": "de", "deu": "de", "at": "at", "aut": "at", "ch": "ch", "che": "ch",
    "uk": "uk", "gb": "uk", "gbr": "uk", "us": "us", "usa": "us", "fr": "fr", "it": "it",
    "es": "es", "pt": "pt", "nl": "nl", "be": "be", "pl": "pl", "tr": "tr", "ru": "ru",
    "se": "se", "no": "no", "dk": "dk", "fi": "fi", "gr": "gr", "ro": "ro", "hu": "hu",
    "cz": "cz", "sk": "sk", "hr": "hr", "rs": "rs", "si": "si", "ba": "ba", "bg": "bg",
    "al": "al", "ar": "ar", "in": "in", "ca": "ca", "au": "au", "br": "br", "mx": "mx",
    "ie": "ie", "ex": "ex",
}
QUALITY = frozenset({
    "hd", "fhd", "uhd", "sd", "4k", "8k", "hevc", "h265", "h264", "raw", "hq", "fullhd",
    "50fps", "60fps", "hdr", "backup", "vip", "720p", "1080p", "1080i", "2160p", "fps",
})
# Laender-Woerter am Namensende ("RTL Germany", "Sky Sport AT") -> zusaetzlicher, schwaecherer Schluessel
_COUNTRY_WORDS = frozenset({
    "de", "deutschland", "germany", "ger", "at", "austria", "oesterreich", "ch", "schweiz",
    "switzerland", "uk", "gb", "us", "usa",
})
_PREFIX_RE = re.compile(
    r"^\s*(?:[\[\(\|]\s*(?P<a>[A-Za-z]{2,3})\s*[\]\)\|]|(?P<b>[A-Za-z]{2,3})\s*(?::|\||-\s))\s*"
)
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "ae", "Ö": "oe", "Ü": "ue", "ß": "ss"})
_QUALITY_DISPLAY_RE = re.compile(r"\b(?:HD|FHD|UHD|SD|4K|8K|HEVC|RAW)\b", re.I)
RANK = {"override": 0, "id": 1, "name": 2, "fuzzy": 3}
MAX_PER_SOURCE = 4


def split_prefix(name: str) -> tuple[str | None, str]:
    """'DE: Das Erste HD' -> ('de', 'Das Erste HD')."""
    m = _PREFIX_RE.match(name or "")
    if m:
        code = (m.group("a") or m.group("b") or "").lower()
        if code in COUNTRY_CODES:
            return COUNTRY_CODES[code], name[m.end():]
    return None, name or ""


def _tokens(name: str) -> list[str]:
    _, rest = split_prefix((name or "")[:500])
    rest = rest.translate(_UMLAUT)
    rest = unicodedata.normalize("NFKD", rest)  # auch ᴴᴰ -> HD
    rest = "".join(c for c in rest if not unicodedata.combining(c)).lower()
    rest = rest.replace("&", " and ").replace("+", " plus ")
    return [t for t in re.findall(r"[^\W_]+", rest) if t not in QUALITY]


def normalize(name: str) -> str:
    """Vergleichsschluessel: ohne Laenderpraefix, Qualitaetstags, Umlaute, Sonderzeichen."""
    return "".join(_tokens(name))[:150]


def name_keys(name: str) -> list[str]:
    """Hauptschluessel + Variante ohne Laenderwort am Ende."""
    toks = _tokens(name)
    keys = ["".join(toks)[:150]]
    if len(toks) > 1 and toks[-1] in _COUNTRY_WORDS:
        keys.append("".join(toks[:-1])[:150])
    return [k for k in keys if k]


def clean_name(name: str) -> str:
    _, rest = split_prefix(name or "")
    rest = _QUALITY_DISPLAY_RE.sub("", rest)
    return re.sub(r"\s+", " ", rest).strip(" -|:")


def _digits(key: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\d+", key))


def country_hint(name: str, epg_id: str) -> str | None:
    code, _ = split_prefix(name)
    if code:
        return code
    if "." in epg_id:
        suffix = epg_id.rsplit(".", 1)[1].lower()
        if suffix in COUNTRY_CODES:
            return COUNTRY_CODES[suffix]
    return None


@dataclass
class ProviderChannel:
    stream_id: int | str
    name: str
    epg_id: str = ""
    icon: str = ""


@dataclass
class SourceIndex:
    idx: int
    label: str
    ids: dict[str, str] = field(default_factory=dict)          # lower id -> id
    names: dict[str, list[str]] = field(default_factory=dict)  # name key -> ids
    display: dict[str, str] = field(default_factory=dict)      # id -> first display-name
    icons: dict[str, str] = field(default_factory=dict)        # id -> icon url


@dataclass
class Cand:
    source_idx: int
    src_id: str
    method: str
    score: float = 1.0  # Aehnlichkeit (nur fuzzy < 1)
    hint: bool = False  # ID-Endung passt zum Land des Provider-Kanals

    @property
    def key(self) -> tuple[int, str]:
        return self.source_idx, self.src_id.lower()

    def sort_key(self) -> tuple:
        return RANK[self.method], not self.hint, -self.score


@dataclass
class Group:
    """Provider-Kanaele mit gleicher EPG-ID bzw. (ohne EPG-ID) gleichem Namen -> ein EPG-Kanal."""
    epg_id: str
    stream_ids: list = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    icon: str = ""
    cands: dict[tuple[int, str], Cand] = field(default_factory=dict)
    override: str | None = None  # gesetzte manuelle Zuordnung (auch wenn in keiner Quelle gefunden)

    def add(self, c: Cand) -> None:
        old = self.cands.get(c.key)
        if old is None or c.sort_key() < old.sort_key():
            self.cands[c.key] = c

    def sorted_cands(self) -> list[Cand]:
        return sorted(self.cands.values(), key=lambda c: (c.source_idx, c.sort_key()))


@dataclass
class OutChannel:
    id: str
    names: list[str] = field(default_factory=list)
    icon: str = ""
    cands: list[Cand] = field(default_factory=list)  # gewaehlte Kandidaten in Prioritaetsreihenfolge


class _Fuzzy:
    """Unscharfe Namenssuche pro Quelle (Buckets nach den ersten 2 Zeichen, gleiche Ziffern Pflicht)."""

    def __init__(self, sources: list[SourceIndex], threshold: float) -> None:
        self.threshold = threshold
        self.buckets: dict[int, dict[str, list[str]]] = {}
        for s in sources:
            b: dict[str, list[str]] = defaultdict(list)
            for key in s.names:
                b[key[:2]].append(key)
            self.buckets[s.idx] = b
        self.cache: dict[tuple[int, str], tuple[str, float] | None] = {}

    def lookup(self, si: int, key: str) -> tuple[str, float] | None:
        ck = (si, key)
        if ck in self.cache:
            return self.cache[ck]
        dig = _digits(key)
        sm = SequenceMatcher(None, autojunk=False)
        sm.set_seq2(key)
        best, best_r = None, 0.0
        for cand in self.buckets.get(si, {}).get(key[:2], ()):
            if cand == key or abs(len(cand) - len(key)) > 4 or _digits(cand) != dig:
                continue
            sm.set_seq1(cand)
            if sm.real_quick_ratio() < self.threshold or sm.quick_ratio() < self.threshold:
                continue
            r = sm.ratio()
            if r >= self.threshold and r > best_r:
                best, best_r = cand, r
        res = (best, round(best_r, 3)) if best else None
        self.cache[ck] = res
        return res


def find_candidates(
    channels: list[ProviderChannel],
    sources: list[SourceIndex],
    overrides: dict[str, str] | None = None,
    fuzzy: bool = True,
    threshold: float = 0.90,
) -> tuple[list[Group], list[int]]:
    """-> (Gruppen, Gruppenindex je Provider-Kanal in Eingabereihenfolge)."""
    overrides = {k.lower(): v for k, v in (overrides or {}).items()}
    fz = _Fuzzy(sources, threshold) if fuzzy else None
    groups: dict[str, int] = {}
    order: list[Group] = []
    assign: list[int] = []

    for ch in channels:
        epg_raw = (ch.epg_id or "").strip()
        epg_l = epg_raw.lower()
        keys = name_keys(ch.name)
        key = keys[0] if keys else ""
        if "." in epg_l:
            keys += [k for k in name_keys(epg_l.rsplit(".", 1)[0]) if k not in keys]
        hint = country_hint(ch.name, epg_l)

        gkey = epg_l or (f"n:{key}" if key else f"s:{ch.stream_id}")
        gi = groups.get(gkey)
        if gi is None:
            gi = groups[gkey] = len(order)
            order.append(Group(epg_id=epg_raw))
        grp = order[gi]
        assign.append(gi)
        grp.stream_ids.append(ch.stream_id)
        for n in (ch.name, clean_name(ch.name)):
            if n and n not in grp.names:
                grp.names.append(n)
        if not grp.icon:
            grp.icon = ch.icon or ""

        ov = overrides.get(epg_l) if epg_l else None
        if ov is None and key:
            ov = overrides.get(key)
        if ov:
            grp.override = ov

        for s in sources:
            found: list[Cand] = []

            def add(cid: str, method: str, score: float = 1.0) -> None:
                found.append(Cand(s.idx, cid, method, score, bool(hint) and cid.lower().endswith("." + hint)))

            if ov and ov.lower() in s.ids:
                add(s.ids[ov.lower()], "override")
            if epg_l and epg_l in s.ids:
                add(s.ids[epg_l], "id")
            for k in keys:
                for cid in s.names.get(k, ()):
                    add(cid, "name")
            if fz and key and not any(c.method in ("id", "name") for c in found):
                hit = fz.lookup(s.idx, key)
                if hit:
                    for cid in s.names.get(hit[0], ()):
                        add(cid, "fuzzy", hit[1])
            seen: set[str] = set()
            for c in sorted(found, key=Cand.sort_key):
                if c.src_id.lower() in seen:
                    continue
                seen.add(c.src_id.lower())
                if len(seen) > MAX_PER_SOURCE:
                    break
                grp.add(c)
    return order, assign

