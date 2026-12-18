"""Kanalnamen-Normalisierung und Kandidatensuche (keine Home-Assistant-Imports).

Ablauf: Provider-Kanaele werden zu Gruppen (= spaeterer EPG-Kanal) zusammengefasst, dann wird fuer jede Gruppe
in JEDER Quelle nach Kandidaten gesucht (manuell, EPG-ID, Name, unscharfer Name). Welcher Kandidat gewinnt,
entscheidet `consensus.decide` anhand der tatsaechlichen Programmdaten.
"""
from __future__ import annotations

import heapq
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

_CC = {
    # Kuerzel -> Laender-Hinweis (fuer die Wahl zwischen ".de"/".at"-IDs); unbekannte Hinweise sind harmlos
    "de": "de", "ger": "de", "deu": "de", "at": "at", "aut": "at", "ch": "ch", "che": "ch", "swi": "ch",
    "uk": "uk", "gb": "uk", "gbr": "uk", "eng": "uk", "en": "uk", "us": "us", "usa": "us",
    "fr": "fr", "fra": "fr", "it": "it", "ita": "it", "es": "es", "esp": "es", "sp": "es", "spa": "es",
    "pt": "pt", "por": "pt", "nl": "nl", "nld": "nl", "be": "be", "pl": "pl", "pol": "pl", "tr": "tr",
    "tur": "tr", "ru": "ru", "rus": "ru", "ua": "ua", "ukr": "ua", "se": "se", "swe": "se", "no": "no",
    "nor": "no", "dk": "dk", "dan": "dk", "fi": "fi", "fin": "fi", "gr": "gr", "gre": "gr", "ro": "ro",
    "rom": "ro", "hu": "hu", "hun": "hu", "cz": "cz", "cze": "cz", "sk": "sk", "svk": "sk", "hr": "hr",
    "cro": "hr", "rs": "rs", "srb": "rs", "si": "si", "slo": "si", "ba": "ba", "bih": "ba", "bg": "bg",
    "bul": "bg", "al": "al", "alb": "al", "mk": "mk", "mkd": "mk", "me": "me", "mne": "me", "ex": "ex",
    "yu": "ex", "exyu": "ex", "ar": "ar", "ara": "ar", "arab": "ar", "ae": "ae", "uae": "ae", "sa": "sa",
    "ksa": "sa", "eg": "eg", "ma": "ma", "dz": "dz", "tn": "tn", "iq": "iq", "kw": "kw", "qa": "qa",
    "lb": "lb", "sy": "sy", "jo": "jo", "ir": "ir", "irn": "ir", "af": "af", "afg": "af", "pk": "pk",
    "pak": "pk", "in": "in", "ind": "in", "bd": "bd", "lk": "lk", "np": "np", "ph": "ph", "th": "th",
    "vn": "vn", "id": "id", "my": "my", "sg": "sg", "cn": "cn", "hk": "hk", "tw": "tw", "jp": "jp",
    "kr": "kr", "za": "za", "ng": "ng", "ke": "ke", "afr": "afr", "ca": "ca", "can": "ca", "au": "au",
    "aus": "au", "nz": "nz", "br": "br", "bra": "br", "mx": "mx", "mex": "mx", "latam": "latam",
    "lat": "latam", "latino": "latam", "co": "co", "pe": "pe", "cl": "cl", "ve": "ve", "ie": "ie",
    "irl": "ie", "is": "is", "lu": "lu", "lt": "lt", "lv": "lv", "ee": "ee", "il": "il", "isr": "il",
    "am": "am", "ge": "ge", "az": "az", "kz": "kz", "by": "by", "ku": "ku", "kur": "ku", "asia": "asia",
}
COUNTRY_CODES = _CC
# Markierungen vor dem Namen, die wie ein Praefix entfernt werden ("4K | DE | RTL", "VIP|DE| RTL")
_PREFIX_MARKERS = frozenset({
    "vip", "4k", "8k", "uhd", "fhd", "hd", "sd", "hevc", "h265", "raw", "new", "top", "hq", "premium",
    "plus", "ppv", "live", "tv", "iptv", "multi", "fhd50", "sport", "sports",
})
QUALITY = frozenset({
    "hd", "fhd", "uhd", "sd", "4k", "8k", "hevc", "h265", "h264", "raw", "hq", "fullhd", "hdr",
    "50fps", "60fps", "25fps", "fps", "backup", "vip", "720p", "1080p", "1080i", "2160p", "1080", "720",
    "2160", "multisub", "multiaudio", "orig", "dolby", "atmos", "dd", "ac3",
})
# Laender-Woerter am Namensende ("RTL Germany", "Sky Sport AT", "RTL (DE)") -> zusaetzlicher Schluessel
_COUNTRY_WORDS = frozenset(set(_CC) | {
    "deutschland", "germany", "german", "deutsch", "austria", "oesterreich", "schweiz", "switzerland",
    "england", "britain", "france", "italia", "italy", "espana", "spain", "nederland", "polska", "turkiye",
})
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "ae", "Ö": "oe", "Ü": "ue", "ß": "ss"})
_QUALITY_DISPLAY_RE = re.compile(r"\b(?:HD|FHD|UHD|SD|4K|8K|HEVC|RAW)\b", re.I)
# Token am Anfang, gefolgt von mind. einem Trennzeichen (":", "|", "-", "▎", "┃", "★", "➤", "]", ...)
_LEAD_SYM_RE = re.compile(r"^[^\w]*?(?P<tok>[^\W_]{2,6})\s*[^\w\s&+]+\s*")  # "AT&T" ist kein "AT:"
# Beliebiges kurzes Anbieter-Kuerzel vor ":" ("PRIME: ", "JOYN: ", "AT&T: ", "PL VIP: ", "PLAY+: ")
_COLON_TAG_RE = re.compile(r"^\s*(?P<tag>[^\s:][^:]{0,9}?)\s*:\s+(?=\S)")
# Quellen-Schreibweise "PLUTO - 48 Hours", "AHL - Team" -> zusaetzlicher Schluessel ohne Kuerzel
_DASH_TAG_RE = re.compile(r"^\s*[A-Z][A-Z0-9]{1,5}\s+[-–]\s+(?=\S)")
_BRACKETS_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
# Regionalfenster: "SWR Baden-Wuerttemberg" heisst in Quellen oft "SWR BW" (Schluessel nach Umlaut-Ersetzung)
_REGION_ABBR = {
    "badenwuerttemberg": "bw", "rheinlandpfalz": "rp", "nordrheinwestfalen": "nrw", "niedersachsen": "nds",
    "schleswigholstein": "sh", "mecklenburgvorpommern": "mv", "sachsenanhalt": "sa", "thueringen": "th",
}
_EVENT_WORDS = frozenset({"ppv", "payperview", "event", "events"})
# Bekannte Umbenennungen: Schluessel -> zusaetzlicher Schluessel (wie er in Quellen heisst)
_ALIASES = [
    (re.compile(r"^magentasport(\d+)$"), r"sport\1myteamtv"),  # Magenta Sport N = "Sport N - myTeamTV"
    (re.compile(r"^telekomsport(\d+)$"), r"sport\1myteamtv"),
]
# Hochgestellte/kleine Zusatz-Tags der Anbieter (ᴿᴬᵂ, ᴴᴰ, ⁶⁰ᶠᵖˢ, ⱽᴵᴾ, ᶜᶦᵗʸ) - nie Teil des Sendernamens
_SUP_RANGES = ((0x02B0, 0x02FF), (0x1D2C, 0x1D6A), (0x1D78, 0x1D78), (0x1D9B, 0x1DBF), (0x2070, 0x209F),
               (0x2C7C, 0x2C7D), (0xA770, 0xA770), (0xA7F8, 0xA7F9), (0x00B2, 0x00B3), (0x00B9, 0x00B9))
