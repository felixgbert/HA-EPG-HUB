"""Kanalnamen-Normalisierung und Kandidatensuche (keine Home-Assistant-Imports).

Ablauf: Provider-Kanaele werden zu Gruppen (= spaeterer EPG-Kanal) zusammengefasst, dann wird fuer jede Gruppe
in JEDER Quelle nach Kandidaten gesucht (manuell, EPG-ID, Name, unscharfer Name). Welcher Kandidat gewinnt,
entscheidet `consensus.decide` anhand der tatsaechlichen Programmdaten.
"""
from __future__ import annotations

import heapq
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

from .identity import (MIN_FUZZY, conflicting_id, country_fits, drop_hd_plus, name_country, plus_tags, safe_fuzzy,
                       same_sports, skeleton)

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
    "2160", "multisub", "multiaudio", "orig", "dolby", "atmos", "dd", "ac3", "lq", "mq", "hdtv",
})
# Fuellwoerter am Namensende: "AXS TV" = "AXS", "WWE Network" = "WWE", "MDR Fernsehen" = "MDR" - nur als schwache
# Variante (ein genauer Name gewinnt immer)
_FILLER_TAIL = frozenset({"tv", "television", "network", "channel", "fernsehen", "canal"})
_QUALITY_RE = re.compile(r"^(?:\d{3,4}p|\d{2,3}fps|\d{2,3}hz)$")  # "3840P", "50FPS"
# Laender-Woerter am Namensende ("RTL Germany", "Sky Sport AT", "RTL (DE)") -> zusaetzlicher Schluessel
_COUNTRY_WORDS = frozenset(set(_CC) | {
    "deutschland", "germany", "german", "deutsch", "austria", "oesterreich", "schweiz", "switzerland",
    "england", "britain", "france", "italia", "italy", "espana", "spain", "nederland", "polska", "turkiye",
    "eu", "na", "europe", "east",  # Ausspielwege: "GEO TV EU", "NBC BRAVO EAST"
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
# Dienste, die Anbieter als Kuerzel vor den Sender schreiben ("SKYGO: SPORT 1 PLUS")
_PLATFORM_TAGS = frozenset({"skygo", "wow", "joyn", "prime", "cabel", "cable", "play", "play+", "zattoo", "magenta"})
_EVENT_WORDS = frozenset({"ppv", "payperview", "event", "events"})
# Bekannte Umbenennungen: Schluessel -> zusaetzlicher Schluessel (wie er in Quellen heisst)
_ALIASES = [
    (re.compile(r"^magentasport(\d+)$"), r"sport\1myteamtv"),  # Magenta Sport N = "Sport N - myTeamTV"
    (re.compile(r"^telekomsport(\d+)$"), r"sport\1myteamtv"),
    (re.compile(r"^wettercomm$"), "wettercomtv"),  # Tippfehler des Anbieters
    (re.compile(r"^daznbar(\d+)$"), r"dazn\1"),  # DAZN Bar N (Gastronomie) zeigt das Programm von DAZN N
]


def less_specific_id(key: str, epg_id: str) -> bool:
    """Anbieter-ID nennt nur die Marke, der Name die Nummer: "DAZN BAR 1" mit ID "DAZN.de" -> ein Namenstreffer
    ("DAZN1.de") ist genauer als die ID."""
    m = re.search(r"\d+$", key or "")
    local = re.sub(r"[^a-z0-9]", "", (epg_id or "").split(".")[0].lower())
    return bool(m and local) and not re.search(r"\d", local) and key.startswith(local) and len(key) > len(local)


_ID_FILLER = ("network", "channel", "television", "tv")


def _same_channel_spelling(key: str, lk: str) -> bool:
    """Name und ID meinen sicher denselben Sender: der Name ist die ID ohne Fuellwort ("paramount" =
    "paramountnetwork") oder unterscheidet sich nur in einem doppelten Buchstaben ("atresseries" = "atreseries") oder Umlaut.
    Bewusst eng: "syfywest"/"syfy", "itv2plus1"/"itv2", "bbconesouthwest"/"...east" bleiben verschiedene Sender."""
    if same_sports(key, lk) or lk.startswith(key) and lk[len(key):] in _ID_FILLER:
        return True  # "skysportnews" = "skysportsnews"
    long, short = (key, lk) if len(key) > len(lk) else (lk, key)
    if len(long) != len(short) + 1 or len(short) < 6:
        return False
    for i in range(1, len(long)):
        umlaut = long[i] == "e" and long[i - 1] in "aou"  # "thueringen" = "thuringen"
        if (umlaut or (long[i] == long[i - 1] and long[i].isalpha())) and long[:i] + long[i + 1:] == short:
            return True
    return False


def id_names_other_channel(key: str, epg_id: str, sources: list[SourceIndex]) -> bool:
    """Anbieter-ID nennt einen anderen Sender als der Name: "DE: SKY SPORT BUNDESLIGA 1 HEVC" und "DE: SKY SPORT
    AUSTRIA 1 HEVC" tragen beide "SkySport1.de". Erkennbar daran, dass freie Quellen beide Namen als verschiedene
    Kanaele fuehren (ID-Name und Sendername nie beim selben Kanal). Dann gilt der Name - die Suche findet ihn."""
    local = name_keys(epg_id.rsplit(".", 1)[0] if "." in epg_id else epg_id)
    lk = local[0] if local else ""
    if not key or not lk or lk == key or len(lk) < 4:
        return False
    if _same_channel_spelling(key, lk):
        return False
    seen = False
    for s in sources:
        if getattr(s, "provider", False):
            continue
        a, b = s.names.get(key), s.names.get(lk)
        if a and b:
            if set(a) & set(b):
                return False  # derselbe Kanal unter beiden Namen ("Pro7" = "ProSieben")
            seen = True
    return seen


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
RANK = {"override": 0, "id": 1, "name": 2, "variant": 3, "fuzzy": 4}
MAX_PER_SOURCE = 4


_SUP_RE = re.compile("[" + "".join(f"\\u{a:04x}-\\u{b:04x}" for a, b in _SUP_RANGES) + "]")


def _strip_tags(s: str) -> str:
    return _SUP_RE.sub(" ", plus_tags(s)).translate(_SMALL_CAPS)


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
    if tag.lower() in _PLATFORM_TAGS and any(t not in QUALITY for t in re.findall(r"[^\W_]+", rest.lower())):
        return m  # "SKYGO: SPORT 1" - bekannter Dienst, auch wenn nur "Sport 1" uebrig bleibt
    # Bliebe nur ein Allerweltswort uebrig ("RTL: Live", "ZDF: HD"), gehoert das Kuerzel zum Namen
    words = [t for t in re.findall(r"[^\W_]+", rest.lower()) if not t.isdigit()]
    if not any(t not in _PREFIX_MARKERS and t not in QUALITY for t in words):
        return None
    return m


def _has_word(rest: str) -> bool:
    return any(t not in QUALITY and not _QUALITY_RE.match(t) for t in re.findall(r"[^\W\d_][^\W_]*", rest.lower()))


@lru_cache(maxsize=1 << 17)  # derselbe Name wird von Einordnung, Schluesseln, Land usw. mehrfach zerlegt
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
        elif m and tok in _PREFIX_MARKERS and _has_word(s[m.end():]):
            pass  # "SPORT-1 HD" bleibt ganz: nach dem Kuerzel stuende nur noch eine Nummer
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
    return list(_rest_tokens_cached(rest))


@lru_cache(maxsize=1 << 17)  # Namen werden fuer Schluessel, Land, Timeshift usw. mehrfach zerlegt
def _rest_tokens_cached(rest: str) -> tuple[str, ...]:
    rest = drop_hd_plus(rest).translate(_UMLAUT)
    if not rest.isascii():  # Akzente entfernen ("Français" -> "francais"); reine ASCII-Namen brauchen das nicht
        rest = unicodedata.normalize("NFKD", rest)
        rest = "".join(c for c in rest if not unicodedata.combining(c))
    rest = rest.lower()
    rest = rest.replace("&", " and ").replace("+", " plus ")
    toks = re.findall(r"[^\W_]+", rest)
    kept = [t for t in toks if t not in QUALITY and not _QUALITY_RE.match(t)]
    # "UHD 1", "HD 2": bliebe nur eine Zahl uebrig, ist das Qualitaetswort Teil des Namens
    return tuple(kept if any(not t.isdigit() for t in kept) else toks)


def normalize(name: str) -> str:
    """Vergleichsschluessel: ohne Laenderpraefix, Qualitaetstags, Umlaute, Sonderzeichen."""
    return "".join(_tokens(name))[:150]


_COUNTRY_WORD_CC = {"deutschland": "de", "germany": "de", "german": "de", "deutsch": "de", "austria": "at",
                    "oesterreich": "at", "schweiz": "ch", "switzerland": "ch", "england": "uk", "britain": "uk",
                    "france": "fr", "italia": "it", "italy": "it", "espana": "es", "spain": "es", "nederland": "nl",
                    "polska": "pl", "turkiye": "tr"}


def name_keys(name: str) -> list[str]:
    """Hauptschluessel + Varianten: ohne Laenderwort am Ende, ohne angehaengtes 'plus' (HD+), ohne Klammern
    ('GEO TV (NA)'), ohne Quellen-Kuerzel ('PLUTO - 48 Hours')."""
    return name_keys_full(name)[0]


def key_countries(name: str) -> dict[str, str]:
    """Schluessel, die durch Abschneiden eines Laender-/Sprachkuerzels entstanden sind -> dieses Land.
    "FRANCE 24 AR" -> {"france24": "ar"}: ein Treffer muss dann aus dieser Region kommen (nicht France 24 franzoesisch)."""
    return name_keys_full(name)[1]


def name_keys_full(name: str) -> tuple[list[str], dict[str, str], set[str]]:
    """-> (Schluessel, {Schluessel ohne Laenderkuerzel: Land}, schwache Schluessel). Schwach = nur durch Abschneiden
    eines Fuellworts entstanden ("AXS TV" -> "axs"): zaehlt nur, wenn es keinen genauen Treffer gibt."""
    keys, req, weak = _name_keys_cached(name or "")
    return list(keys), dict(req), set(weak)  # Kopien: Aufrufer duerfen veraendern


def _filler_variants(toks: tuple[str, ...] | list[str]) -> list[str]:
    """Schwache Varianten: ohne Fuellwort am Ende, ohne fuehrendes "The", ohne angeklebtes "HD" ("SYFYHD")."""
    t = list(toks)
    out: list[str] = []
    if len(t) > 1 and t[0] == "the":
        t = t[1:]
        out.append("".join(t))
    if len(t) > 1 and t[-1] in _FILLER_TAIL:
        t = t[:-1]
        out.append("".join(t))
    if t and len(t[-1]) >= 5 and t[-1].endswith("hd") and t[-1][:-2].isalpha():
        out.append("".join(t[:-1] + [t[-1][:-2]]))
    return [v for v in out if len(v) >= 3 and not v.isdigit()]


@lru_cache(maxsize=1 << 17)
def _name_keys_cached(name: str) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...], frozenset[str]]:
    _, rest = split_prefix((name or "")[:500])
    rests = [rest]
    no_br = _BRACKETS_RE.sub(" ", rest)
    if no_br != rest:
        rests.append(no_br)
    m = _DASH_TAG_RE.match(rest)
    if m:
        rests.append(rest[m.end():])
    # nur die letzte Klammer weg - meist Plattform/Quelle: "UniMas (West) (DirecTV US)" -> "UniMas (West)"
    last_br = re.sub(r"\s*(?:\([^()]*\)|\[[^\]]*\])\s*$", "", rest)
    if last_br != rest and last_br not in rests and _BRACKETS_RE.search(last_br):
        rests.append(last_br)
    keys: list[str] = []
    req: dict[str, str] = {}
    plain: set[str] = set()
    weak: set[str] = set()
    for r in rests:
        toks = _rest_tokens(r)
        if not toks:
            continue
        keys.append("".join(toks)[:150])
        plain.add(keys[-1])
        t = list(toks)
        cc = ""
        while len(t) > 1 and t[-1] in _COUNTRY_WORDS:
            cc = cc or _CC.get(t[-1]) or _COUNTRY_WORD_CC.get(t[-1], "")
            t = t[:-1]
            k = "".join(t)[:150]
            keys.append(k)
            if cc and k not in plain:
                req.setdefault(k, cc)
        # "RTL HD+" ist RTL (drop_hd_plus). "SPORT1+", "DAZN FAST+", "Bally Sports South Plus" sind eigene Sender -
        # lieber kein Programm als das des Hauptsenders.
        for variant in _filler_variants(toks):
            keys.append(variant[:150])
            weak.add(keys[-1])
    # "Crime + Investigation" = "Crime & Investigation" - nur zwischen zwei Woertern, ein "+" am Ende bleibt immer
    for r in rests:
        toks = _rest_tokens(r)
        for i in range(1, len(toks) - 1):
            if toks[i] in ("plus", "and") and toks[i - 1].isalpha() and toks[i + 1].isalpha():
                keys.append("".join([*toks[:i], "and" if toks[i] == "plus" else "plus", *toks[i + 1:]])[:150])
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
    strong = [k for k in keys if k not in weak] + list(plain)
    return tuple(out), tuple(req.items()), frozenset(weak - set(strong))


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


