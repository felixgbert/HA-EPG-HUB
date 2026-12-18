"""Kanalnamen-Normalisierung und Zuordnung (keine Home-Assistant-Imports)."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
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
    "50fps", "60fps", "hdr", "backup", "vip",
})
_PREFIX_RE = re.compile(
    r"^\s*(?:[\[\(\|]\s*(?P<a>[A-Za-z]{2,3})\s*[\]\)\|]|(?P<b>[A-Za-z]{2,3})\s*(?::|\||-\s))\s*"
)
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "ae", "Ö": "oe", "Ü": "ue", "ß": "ss"})
_QUALITY_DISPLAY_RE = re.compile(r"\b(?:HD|FHD|UHD|SD|4K|8K|HEVC|RAW)\b", re.I)
_RANK = {"override": 0, "id": 1, "name": 2, "fuzzy": 3}


def split_prefix(name: str) -> tuple[str | None, str]:
    """'DE: Das Erste HD' -> ('de', 'Das Erste HD')."""
    m = _PREFIX_RE.match(name or "")
    if m:
        code = (m.group("a") or m.group("b") or "").lower()
        if code in COUNTRY_CODES:
            return COUNTRY_CODES[code], name[m.end():]
    return None, name or ""


def normalize(name: str) -> str:
    """Vergleichsschluessel: ohne Laenderpraefix, Qualitaetstags, Umlaute, Sonderzeichen."""
    _, rest = split_prefix((name or "")[:500])
    rest = rest.translate(_UMLAUT)
    rest = unicodedata.normalize("NFKD", rest)
    rest = "".join(c for c in rest if not unicodedata.combining(c)).lower()
    rest = rest.replace("&", " and ").replace("+", " plus ")
    tokens = [t for t in re.findall(r"[^\W_]+", rest) if t not in QUALITY]
    return "".join(tokens)[:150]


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
    alts: tuple[str, ...] = ()  # weitere passende IDs derselben Quelle (gekappt)
    alt_count: int = 0


@dataclass
class OutChannel:
    id: str
    names: list[str] = field(default_factory=list)
    icon: str = ""
    cands: list[Cand] = field(default_factory=list)


def _pick(ids: list[str], hint: str | None) -> str:
    if len(ids) > 1 and hint:
        for i in ids:
            if i.lower().endswith("." + hint):
                return i
    return ids[0]


def _cand(source_idx: int, ids: list[str], hint: str | None, method: str) -> Cand:
    pick = _pick(ids, hint)
    others = [i for i in ids if i != pick]
    return Cand(source_idx, pick, method, tuple(others[:10]), len(others))


def _dedupe(cands: list[Cand]) -> list[Cand]:
    if any(c.method == "override" for c in cands):
        cands = [c for c in cands if c.method == "override"]
    best: dict[int, Cand] = {}
    for c in sorted(cands, key=lambda c: _RANK[c.method]):
        best.setdefault(c.source_idx, c)
    return [best[k] for k in sorted(best)]


def match_channels(
    channels: list[ProviderChannel],
    sources: list[SourceIndex],
    overrides: dict[str, str] | None = None,
    fuzzy: bool = True,
    threshold: float = 0.90,
) -> tuple[list[OutChannel], dict]:
    overrides = {k.lower(): v for k, v in (overrides or {}).items()}

    buckets: dict[str, list[str]] = defaultdict(list)
    if fuzzy:
        seen: set[str] = set()
        for s in sources:
            for key in s.names:
                if key not in seen:
                    seen.add(key)
                    buckets[key[:2]].append(key)
    fuzzy_cache: dict[str, str | None] = {}

    def fuzzy_lookup(key: str) -> str | None:
        if key in fuzzy_cache:
            return fuzzy_cache[key]
        dig = _digits(key)
        sm = SequenceMatcher(None, autojunk=False)
        sm.set_seq2(key)
        best, best_r = None, 0.0
        for cand in buckets.get(key[:2], ()):
            if abs(len(cand) - len(key)) > 4 or _digits(cand) != dig:
                continue
            sm.set_seq1(cand)
            if sm.real_quick_ratio() < threshold or sm.quick_ratio() < threshold:
                continue
            r = sm.ratio()
            if r >= threshold and r > best_r:
                best, best_r = cand, r
        fuzzy_cache[key] = best
        return best

    out: dict[str, OutChannel] = {}
    methods: Counter = Counter()
    assign: list[str] = []  # Ausgabe-Kanal-ID je Provider-Kanal (gleiche Reihenfolge wie `channels`)
    for ch in channels:
        epg_l = (ch.epg_id or "").strip().lower()
        key = normalize(ch.name)
        hint = country_hint(ch.name, epg_l)
        cands: list[Cand] = []

        ov = overrides.get(epg_l) if epg_l else None
        if ov is None and key:
            ov = overrides.get(key)
        if ov:
            for s in sources:
                if ov.lower() in s.ids:
                    cands.append(Cand(s.idx, s.ids[ov.lower()], "override"))

        if epg_l:
            for s in sources:
                if epg_l in s.ids:
                    cands.append(Cand(s.idx, s.ids[epg_l], "id"))

        keys = [k for k in (key, normalize(epg_l.rsplit(".", 1)[0]) if "." in epg_l else "") if k]
        for s in sources:
            for k in keys:
                if k in s.names:
                    cands.append(_cand(s.idx, s.names[k], hint, "name"))
                    break

        if not cands and fuzzy and key:
            fk = fuzzy_lookup(key)
            if fk:
                for s in sources:
                    if fk in s.names:
                        cands.append(_cand(s.idx, s.names[fk], hint, "fuzzy"))

        cands = _dedupe(cands)
        out_id = (ch.epg_id or "").strip() or (cands[0].src_id if cands else f"xtream.{ch.stream_id}")
        oc = out.get(out_id.lower())
        if oc is None:
            oc = out[out_id.lower()] = OutChannel(id=out_id)
        for n in (ch.name, clean_name(ch.name)):
            if n and n not in oc.names:
                oc.names.append(n)
        oc.cands = _dedupe(oc.cands + cands)
        assign.append(oc.id)
        if not oc.icon:
            oc.icon = ch.icon or ""

    result = list(out.values())
    unmatched = []
    for oc in result:
        if oc.cands:
            first = min(oc.cands, key=lambda c: _RANK[c.method])
            methods[first.method] += 1
            src = sources[first.source_idx]
            disp = src.display.get(first.src_id)
            if disp and disp not in oc.names:
                oc.names.append(disp)
            if not oc.icon:
                for c in oc.cands:
                    ic = sources[c.source_idx].icons.get(c.src_id)
                    if ic:
                        oc.icon = ic
                        break
        else:
            unmatched.append({"id": oc.id, "name": oc.names[0] if oc.names else ""})
    return result, {"by_method": dict(methods), "unmatched": unmatched, "assign": assign}