_SMALL_CAPS = str.maketrans({
    "ᴀ": "A", "ʙ": "B", "ᴄ": "C", "ᴅ": "D", "ᴇ": "E", "ꜰ": "F", "ɢ": "G", "ʜ": "H", "ɪ": "I", "ᴊ": "J",
    "ᴋ": "K", "ʟ": "L", "ᴍ": "M", "ɴ": "N", "ᴏ": "O", "ᴘ": "P", "ʀ": "R", "ꜱ": "S", "ᴛ": "T", "ᴜ": "U",
    "ᴠ": "V", "ᴡ": "W", "ʏ": "Y", "ᴢ": "Z", "⚽": "O",  # "beIN SP⚽RTS"
})
_LEAD_SPACE_RE = re.compile(r"^[^\w]*?(?P<tok>[^\W_]{2,6})\s+(?=[^\W_])")
_SYMS = "#=*~\\-–—_•●★☆▬━─═■◆♦►◄|+<>"
_HEADER_RE = re.compile(
    rf"^\W*([{_SYMS}])\1{{2,}}|([{_SYMS}])\2{{2,}}\W*$|^\W*([{_SYMS}])\3.*([{_SYMS}])\4\W*$")
_EVENT_RE = re.compile(
    r"(?<![a-z0-9])(?:ppv|pay ?per ?view|events?|24/7|24-7|replay|no ?event|vod|cam|radio|catch ?up)(?![a-z])")