_DIGITS_RE = re.compile(r"\d+")


def _digits(key: str) -> tuple[str, ...]:
    return tuple(_DIGITS_RE.findall(key))


_US_NETWORK_RE = re.compile(r"\b(?:nbc|cbs|abc|fox|pbs|cw|univision|telemundo|unimas|mynetwork)\b", re.I)
_US_STATES = frozenset("""al ak az ar ca co ct de fl ga hi id il in ia ks ky la me md ma mi mn ms mo mt ne nv nh nj nm
ny nc nd oh ok or pa ri sc sd tn tx ut vt va wa wv wi wy dc""".split())


def country_hint(name: str, epg_id: str, fallback: str = "") -> str | None:
    """Land eines Provider-Kanals: Kuerzel im Namen, sonst Kategorie bzw. ID-Endung. US-Lokalsender tragen oft den
    Bundesstaat vor dem Namen ("AZ: PHOENIX: UNIVISION 33 KTVW-DT", "IL: CHICAGO: …") - das ist nicht Aserbaidschan
    oder Israel: Rufzeichen bzw. Bundesstaat in einer US-Kategorie ergeben "us"."""
    code, _ = split_prefix(name)
    us_network = bool(_US_NETWORK_RE.search(name or ""))
    if code and code == fallback and not us_network:  # "DE: DAZN 1 (WEB)" in "DE|": kein Rufzeichen aus Delaware
        return code
    if (code is None or code in _US_STATES or fallback == "us" or us_network) and (
            callsign_keys(name) or (fallback == "us" and code in _US_STATES)):
        return "us"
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


