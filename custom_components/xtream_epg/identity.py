"""Senderidentitaet: Was macht zwei Namen zu zwei Sendern? (keine Home-Assistant-Imports)

Grundsatz: Ein falsch zusammengefuehrter Sender ist schlimmer als ein nicht erkannter. Reine Schreibweise ("Sport 1",
"SPORT1", "sky sports news"/"sky sport news") trennt nicht; Zusaetze ("+", Nummern, Extra, News ...) und Laender trennen
immer. Alles, was hier nicht eindeutig ist, bleibt getrennt. Regeln und Beispiele: docs/zuordnung.md.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

# Zusaetze, die aus einem Sender einen anderen machen (klein, ohne Leer- und Sonderzeichen)
QUALIFIERS = frozenset({
    "plus", "extra", "xtra", "news", "max", "maxx", "gold", "classic", "classics", "kids", "junior", "jr", "family",
    "action", "comedy", "crime", "doku", "nature", "wild", "music", "hits", "event", "events", "live", "play", "mix",
    "austria", "schweiz", "switzerland", "deutschland", "germany", "oesterreich", "france", "italia", "espana",
    "nederland", "polska", "turkiye", "uk", "international", "europe", "west", "east", "uhd",
})
_LAND = {"austria": "at", "oesterreich": "at", "schweiz": "ch", "switzerland": "ch", "deutschland": "de",
         "germany": "de", "france": "fr", "italia": "it", "espana": "es", "nederland": "nl", "polska": "pl",
         "turkiye": "tr", "uk": "uk"}
# Zusaetze, die Anbieter in der ID oft mehr oder weniger angeben, ohne einen anderen Sender zu meinen
# ("CNN" mit ID "CNNInternational", "BLOOMBERG" mit "BloombergEurope")
_LOOSE_IN_ID = frozenset({"international", "europe", "live", "uhd", "east"})

# Sammelkuerzel, die mehrere Laender meinen: dort genuegt dieselbe Region
_MACRO = {"ar": {"ar", "sa", "ae", "eg", "kw", "qa", "iq", "jo", "lb", "ma", "dz", "tn", "sy"},
          "ex": {"ex", "rs", "hr", "ba", "si", "mk", "me"}, "afr": {"afr", "za", "ng", "ke"},
          "asia": {"asia", "in", "pk", "bd", "lk", "np", "ph", "th", "my", "id", "sg", "vn", "hk", "tw", "cn"},
          "latam": {"latam", "mx", "co", "cl", "pe", "ve"}, "ku": {"ku", "iq"}}


def country_fits(need: str, have: str) -> bool:
    """Genau dasselbe Land (oder dieselbe Sammelregion wie "ar"). Unbekanntes Land passt nie."""
    return bool(need and have) and (need == have or have in _MACRO.get(need, ()) or need in _MACRO.get(have, ()))


_COUNTRY_TAIL_RE = re.compile(
    r"(?:^|\s)(?:(austria|österreich|oesterreich|schweiz|switzerland|deutschland|germany|polska|nederland|españa|espana)"
    r"|[(\[]\s*(at|aut|ch|sui|uk|us|usa)\s*[)\]])"
    r"(?:\s+(?:hd|fhd|uhd|sd|4k|8k|hevc|h265|raw|lq|hq|vip|low|\d{3,4}p|\d{2,3}fps|[(\[][^)\]]*[)\]]|\W+))*\s*$", re.I)
_TAIL_CC = {"austria": "at", "österreich": "at", "oesterreich": "at", "aut": "at", "schweiz": "ch", "switzerland": "ch",
            "sui": "ch", "deutschland": "de", "germany": "de", "polska": "pl", "nederland": "nl", "españa": "es",
            "espana": "es", "usa": "us"}


@lru_cache(maxsize=1 << 16)
def name_country(name: str) -> str:
    """Land, das der Name selbst am Ende nennt: "RTL AUSTRIA", "SPORT1 (AT) HD" -> at. Es ist genauer als das Praefix
    des Anbieters ("DE: SERVUS TV (AT)"). Sprachkuerzel wie "(FR)" sind kein Land - "(AT)" und "(CH)" schon."""
    low = name.lower()
    if not any(w in low for w in ("(", "[", "austria", "sterreich", "schweiz", "switz", "deutschland", "germany",
                                  "polska", "nederland", "espa")):
        return ""  # der Normalfall, ohne Regex
    text = " ".join(unicodedata.normalize("NFKC", _TAG_CHARS_RE.sub(" ", name)).split())
    m = _COUNTRY_TAIL_RE.search(text)
    if not m or not re.search(r"\w", re.sub(r"^[^:|]{1,8}[:|]", "", text[:m.start()])):
        return ""  # "DE| GERMANY": das Land ist der ganze Name
    word = (m.group(1) or m.group(2)).lower()
    return _TAIL_CC.get(word, word)


_TAG_CHARS_RE = re.compile("[\u02b0-\u02ff\u1d2c-\u1d6a\u1d78\u1d9b-\u1dbf\u2070-\u209f\u2c7c\u2c7d\ua7f8\ua7f9²³¹◉]+")
_SUP_HD_PLUS_RE = re.compile(r"(ᴴᴰ|\bHD)\s*(?:⁺|ᴾᴸᵁˢ|ᵖˡᵘˢ)", re.I)
_SUP_PLUS_RE = re.compile("⁺([⁰¹²³⁴⁵⁶⁷⁸⁹]*)|ᴾᴸᵁˢ|ᵖˡᵘˢ")


def plus_tags(name: str) -> str:
    """Hochgestelltes Plus gehoert zum Namen ("SPORT1⁺", "SPORT1 ᴾᴸᵁˢ") und darf nicht mit den Qualitaets-Tags
    wegfallen - ausser bei "HD⁺", das ist nur der Empfangsweg."""
    if "⁺" not in name and "ᴾᴸᵁˢ" not in name and "ᵖˡᵘˢ" not in name:
        return name
    name = _SUP_HD_PLUS_RE.sub(r"\1", name)
    return _SUP_PLUS_RE.sub(lambda m: "+" + unicodedata.normalize("NFKC", m.group(1) or ""), name)


_HD_PLUS_RE = re.compile(r"\b((?:u|f)?hd)\s*(?:\+|plus\b)", re.I)


def drop_hd_plus(name: str) -> str:
    """"RTL HD+" -> "RTL HD": Plattform, kein eigener Sender (anders als "RTL+")."""
    return _HD_PLUS_RE.sub(r"\1", name)


def same_sports(a: str, b: str) -> bool:
    """"skysportnews" = "skysportsnews"."""
    return a.replace("sports", "sport") == b.replace("sports", "sport")


_NUM_RE = re.compile(r"\d+")


def conflicting_id(key: str, id_key: str, id_country: str, hint: str) -> bool:
    """Nennt die EPG-ID des Anbieters erkennbar einen anderen Sender als der Name? key/id_key: normalisierte
    Schluessel. True: "SPORT1+" mit "Sport1.de", "SPORT1" mit "Sport1News.de", "BUNDESLIGA 3" mit "Bundesliga2.de",
    "RTL AUSTRIA" mit "RTL.de". Fehlt die Nummer nur ("DAZN 1" mit "DAZN.de"), entscheidet less_specific_id."""
    a, b = key.replace("sports", "sport"), id_key.replace("sports", "sport")
    if not a or not b or a == b:
        return False
    if a.endswith("plus") and "plus" not in b and len(a) > 5:
        return True
    long, short = (a, b) if len(a) > len(b) else (b, a)
    if len(short) >= 2 and long.startswith(short):
        rest = long[len(short):]
        if rest in QUALIFIERS and not short.endswith(rest):  # "MOVISTAR PLUS+" mit "MovistarPlus.es"
            land = _LAND.get(rest)
            if land:  # "SIXX AUSTRIA" mit "sixx.at", "MTV" mit "mtvgermany.de": dasselbe Land
                return land != (id_country if long is a else hint)
            return not (long is b and rest in _LOOSE_IN_ID)
    na, nb = _NUM_RE.findall(a), _NUM_RE.findall(b)
    if na and nb and not set(na) & set(nb) and all(len(n) <= 2 for n in na + nb):
        return SequenceMatcher(None, _NUM_RE.sub("", a), _NUM_RE.sub("", b), autojunk=False).ratio() >= 0.6
    return False


# ---------- Unscharfe Treffer ----------
_SAME_LETTER = {frozenset(p) for p in ("ck", "iy", "sz", "vw", "ou")}
_SMALL_WORDS = frozenset({"tv", "de", "la", "le", "el", "fc", "of", "and"})
_FUZZY_QUALIFIERS = QUALIFIERS - {"jr", "uk", "mix", "live", "play", "max"} | {"alternate", "ohio"}
MIN_FUZZY = 7


_SKELETON_DROP_RE = re.compile(r"tv|fc|and|of|de|la|le|el|[aeiouyhsz]")
_SKELETON_MAP = str.maketrans({"k": "c", "w": "v"})
_DOUBLE_RE = re.compile(r"([a-z])\1+")


@lru_cache(maxsize=1 << 17)
def skeleton(key: str) -> str:
    """Was nach allen Schreibweisen gleich bleibt, die safe_fuzzy erlaubt: "discoverychanel" = "discoverychannel"."""
    return _DOUBLE_RE.sub(r"\1", _SKELETON_DROP_RE.sub("", _spelling(key)).translate(_SKELETON_MAP))


def _spelling(key: str) -> str:
    return key.replace("xtra", "extra").replace("eextra", "extra").replace("internacional", "international")


def safe_fuzzy(a: str, b: str) -> bool:
    """Ist der Unterschied zweier aehnlicher Schluessel nur Schreibweise? Erlaubt: einzelner Vokal, "s" oder "h", doppelter
    Buchstabe, verwandte Buchstaben (c/k, i/y ...), ein Fuellwort wie "tv". Alles andere - ausgetauschte oder zusaetzliche
    Woerter, einzelne Konsonanten ("cnn"/"cnbc", "sportmix"/"sportmax", "jazz"/"djazz") - ist ein anderer Sender."""
    a, b = _spelling(a), _spelling(b)
    if a == b:
        return True
    if min(len(a), len(b)) < MIN_FUZZY:
        return False
    if any((q in a) != (q in b) for q in _FUZZY_QUALIFIERS):
        return False
    edits = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        x, y = a[i1:i2], b[j1:j2]
        if op == "replace":
            if len(x) != 1 or len(y) != 1 or frozenset(x + y) not in _SAME_LETTER:
                return False
            edits += 1
            continue
        text, at, block = (a, i1, x) if x else (b, j1, y)
        if block in _SMALL_WORDS:
            edits += 1
            continue
        if len(block) != 1:
            return False
        doubled = block in (text[at - 1:at], text[at + 1:at + 2])
        if not (doubled or block in "aeiouyhs"):
            return False
        if at in (0, len(text) - 1) and block not in "se" and not doubled:
            return False  # "sporta"/"sport": angehaengter Buchstabe ist oft eine Fassung
        edits += 1
    return edits <= 3