# Platzhalter, die manche Anbieter statt einer echten EPG-ID liefern
JUNK_EPG_IDS = frozenset({
    "null", "none", "0", "-", "--", "n/a", "na", "no", "noepg", "no-epg", "no_epg", "nan", "undefined",
    "false", "tbd", "epg", "unknown", ".", "x", "ts", "timeshift", "dummy", "test", "tv", "live",
})
RANK = {"override": 0, "id": 1, "name": 2, "fuzzy": 3}
MAX_PER_SOURCE = 4


def _strip_tags(s: str) -> str:
    out = []
    for ch in s:
        o = ord(ch)
        out.append(" " if any(a <= o <= b for a, b in _SUP_RANGES) else ch)
    return "".join(out).translate(_SMALL_CAPS)


def _colon_tag(s: str) -> re.Match | None:
    """Kurzes Kuerzel vor ':' ohne Kleinbuchstaben (sonst waere es Teil des Namens, z. B. 'Akte: X')."""
    m = _COLON_TAG_RE.match(s)
    if not m:
        return None
    tag = m.group("tag")
    if any(c.islower() for c in tag) or len(tag.split()) > 2 or not re.search(r"[^\W_]", tag):
        return None
    rest = s[m.end():]
    if len(re.findall(r"[^\W_]", rest)) < 2:
        return None
    # Bliebe nur ein Allerweltswort uebrig ("RTL: Live", "ZDF: HD"), gehoert das Kuerzel zum Namen
    words = [t for t in re.findall(r"[^\W_]+", rest.lower()) if not t.isdigit()]
    if not any(t not in _PREFIX_MARKERS and t not in QUALITY for t in words):
        return None
    return m


def split_prefix(name: str) -> tuple[str | None, str]:
    """'DE: Das Erste HD' / '┃DE┃ Das Erste' / '4K | DE | Das Erste' -> ('de', 'Das Erste HD').

    Unbekannte Anbieter-Kuerzel mit Doppelpunkt ('PRIME: ZDF', 'AT&T: CNN') werden ebenfalls entfernt.
    """
    s = unicodedata.normalize("NFKC", _strip_tags(name or ""))  # 𝐃𝐄 -> DE
    code = None
    for _ in range(4):
        m = _LEAD_SYM_RE.match(s)
        tok = m.group("tok").lower() if m else ""
        if m and tok in _CC:
            code = code or _CC[tok]  # "EX-YU:" -> beide Kuerzel entfernen, erstes zaehlt
        elif m and tok in _PREFIX_MARKERS:
            pass
        else:
            m2 = _LEAD_SPACE_RE.match(s)  # "VIP DE: RTL" - nur eindeutige Marker ohne Trennzeichen
            if m2 and m2.group("tok").lower() == "vip":
                s = s[m2.end():]
                continue
            break
        s = s[m.end():]
    m = _colon_tag(s)
    if m:
        tag = m.group("tag").strip().lower()
        if code is None and tag in _CC:
            code = _CC[tag]
        s = s[m.end():]
    return code, s


def clean_epg_id(epg_id: str) -> str:
    e = (epg_id or "").strip()
    return "" if e.lower() in JUNK_EPG_IDS or not re.search(r"[A-Za-z]", e) else e


def classify(name: str, category: str = "") -> str:
    """'header' (Trennzeile ohne Inhalt), 'event' (PPV/24-7/Radio... meist ohne EPG) oder 'channel'."""
    n = unicodedata.normalize("NFKC", name or "")
    _, rest = split_prefix(n)
    if not re.search(r"[^\W_]", rest) or _HEADER_RE.search(n.strip()) or _HEADER_RE.search(rest.strip()):
        return "header"
    if _EVENT_RE.search(f"{n} {category}".lower()):
        return "event"
    return "channel"


def _tokens(name: str) -> list[str]:
    _, rest = split_prefix((name or "")[:500])
    return _rest_tokens(rest)