_SFX_RE = re.compile(r"^([a-z]{2,5}?)(?:\d+|_[a-z0-9_]+)?$")


def suffix_country(cid: str) -> str:
    """Land aus der ID-Endung: "DAZN2.es" -> es, epgshare01 "CNN.HD.us2" / "WNBC-DT.us_locals1" -> us."""
    if "." not in cid:
        return ""
    sfx = cid.rsplit(".", 1)[1].lower()
    if sfx in _CC:
        return _CC[sfx]
    m = _SFX_RE.match(sfx)
    return _CC.get(m.group(1), "") if m else ""


def same_region(a: str, b: str) -> bool:
    return a == b or any(a in r and b in r for r in _REGIONS)


def is_foreign(hint: str | None, cid: str, cc: str = "") -> bool:
    """Kanal-ID endet auf ein ANDERES Land als der Provider-Kanal ("DE: DAZN 2" vs "DAZN2.es").
    `cc`: Land aus dem Anzeigenamen bzw. der Quelle, wenn die ID keins verraet (epg.pw: "12345" = "Relax [CZ]")."""
    if not hint:
        return False
    code = suffix_country(cid) or cc
    return bool(code) and not same_region(hint, code)


def cand_country(cid: str, cc: str = "") -> str:
    """Land eines Quell-Kanals: ID-Endung ("DAZN2.es") oder Land aus dem Anzeigenamen ("Relax [CZ]")."""
    return suffix_country(cid) or cc


def infer_source_countries(indexes: list[SourceIndex], min_share: float = 0.5, min_votes: int = 20) -> None:
    """Quellen ohne Laenderangaben (guiaiptv: "Ten", "TCM HD", "BBC Earth") bekommen ein Standard-Land: das Land,
    das andere Quellen fuer dieselben Sendernamen meist angeben ("La 1" = La1.es ...). Sonst wuerde das spanische
    "TCM HD" als passendes EPG fuer "US: TCM" gelten."""
    for s in indexes:
        known = sum(1 for cid in s.ids.values() if suffix_country(cid) or s.countries.get(cid))
        if not s.ids or known >= 0.3 * len(s.ids):
            continue
        votes: Counter = Counter()
        for key in s.names:
            seen: set[str] = set()
            for o in indexes:
                if o is s:
                    continue
                for ocid in o.names.get(key, ()):
                    c = cand_country(ocid, o.countries.get(ocid, ""))
                    if c:
                        seen.add(c)
            if len(seen) == 1:  # nur eindeutige Sender zaehlen (CNN, Discovery ... gibt es ueberall)
                votes[seen.pop()] += 1
        if votes:
            top, n = votes.most_common(1)[0]
            if n >= min_votes and n >= min_share * sum(votes.values()):
                s.default_country = top


# Ausspielwege einer Zeitzone: "Starz (Pacific)", "HBO West" - nur fuer Kanaele, die das auch im Namen tragen
_FEED_RE = re.compile(r"\b(pacific|west|western|mountain)\b")
# Sprachfassung in Klammern ("CH: MY SPORTS 1 HD (FR)"): eigener Sender mit eigenem Programm. Ein EPG-Kanal ueber den
# Namen passt nur, wenn er dieselbe Sprache traegt - die Landessprache des Senders ("(DE)" in DE) zaehlt nicht.
# UHD-Sender sind eigene Sender ("Sky Sport Bundesliga UHD" zeigt nicht das Programm von "Sky Sport Bundesliga 1"):
# ein EPG-Kanal mit UHD/4K in der ID passt ueber den Namen nur zu einem Sender, der selbst UHD/4K heisst. Nur die ID:
# Anzeigenamen im Anbieter-EPG sind Sendernamen mit Streamqualitaet ("UK: ITV 1 4K" fuer itv1.uk).
_UHD_RE = re.compile(r"uhd(?=\b|_|\.|$)|4k(?=\b|_|\.|$)|\b2160p?\b|ᵁᴴᴰ", re.I)
_LANG_TAG_RE = re.compile(r"\((fr|it|en|es|de|pt|tr|ar|nl|pl)\)", re.I)
_LANG_WORDS = {"fr": r"fr|f|french|fran[cç]ais|romandie", "it": r"it|i|italian|italiano", "en": r"en|english",
               "es": r"es|spanish|espa[nñ]ol|castellano", "de": r"de|d|german|deutsch", "pt": r"pt|portugu[eê]s",
               "tr": r"tr|turkish|t[uü]rk[cç]e", "ar": r"ar|arabic", "nl": r"nl|dutch|nederlands", "pl": r"pl|polish|polski"}
_PROVIDER_STYLE_RE = re.compile(r"^\s*[A-Z][A-Z0-9&+]{1,5}\s*[:|]\s*\S")  # "CH: MY SPORTS 1 (FR)" = Sendername
_LANG_RX = {k: re.compile(rf"(?:\b|_)(?:{v})(?:\b|_)", re.I) for k, v in _LANG_WORDS.items()}
_HOME_LANG = {"de": "de", "at": "de", "ch": "de", "uk": "en", "us": "en", "ie": "en", "au": "en", "ca": "en",
              "es": "es", "it": "it", "fr": "fr", "pt": "pt", "tr": "tr", "nl": "nl", "pl": "pl"}