def _rest_tokens(rest: str) -> list[str]:
    rest = rest.translate(_UMLAUT)
    rest = unicodedata.normalize("NFKD", rest)
    rest = "".join(c for c in rest if not unicodedata.combining(c)).lower()
    rest = rest.replace("&", " and ").replace("+", " plus ")
    toks = re.findall(r"[^\W_]+", rest)
    kept = [t for t in toks if t not in QUALITY]
    # "UHD 1", "HD 2": bliebe nur eine Zahl uebrig, ist das Qualitaetswort Teil des Namens
    return kept if any(not t.isdigit() for t in kept) else toks


def normalize(name: str) -> str:
    """Vergleichsschluessel: ohne Laenderpraefix, Qualitaetstags, Umlaute, Sonderzeichen."""
    return "".join(_tokens(name))[:150]


def name_keys(name: str) -> list[str]:
    """Hauptschluessel + Varianten: ohne Laenderwort am Ende, ohne angehaengtes 'plus' (HD+), ohne Klammern
    ('GEO TV (NA)'), ohne Quellen-Kuerzel ('PLUTO - 48 Hours')."""
    _, rest = split_prefix((name or "")[:500])
    rests = [rest]
    no_br = _BRACKETS_RE.sub(" ", rest)
    if no_br != rest:
        rests.append(no_br)
    m = _DASH_TAG_RE.match(rest)
    if m:
        rests.append(rest[m.end():])
    keys: list[str] = []
    for r in rests:
        toks = _rest_tokens(r)
        if not toks:
            continue
        keys.append("".join(toks)[:150])
        t = list(toks)
        while len(t) > 1 and t[-1] in _COUNTRY_WORDS:
            t = t[:-1]
            keys.append("".join(t)[:150])
        if len(toks) > 1 and toks[-1] == "plus" and len("".join(toks[:-1])) >= 3:
            keys.append("".join(toks[:-1])[:150])
    for k in list(keys):
        for long_, short in _REGION_ABBR.items():
            if long_ in k:
                keys.append(k.replace(long_, short))
    toks = _rest_tokens(rest)
    if len(toks) > 1 and any(t in _EVENT_WORDS for t in toks):  # "MAGENTA SPORT PPV 1" -> "magentasport1"
        rest_toks = [t for t in toks if t not in _EVENT_WORDS]
        if any(not t.isdigit() for t in rest_toks):
            keys.append("".join(rest_toks)[:150])
    for k in list(keys):
        for rx, repl in _ALIASES:
            if rx.match(k):
                keys.append(rx.sub(repl, k))
    out: list[str] = []
    for k in keys:
        if k and k not in out:
            out.append(k)
    return out


# US-Rufzeichen ("NBC 4 (WNBC) NEW YORK", "CHICAGO, IL WBBM CBS 2", "KBMT-DT2") <-> Quellen-IDs ("WNBC-DT.us_locals1")
_NETWORKS = frozenset({"nbc", "cbs", "abc", "fox", "pbs", "cw", "ind", "mnt", "my", "telemundo", "univision",
                       "unimas", "telefutura", "estrella", "azteca", "ion", "metv", "mynetwork"})
_CALLSIGN_STOP = frozenset({"west", "kids", "wild", "world", "wow", "wwe", "kiss", "work", "wine", "wise", "wish",
                            "kool", "kent", "wave_", "whiz_"})
_CALLSIGN_TOKEN_RE = re.compile(r"^([kw][a-z]{2,3})(?:-(?:dt|tv|cd|ld|d|hd)(\d?))?$")
_CALLSIGN_ID_RE = re.compile(r"^([kw][a-z]{2,3})-(?:dt|tv|cd|ld|d|hd)(\d?)_?\.", re.I)
CALLSIGN_PREFIX = "cs:"