# Zeitversetzte Sender: "ATV 4K +6H", "TMC +1 HEVC", "E4 (+1)". Russische "+2/+4/+7" sind Orbit-Fassungen fuer
# oestliche Zeitzonen (also FRUEHER) - dort wird nichts verschoben.
_SHIFT_RE = re.compile(r"(?:^|\s)\(?\+\s?(\d{1,2})\s?(?:h|hr|hrs|hours?|std)?\)?(?=\s|$)", re.I)
_ID_SHIFT_RE = re.compile(r"(?:\+|plus)[ ._-]?\d|time ?shift|\dh(?:\.|$)", re.I)  # ID nennt die Verschiebung selbst
_NO_SHIFT_COUNTRIES = frozenset({"ru", "ua", "by", "kz", "am", "ge", "az"})


def timeshift(name: str, hint: str | None = None) -> tuple[int, str]:
    """-> (Verschiebung in Sekunden, Name ohne Verschiebung) oder (0, Name)."""
    if hint in _NO_SHIFT_COUNTRIES:
        return 0, name
    _, rest = split_prefix((name or "")[:300])
    m = None
    for m in _SHIFT_RE.finditer(rest):
        pass  # letzter Treffer: "1+1 +2" -> +2
    if m is None and hint in ("uk", "ie"):  # dort auch ohne Leerzeichen: "E4+1", "Film4+1" (anderswo Teil des Namens: "1+1")
        m = re.search(r"(?<=\w)\+()1(?=\s|$)", rest)
    if m is None:
        return 0, name
    hours = int(m.group(1) or 1)
    base = (rest[:m.start()] + " " + rest[m.end():]).strip()
    if not (1 <= hours <= 12 or hours == 24) or not any(not t.isdigit() for t in _rest_tokens(base)):
        return 0, name
    return hours * 3600, base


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
    default_country: str = ""  # Land der Quelle, wenn IDs/Namen keins nennen (infer_source_countries)
    weak: dict[str, set[str]] = field(default_factory=dict)  # Schluessel -> IDs, die ihn nur als Variante tragen
    # Schluessel -> {ID: Land}: nur durch Abschneiden eines Laenderworts entstanden ("Sport1 Austria" -> sport1: at)
    need: dict[str, dict[str, str]] = field(default_factory=dict)
    provider: bool = False  # Anbieter-EPG: Anzeigenamen sind Sendernamen des Anbieters, keine unabhaengige Angabe


@dataclass
class Cand:
    source_idx: int
    src_id: str
    method: str
    score: float = 1.0  # Aehnlichkeit (nur fuzzy < 1)
    hint: bool = False  # ID-Endung passt zum Land des Provider-Kanals
    foreign: bool = False  # ID-Endung nennt ein anderes Land -> zaehlt nicht als Stimme
    country: str = ""  # Land des Kandidaten (ID-Endung oder Anzeigename), "" = unbekannt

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
    shift: int = 0  # Sekunden: zeitversetzter Sender ("ATV +6H") nutzt das EPG des Hauptsenders, verschoben
    hint: str = ""  # Land, mit dem gesucht wurde (Laenderpruefung der Kandidaten)
    ambiguous: bool = False  # Land des Senders unbekannt, der Name gehoert aber zu Sendern mehrerer Laender
    members: list[tuple[int, str]] = field(default_factory=list)  # (Position in der Kanalliste, Name)
    variant: str = ""  # "hd": eigener HD-Sender (siehe engine.split_quality)
    fast: bool = False  # FAST-/Streaming-Sender (Prime, Joyn, Pluto ...): auslaendisches EPG bei exaktem Treffer ok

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
    shift: int = 0  # Sekunden, um die alle Programme verschoben werden (zeitversetzter Sender)


class _Fuzzy:
    """Unscharfe Namenssuche pro Quelle. Nur Namen mit demselben Geruest (Konsonanten und Ziffern, siehe
    identity.skeleton) kommen in Frage - alles andere lehnt safe_fuzzy ohnehin ab. So wird fast nichts verglichen."""

    def __init__(self, sources: list[SourceIndex], threshold: float) -> None:
        self.threshold = threshold
        self.buckets: dict[int, dict[str, list[str]]] = {}
        for s in sources:
            b: dict[str, list[str]] = defaultdict(list)
            for key in s.names:
                if len(key) >= MIN_FUZZY and not key.startswith(CALLSIGN_PREFIX):
                    b[skeleton(key)].append(key)
            self.buckets[s.idx] = b
        self.cache: dict[tuple[int, str], tuple[str, float] | None] = {}

    def lookup(self, si: int, key: str) -> tuple[str, float] | None:
        ck = (si, key)
        if ck in self.cache:
            return self.cache[ck]
        best, best_r = None, 0.0
        for cand in self.buckets.get(si, {}).get(skeleton(key), ()) if len(key) >= MIN_FUZZY else ():
            if cand == key or not safe_fuzzy(key, cand):
                continue
            r = SequenceMatcher(None, cand, key, autojunk=False).ratio()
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
    prefer: str | None = None,
) -> tuple[list[Group], list[int]]:
    """-> (Gruppen, Gruppenindex je Provider-Kanal in Eingabereihenfolge).

    Zwei Phasen: erst Kanaele zu Gruppen (= EPG-Kanal) zusammenfassen, dann je Gruppe EINMAL in allen Quellen suchen -
    mit EINEM Land fuer die ganze Gruppe. Ohne EPG-ID gehoeren nur Kanaele mit gleichem Namen UND gleichem Land
    zusammen: "SPORT1" in DE und AT sind zwei Sender (docs/zuordnung.md). Teilen sich Kanaele mehrerer Laender eine
    EPG-ID, zaehlt `prefer` (Land der Installation), sonst das haeufigste Land.
    `kinds` (je Kanal, aus `classify`): Trennzeilen ('header') werden nicht gesucht und nie zusammengefasst.
    """
    overrides = {k.lower(): v for k, v in (overrides or {}).items()}
    fz = _Fuzzy(sources, threshold) if fuzzy else None
    if junk is None:
        junk = shared_junk_ids(channels, kinds)
    overridden = _override_index(channels, overrides, kinds)
    groups: dict[str, int] = {}
    order: list[Group] = []
    assign: list[int] = []
    members: dict[int, list[tuple]] = defaultdict(list)  # Gruppe -> [(keys, key, epg_l, override, hint, name)]
    base_id: dict[int, str] = {}  # Gruppe -> ID des Hauptsenders, die der Anbieter dem zeitversetzten Sender gibt
    id_keys = _names_by_id(channels, kinds)
    req_of: dict[int, dict[str, str]] = defaultdict(dict)  # Gruppe -> {Schluessel ohne Laenderkuerzel: Land}

    # Phase 1: Gruppen
    for ci, ch in enumerate(channels):
        kind = kinds[ci] if kinds else "channel"
        epg_raw = clean_epg_id(ch.epg_id)
        if epg_raw.lower() in junk:
            epg_raw = ""
        epg_l = epg_raw.lower()
        keys = name_keys(ch.name)
        key = keys[0] if keys else ""
        if epg_l and less_specific_id(key, epg_l) and any(k in s.names for s in sources for k in keys):
            epg_raw = epg_l = ""  # "DAZN BAR 1" mit ID "DAZN.de": der Name ("DAZN1.de") ist genauer
        elif epg_l and kind == "channel" and id_names_other_channel(key, epg_l, sources):
            epg_raw = epg_l = ""  # "SKY SPORT AUSTRIA 1" mit ID "SkySport1.de": die ID gehoert einem anderen Sender
        hint = name_country(ch.name) or country_hint(ch.name, epg_l, ch.hint)
        if epg_l and kind == "channel" and epg_l not in overrides and (
                _id_conflict(key, epg_l, hint) or _id_of_other_country(keys, epg_l, hint, sources)):
            epg_raw = epg_l = ""  # "SPORT1+" mit ID "Sport1.de", "BUNDESLIGA 3" mit "Bundesliga2.de"
        main_id = ""
        if epg_l and kind == "channel" and epg_l not in overrides and _id_of_main_channel(ch.name, epg_l, hint, id_keys):
            main_id, epg_raw, epg_l = epg_l, "", ""  # "E4 +1" mit ID "E4.uk": dessen Programm laeuft eine Stunde spaeter
        if "." in epg_l:
            keys += [k for k in name_keys(epg_l.rsplit(".", 1)[0]) if k not in keys]
        keys += [k for k in callsign_keys(ch.name) if k not in keys]  # US-Lokalsender

        if kind == "header":
            gkey = f"h:{ci}"
        else:
            gkey = epg_l or (f"n:{key}@{hint or ''}" if key else f"s:{ch.stream_id}")
        gi = groups.get(gkey)
        if gi is None:
            gi = groups[gkey] = len(order)
            order.append(Group(epg_id=epg_raw if kind != "header" else "", kind=kind))
        grp = order[gi]
        if main_id:
            base_id.setdefault(gi, main_id)
        assign.append(gi)
        grp.stream_ids.append(ch.stream_id)
        grp.members.append((ci, ch.name))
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
            ov = overridden(ch.name, key, hint)
        if ov:
            grp.override = ov
        _keys, req, weak = name_keys_full(ch.name)
        members[gi].append((keys, key, epg_l, ov, hint, ch.name, weak))
        req_of[gi].update(req)

    # Phase 2: Suche je Gruppe
    for gi, mem in members.items():
        grp = order[gi]
        hints = [m[4] for m in mem if m[4]]
        hint = prefer if prefer and prefer in hints else (Counter(hints).most_common(1)[0][0] if hints else None)
        grp.hint = hint or ""
        req = req_of.get(gi, {})
        feeds = set(_FEED_RE.findall(" ".join(m[5] for m in mem).lower()))
        tags = {t.lower() for m in mem for t in _LANG_TAG_RE.findall(m[5])} - {_HOME_LANG.get(hint or "", "")}
        uhd = any(_UHD_RE.search(m[5]) for m in mem)
        # Zeitversetzter Sender ("ATV 4K +6H") ohne eigenes EPG: EPG des Hauptsenders, spaeter verschoben (siehe unten)
        shift, base = timeshift(mem[0][5], hint) if not grp.epg_id else (0, "")
        base_keys = name_keys(base) if shift else []

        def search(keys: list[str], key: str, epg_l: str, ov: str | None, weak: set[str] = frozenset()) -> None:
            for s in sources:
                found: list[Cand] = []

                def add(cid: str, method: str, score: float = 1.0, need: str = "", src_need: str = "") -> None:
                    cc = s.countries.get(cid, "") or s.default_country
                    country = cand_country(cid, cc)
                    if method in ("name", "variant", "fuzzy"):
                        if s.provider and base_keys and key not in base_keys and (
                                cid.lower() == base_id.get(gi) or _id_key(cid.lower()) in base_keys):
                            return  # Anbieter-EPG: "E4 +1" steht dort unter der ID des Hauptsenders (unverschoben)
                        if s.provider and (cid.lower() in junk or cid.lower() in JUNK_EPG_IDS
                                           or id_names_other_channel(key, cid.lower(), sources)):
                            return  # Anbieter-EPG: Sendername unter fremder oder leerer ID ("TS", "SkySport1.de")
                        if src_need:  # "Sport1 Austria" passt zu "Sport1" nur, wenn der Sender aus AT kommt
                            if not country_fits(hint or "", src_need):
                                return
                            country = src_need
                        # "STARZ EAST" ist nicht "Starz (Pacific)" (3 h spaeter); "FRANCE 24 AR" nicht France 24 FR
                        if set(_FEED_RE.findall(f"{cid} {s.display.get(cid, '')}".lower())) - feeds:
                            return
                        shown = s.display.get(cid, "")
                        if _PROVIDER_STYLE_RE.match(shown):  # Anbieter-EPG: Sendername, keine Aussage ueber das EPG
                            shown = ""
                        if tags and not all(_LANG_RX[t].search(f"{cid} {shown}") for t in tags):
                            return  # "MY SPORTS 1 (FR)" ist nicht "MySports1.ch" (deutsch)
                        if not uhd and _UHD_RE.search(cid):
                            return
                        if need and not country_fits(need, country):
                            return  # "RTL AUSTRIA" ist nicht "RTL.de"
                    found.append(Cand(s.idx, cid, method, score, bool(hint) and country == hint,
                                      method not in ("override", "id") and is_foreign(hint, cid, cc), country))

                if ov and ov.lower() in s.ids:
                    add(s.ids[ov.lower()], "override")
                if epg_l and epg_l in s.ids:
                    add(s.ids[epg_l], "id")
                for k in keys:
                    weak_src = s.weak.get(k, ())
                    src_need = s.need.get(k, {})
                    for cid in s.names.get(k, ()):
                        if s.provider and k != key and id_names_other_channel(k, cid.lower(), sources):
                            continue
                        add(cid, "variant" if k in weak or cid in weak_src else "name", need=req.get(k, ""),
                            src_need=src_need.get(cid, ""))
                if any(c.method in ("override", "id", "name") for c in found):
                    found = [c for c in found if c.method != "variant"]  # "SPORT1" gefunden -> nicht "SPORT1+"
                if fz and key and not any(c.method in ("id", "name", "variant") for c in found):
                    hit = fz.lookup(s.idx, key)
                    if hit:
                        for cid in s.names.get(hit[0], ()):
                            add(cid, "fuzzy", hit[1], src_need=s.need.get(hit[0], {}).get(cid, ""))
                seen: set[str] = set()
                for c in sorted(found, key=Cand.sort_key):
                    if c.src_id.lower() in seen:
                        continue
                    seen.add(c.src_id.lower())
                    if len(seen) > MAX_PER_SOURCE:
                        break
                    grp.add(c)

        done: set[tuple] = set()
        for keys, key, epg_l, ov, _hint, _name, weak in mem:
            sig = (tuple(keys), key, epg_l, ov)
            if sig not in done:  # gleichnamige Kanaele (HD/FHD/RAW-Varianten) nur einmal suchen
                done.add(sig)
                search(keys, key, epg_l, ov, weak)
        if base_keys and not grp.cands and not grp.override:
            search(base_keys, base_keys[0], base_id.get(gi, ""), None)
            if grp.cands:
                grp.shift = shift
        if not hint and not grp.fast:
            _mark_ambiguous(grp)
    return order, assign