def callsign_keys(text: str) -> list[str]:
    """Rufzeichen-Schluessel ("cs:wnbc", Unterkanal "cs:kbmt#2"). Ein Wort zaehlt nur als Rufzeichen, wenn es in
    Klammern steht, ein -DT/-TV/-CD/-LD-Suffix hat oder direkt neben einem Network-Namen steht - so wird
    "KIDS" oder "WEST" nicht zum Sender."""
    if not text:
        return []
    low = text.lower()
    m = _CALLSIGN_ID_RE.match(low)
    if m:  # Quellen-ID "WNBC-DT.us_locals1" / "WKEF-DT2.us_locals1"
        return [CALLSIGN_PREFIX + m.group(1) + (f"#{m.group(2)}" if m.group(2) and m.group(2) != "1" else "")]
    bracketed = {t for grp in re.findall(r"[(\[]([^)\]]*)[)\]]", low) for t in re.findall(r"[a-z0-9-]+", grp)}
    toks = re.findall(r"[a-z0-9]+(?:-[a-z]+\d?)?", low)
    out: list[str] = []
    for i, tok in enumerate(toks):
        m = _CALLSIGN_TOKEN_RE.match(tok)
        if not m or m.group(1) in _CALLSIGN_STOP or m.group(1) in _NETWORKS:
            continue
        near = {t.split("-")[0] for t in toks[max(0, i - 2):i + 3]}
        if not ("-" in tok or tok in bracketed or near & _NETWORKS):
            continue
        key = CALLSIGN_PREFIX + m.group(1) + (f"#{m.group(2)}" if m.group(2) and m.group(2) != "1" else "")
        if key not in out:
            out.append(key)
    return out


def plain_text(s: str) -> str:
    """Ohne hochgestellte Anbieter-Tags, klein geschrieben - fuer Stichwortsuche in Kategorien."""
    return unicodedata.normalize("NFKC", _strip_tags(s or "")).lower()


def family(name: str) -> str:
    """Senderfamilie = erstes Wort ohne Kuerzel: 'WDR Bonn' / 'WDR Dortmund' -> 'wdr',
    'PLUTO - NBC News Now' -> 'nbc', 'US: CBS (WCBS) NEW YORK' -> 'cbs'."""
    _, rest = split_prefix((name or "")[:300])
    m = _DASH_TAG_RE.match(rest)
    if m:
        rest = rest[m.end():]
    toks = [t for t in _rest_tokens(rest) if not t.isdigit()]
    return toks[0] if toks else ""


def clean_name(name: str) -> str:
    _, rest = split_prefix(name or "")
    rest = _QUALITY_DISPLAY_RE.sub("", rest)
    return re.sub(r"\s+", " ", rest).strip(" -|:")