def _id_key(epg_l: str) -> str:
    keys = name_keys(epg_l.rsplit(".", 1)[0] if "." in epg_l else epg_l)
    return keys[0] if keys else ""


def _names_by_id(channels: list[ProviderChannel], kinds: list[str] | None) -> set[tuple[str, str]]:
    """(Anbieter-ID, Namensschluessel) aller IDs, die auch ein Sender mit "+" im Namen traegt (Kandidaten fuer Zeitversatz)."""
    ids = {clean_epg_id(ch.epg_id).lower() for ch in channels if ch.epg_id and "+" in ch.name}
    ids.discard("")
    return {(epg_l, normalize(ch.name)) for ci, ch in enumerate(channels)
            if ids and (not kinds or kinds[ci] == "channel") and (epg_l := clean_epg_id(ch.epg_id).lower()) in ids}


def _id_of_main_channel(name: str, epg_l: str, hint: str | None, id_keys: set[tuple[str, str]]) -> bool:
    """Traegt ein zeitversetzter Sender ("UK: E4 +1") die ID seines Hauptsenders? Sicher nur, wenn die ID genau den
    Namen ohne Verschiebung nennt ("E4.uk") oder der Hauptsender dieselbe ID hat. IDs, die die Verschiebung selbst
    nennen ("E4plus1.uk"), bleiben."""
    if "+" not in name:
        return False
    shift, base = timeshift(name, hint)
    if not shift:
        return False
    key = normalize(base)
    return bool(key) and not _ID_SHIFT_RE.search(epg_l) and (_id_key(epg_l) == key or (epg_l, key) in id_keys)


def _id_conflict(key: str, epg_l: str, hint: str | None) -> bool:
    """Widerspricht die Anbieter-ID dem Namen in einem Zusatz, der einen eigenen Sender ausmacht?"""
    if _CALLSIGN_ID_RE.match(epg_l):  # "WNBC-DT2.us_locals1": Unterkanal, keine Sendernummer
        return False
    keys = name_keys(epg_l.rsplit(".", 1)[0] if "." in epg_l else epg_l)
    return bool(keys) and conflicting_id(key, keys[0], suffix_country(epg_l), hint or "")


def _id_of_other_country(keys: list[str], epg_l: str, hint: str | None, sources: list[SourceIndex]) -> bool:
    """Deutscher Sender mit britischer ID ("SKYGO: SKY SPORT NEWS" in DE, ID "SkySportsNews.uk"): kennt eine Quelle den
    Namen im eigenen Land, gilt der Name. Sonst bleibt die ID (internationale Sender)."""
    if not hint or not is_foreign(hint, epg_l):
        return False
    return any(cand_country(cid, s.countries.get(cid, "") or s.default_country) == hint
               for s in sources for k in keys[:1] for cid in s.names.get(k, ()))


def _mark_ambiguous(grp: Group) -> None:
    """Ohne Land im Namen, in der Kategorie oder der ID darf keine Quelle geraten werden: Kennen die Quellen den
    Namen aus mehreren Laendern, gelten alle als fremd - verwendet wird nur, was dort dasselbe Programm hat."""
    named = [c for c in grp.cands.values() if c.method in ("name", "variant", "fuzzy")]
    if len({c.country for c in named if c.country}) < 2:
        return
    grp.ambiguous = True
    for c in named:
        c.foreign = bool(c.country)


def override_key(name: str, hint: str | None) -> str:
    """Schluessel einer manuellen Zuordnung: Name mit Land ("sport1@at"), damit sie nicht fuer den gleichnamigen
    Sender eines anderen Landes gilt."""
    return f"{normalize(name)}@{hint}" if hint else normalize(name)


def channel_hint(name: str, epg_id: str, category_hint: str) -> str:
    """Land eines Anbieter-Kanals, wie die Suche es verwendet."""
    return name_country(name) or country_hint(name, clean_epg_id(epg_id).lower(), category_hint) or ""


def _override_index(channels: list[ProviderChannel], overrides: dict[str, str], kinds: list[str] | None):
    """-> Funktion (Name, Schluessel, Land) -> manuelle Zuordnung oder None. Zuordnungen aus Versionen vor 2.10
    kennen kein Land: Gibt es den Namen in mehreren Laendern, gelten sie nur, wo die Ziel-ID nicht widerspricht."""
    if not overrides:
        return lambda name, key, hint: None
    lands: dict[str, set[str]] = defaultdict(set)
    for ci, ch in enumerate(channels):
        if not kinds or kinds[ci] != "header":
            k = normalize(ch.name)
            if k in overrides:
                lands[k].add(channel_hint(ch.name, ch.epg_id, ch.hint))

    def find(name: str, key: str, hint: str | None) -> str | None:
        own = overrides.get(f"{key}@{hint}") if hint else None
        if own:
            return own
        old = overrides.get(key)
        if old and hint and len(lands.get(key, ())) > 1:
            target = suffix_country(old)
            if target and target != hint and (target in lands[key] or not same_region(hint, target)):
                return None
        return old
    return find


class Suggester:
    """Aehnliche Kanaele aus allen Quellen fuer Kanaele ohne Treffer (Wort-Index + Aehnlichkeit).

    Nur zur Anzeige im Panel ("Meintest du ...?") - Vorschlaege werden nie automatisch verwendet.
    """

    MAX_POSTING = 150  # Woerter, die in mehr Kanaelen vorkommen ("tv", "sport"), sind zu unspezifisch
    MAX_COMPARE = 12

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
        # nur die Kanaele mit den meisten gemeinsamen Woertern genauer vergleichen (Anzeige-Hilfe, kein Treffer)
        best = heapq.nlargest(self.MAX_COMPARE, hits.items(), key=lambda kv: kv[1]) \
            if len(hits) > self.MAX_COMPARE else hits.items()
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