def _digits(key: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\d+", key))


def country_hint(name: str, epg_id: str, fallback: str = "") -> str | None:
    code, _ = split_prefix(name)
    if code:
        return code
    if fallback:
        return fallback
    if "." in epg_id:
        suffix = epg_id.rsplit(".", 1)[1].lower()
        if suffix in COUNTRY_CODES:
            return COUNTRY_CODES[suffix]
    return None


# Laender, die sich EPG-IDs sinnvoll teilen (deutschsprachig, britisch/irisch, arabisch, Balkan)
_REGIONS = [{"de", "at", "ch"}, {"uk", "gb", "ie"}, {"us", "ca"},
            {"ar", "sa", "ae", "eg", "kw", "qa", "iq", "jo", "lb", "ma", "dz", "tn", "sy"},
            {"ex", "rs", "hr", "ba", "si", "mk", "me"}, {"afr", "za", "ng", "ke"},
            {"asia", "in", "pk", "bd", "lk", "np"}, {"asia", "ph", "th", "my", "id", "sg", "vn", "hk", "tw", "cn"},
            {"latam", "mx", "co", "cl", "pe", "ve", "ec", "uy", "cr", "do", "sv", "pa"}, {"ku", "iq"}]


_DISPLAY_CC_RE = re.compile(r"\[([A-Za-z]{2,3})\]\s*$|^([A-Z]{2,3})\s+[-|]\s+\S")


def display_country(display: str) -> str:
    """Land aus dem Anzeigenamen einer Quelle: "Relax [CZ]" (epg.pw), "MX - Azteca 7" (iptv-epg.org)."""
    m = _DISPLAY_CC_RE.search(display or "")
    if not m:
        return ""
    return _CC.get((m.group(1) or m.group(2)).lower(), "")


def is_foreign(hint: str | None, cid: str, cc: str = "") -> bool:
    """Kanal-ID endet auf ein ANDERES Land als der Provider-Kanal ("DE: DAZN 2" vs "DAZN2.es").
    `cc`: Land aus dem Anzeigenamen, wenn die ID keins verraet (epg.pw: "12345" = "Relax [CZ]")."""
    if not hint:
        return False
    sfx = cid.rsplit(".", 1)[1].lower() if "." in cid else ""
    code = _CC.get(sfx) if sfx else None
    if code is None and cc:
        sfx, code = cc, cc
    if code is None or code == hint:
        return False
    return not any(hint in r and (code in r or sfx in r) for r in _REGIONS)


@dataclass
class ProviderChannel:
    stream_id: int | str
    name: str
    epg_id: str = ""
    icon: str = ""
    hint: str = ""  # Land aus der Kategorie ("DE| PRIME" -> de), falls der Name keins verraet


@dataclass
class SourceIndex:
    idx: int
    label: str
    ids: dict[str, str] = field(default_factory=dict)          # lower id -> id
    names: dict[str, list[str]] = field(default_factory=dict)  # name key -> ids
    display: dict[str, str] = field(default_factory=dict)      # id -> first display-name
    icons: dict[str, str] = field(default_factory=dict)        # id -> icon url
    countries: dict[str, str] = field(default_factory=dict)    # id -> Land aus dem Anzeigenamen ("[CZ]")


@dataclass
class Cand:
    source_idx: int
    src_id: str
    method: str
    score: float = 1.0  # Aehnlichkeit (nur fuzzy < 1)
    hint: bool = False  # ID-Endung passt zum Land des Provider-Kanals
    foreign: bool = False  # ID-Endung nennt ein anderes Land -> zaehlt nicht als Stimme

    @property
    def key(self) -> tuple[int, str]:
        return self.source_idx, self.src_id.lower()

    def sort_key(self) -> tuple:
        return RANK[self.method], not self.hint, -self.score


@dataclass
class Group:
    """Provider-Kanaele mit gleicher EPG-ID bzw. (ohne EPG-ID) gleichem Namen -> ein EPG-Kanal."""
    epg_id: str
    kind: str = "channel"  # channel | event | header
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


def shared_junk_ids(channels: list[ProviderChannel], kinds: list[str] | None = None) -> set[str]:
    """EPG-IDs, die der Anbieter fuer viele voellig verschiedene Sender vergibt ('TS', '01TV.fr').

    Solche IDs wuerden fremde Sender zu einem EPG-Kanal verschmelzen -> sie werden ignoriert (Suche per Name).
    Erkannt, wenn mind. 3 verschiedene Namen dahinterstehen, die dem haeufigsten Namen nicht aehneln, und
    diese mindestens die Haelfte der Kanaele ausmachen.
    """
    by_id: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    fam: dict[str, str] = {}
    for ci, ch in enumerate(channels):
        if kinds and kinds[ci] == "header":
            continue
        e = clean_epg_id(ch.epg_id).lower()
        if e:
            k = normalize(ch.name)
            by_id[e][k] += 1
            fam.setdefault(k, family(ch.name))
    junk: set[str] = set()
    for e, cnt in by_id.items():
        if len(cnt) < 3:
            continue
        top = max(cnt, key=cnt.get)
        sm = SequenceMatcher(None, autojunk=False)
        sm.set_seq2(top)
        odd_keys = odd_n = 0
        for k, n in cnt.items():
            if k == top or (top and (top in k or k in top)) or (fam.get(k) and fam.get(k) == fam.get(top)):
                continue
            sm.set_seq1(k)
            if sm.ratio() < 0.6:
                odd_keys += 1
                odd_n += n
        if odd_keys >= 3 and odd_n * 2 >= sum(cnt.values()):
            junk.add(e)
    return junk


def find_candidates(
    channels: list[ProviderChannel],
    sources: list[SourceIndex],
    overrides: dict[str, str] | None = None,
    fuzzy: bool = True,
    threshold: float = 0.90,
    kinds: list[str] | None = None,
    junk: set[str] | None = None,
) -> tuple[list[Group], list[int]]:
    """-> (Gruppen, Gruppenindex je Provider-Kanal in Eingabereihenfolge).

    `kinds` (je Kanal, aus `classify`): Trennzeilen ('header') werden nicht gesucht und nie zusammengefasst.
    """
    overrides = {k.lower(): v for k, v in (overrides or {}).items()}
    fz = _Fuzzy(sources, threshold) if fuzzy else None
    if junk is None:
        junk = shared_junk_ids(channels, kinds)
    groups: dict[str, int] = {}
    order: list[Group] = []
    assign: list[int] = []

    for ci, ch in enumerate(channels):
        kind = kinds[ci] if kinds else "channel"
        epg_raw = clean_epg_id(ch.epg_id)
        if epg_raw.lower() in junk:
            epg_raw = ""
        epg_l = epg_raw.lower()
        keys = name_keys(ch.name)
        key = keys[0] if keys else ""
        if "." in epg_l:
            keys += [k for k in name_keys(epg_l.rsplit(".", 1)[0]) if k not in keys]
        keys += [k for k in callsign_keys(ch.name) if k not in keys]  # US-Lokalsender
        hint = country_hint(ch.name, epg_l, ch.hint)

        if kind == "header":
            gkey = f"h:{ci}"
        else:
            gkey = epg_l or (f"n:{key}" if key else f"s:{ch.stream_id}")
        gi = groups.get(gkey)
        if gi is None:
            gi = groups[gkey] = len(order)
            order.append(Group(epg_id=epg_raw if kind != "header" else "", kind=kind))
        grp = order[gi]
        assign.append(gi)
        grp.stream_ids.append(ch.stream_id)
        for n in (ch.name, clean_name(ch.name)):
            if n and n not in grp.names:
                grp.names.append(n)
        if not grp.icon:
            grp.icon = ch.icon or ""
        if kind == "header":
            continue
        if grp.kind == "event" and kind == "channel":
            grp.kind = "channel"  # ein echter Kanal in der Gruppe genuegt

        ov = overrides.get(epg_l) if epg_l else None
        if ov is None and key:
            ov = overrides.get(key)
        if ov:
            grp.override = ov

        for s in sources:
            found: list[Cand] = []

            def add(cid: str, method: str, score: float = 1.0) -> None:
                found.append(Cand(s.idx, cid, method, score, bool(hint) and (cid.lower().endswith("." + hint) or s.countries.get(cid) == hint),
                                  method not in ("override", "id") and is_foreign(hint, cid, s.countries.get(cid, ""))))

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



class Suggester:
    """Aehnliche Kanaele aus allen Quellen fuer Kanaele ohne Treffer (Wort-Index + Aehnlichkeit).

    Nur zur Anzeige im Panel ("Meintest du ...?") - Vorschlaege werden nie automatisch verwendet.
    """

    MAX_POSTING = 150  # Woerter, die in mehr Kanaelen vorkommen ("tv", "sport"), sind zu unspezifisch

    def __init__(self, sources: list[SourceIndex]) -> None:
        self.items: list[tuple[int, str]] = []
        self.keys: list[str] = []
        self.postings: dict[str, list[int]] = {}
        for s in sources:
            for cid in s.ids.values():
                name = s.display.get(cid) or cid.rsplit(".", 1)[0]
                toks = _tokens(name)
                key = "".join(toks)
                if not key:
                    continue
                i = len(self.items)
                self.items.append((s.idx, cid))
                self.keys.append(key)
                for t in set(toks):
                    if len(t) < 2:
                        continue
                    post = self.postings.setdefault(t, [])
                    if len(post) <= self.MAX_POSTING:
                        post.append(i)

    def suggest(self, names: list[str], limit: int = 3, min_score: float = 0.55) -> list[tuple[int, str, float]]:
        toks: set[str] = set()
        key = ""
        for n in names[:3]:
            t = _tokens(n)
            toks |= {x for x in t if len(x) >= 2}
            key = key or "".join(t)
        if not key:
            return []
        hits: dict[int, int] = {}
        for t in toks:
            post = self.postings.get(t)
            if not post or len(post) > self.MAX_POSTING:
                continue
            for i in post:
                hits[i] = hits.get(i, 0) + 1
        sm = SequenceMatcher(None, autojunk=False)
        sm.set_seq2(key)
        dig = _digits(key)
        scored: list[tuple[float, int]] = []
        best = heapq.nlargest(25, hits.items(), key=lambda kv: kv[1]) if len(hits) > 25 else hits.items()
        for i, _ in best:
            sm.set_seq1(self.keys[i])
            if sm.real_quick_ratio() < min_score or sm.quick_ratio() < min_score:
                continue
            r = sm.ratio() * (1.0 if _digits(self.keys[i]) == dig else 0.85)  # andere Nummer = anderer Sender
            if r >= min_score:
                scored.append((r, i))
        scored.sort(reverse=True)
        out: list[tuple[int, str, float]] = []
        seen: set[str] = set()
        for r, i in scored:
            si, cid = self.items[i]
            if cid.lower() in seen:
                continue
            seen.add(cid.lower())
            out.append((si, cid, round(r, 2)))
            if len(out) >= limit:
                break
        return out
