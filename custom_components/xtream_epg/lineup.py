"""Kuratierte Playlist: aus der kompletten Xtream-Liste eine aufgeraeumte Auswahl bauen (keine Home-Assistant-Imports).

Live: nur gewaehlte Laender, gleiche Sender aus verschiedenen Paketen ("WOW Entertainment", "SKY GO CINEMA")
werden zu einem Eintrag mit der besten Quelle zusammengefasst, Namen bereinigt. Laender mit allen Sendern bekommen Gruppen
nach Inhalt ("DE | Sport", "DE | Unterhaltung" ...), Laender mit "Sport + Top" je eine Gruppe Top-Sender und Sport.
Filme/Serien: Kategorien der gewaehlten Sprachen, nach Streaming-Dienst gebuendelt, Titel bereinigt, Doppelte entfernt.
Die IDs der Live-Sender bleiben ueber Aktualisierungen stabil (Favoriten im Player gehen nicht verloren).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from datetime import datetime
from typing import Any

from .events import drop_reason
from .identity import drop_hd_plus, name_country
from .lineup_rules import (
    EVENT_NAME_ALIASES, MIN_VOD_GROUP, VOD_GENRES, BRACKET_WORDS, BRANDS, CANON, COUNTRY_WORDS, EVENTS_GROUP, FALLBACK_GROUP, QUALITY_WORDS, TAIL_WORDS, VOD_BRANDS, VOD_LANG,
    VOD_LANG_WORDS, ADULT_RE, TOP, SPORT_RE, SPORT_GROUPS, TOP_GROUP, SPORT_GROUP, LOOP_RE, ALIASES, CAT_GENRE_WORDS,
    EVENT_CAT_DROP, EVENTS_PREFIX, GENRE_FALLBACK, GENRE_SHARED, GENRE_WORDS, GENRES, OLD_GENRES, REGIONS, REPLAY_RE,
    TOP_COUNT, TOP_MORE,
)
from .matcher import _rest_tokens, classify, country_hint, normalize, split_prefix
from .quality import RANK, claimed
from .rights import family, rank as rights_rank

# je Gruppe ein gemeinsamer Ausdruck (schnelle Vorauswahl), danach das einzelne Muster fuer die Reihenfolge
_BRANDS = {cc: [(g, re.compile("|".join(f"(?:{p})" for p in pats)), [re.compile(p) for p in pats]) for g, pats in rules]
           for cc, rules in BRANDS.items()}
_VOD_BRANDS = [(g, re.compile(p)) for g, p in VOD_BRANDS]
_EVENT_NAME_ALIASES = [(re.compile(p, re.I), r) for p, r in EVENT_NAME_ALIASES]
_VOD_GENRES = [(g, re.compile(p)) for g, p in VOD_GENRES]
_BRACKET_RE = re.compile(r"[(\[]([^()\[\]]*)[)\]]")
_YEAR_RE = re.compile(r"\s*(?:[-–|]\s*)?[(\[]?\b((?:19|20)\d\d)\b[)\]]?\s*$")
_EDGE = " -–—|:•·_,.*#=~/&"
_VOWELS = set("aeiouäöüy")
NO_ORDER = 10_000
_COUNTRY_IN_TEXT = r"\b(?:austria|oesterreich|schweiz|switzerland|deutschland|germany|polska|nederland|espana)$"
_ADULT_RE = re.compile(ADULT_RE, re.I)
_SPORT_RE = re.compile(SPORT_RE)
_PPV_CAT_RE = re.compile(r"\b(ppv|pay ?per ?view|events?|live)\b")
_247_RE = re.compile(LOOP_RE, re.I)
_EVENT_CAT_RE = re.compile(r"ppv|24 ?/ ?7|24-7|event|replay|pay ?per ?view")
_REPLAY_RE = re.compile(REPLAY_RE, re.I)
_REGIONS = {cc: [(k, re.compile("|".join(f"(?:{p})" for p in pats))) for k, _, pats in rules]
            for cc, rules in REGIONS.items()}
_ALIASES = {cc: (re.compile("|".join(f"(?:{p})" for p, _ in pats)), [(re.compile(p), n) for p, n in pats])
            for cc, pats in ALIASES.items()}
_GENRE_WORDS = [(g, re.compile(p)) for g, p in GENRE_WORDS]
_CAT_GENRE_WORDS = [(g, re.compile(p)) for g, p in CAT_GENRE_WORDS]
_GENRE_SET = frozenset(GENRES)
_EVENT_DROP_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(w) for w in EVENT_CAT_DROP), key=len, reverse=True))
                            + r")\b", re.I)


def _word(tok: str) -> str:
    return tok.strip("()[]{}|:,.!?*#-–").lower()


def _letters(s: str) -> bool:
    return bool(re.search(r"[^\W\d_]", s))


def _smart_case(text: str) -> str:
    """Nur fuer Namen in GROSSBUCHSTABEN: "SKY CINEMA PREMIEREN" -> "Sky Cinema Premieren", "RTL" bleibt."""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.7:
        return text

    def fix(tok: str) -> str:
        core = tok.strip("()[]|:,!?+")  # "DISCOVERY+" -> "Discovery+"
        low = core.lower()
        if low in CANON:
            out = CANON[low]
        elif "-" in core and low not in CANON:  # "ARD-ALPHA" -> "ARD-Alpha"
            out = "-".join(fix(p) for p in core.split("-"))
        elif m := re.fullmatch(r"(\d+)(ST|ND|RD|TH)", core):  # "13TH Street" -> "13th Street"
            out = m.group(1) + m.group(2).lower()
        elif not core.isalpha() or (len(core) <= 3 and not _VOWELS & set(low)):
            out = core  # "S1", "ATV2", "RTL", "CNN"
        else:
            out = core.capitalize()
        return tok.replace(core, out, 1) if core else tok

    return " ".join(fix(t) for t in text.split())


@lru_cache(maxsize=1 << 16)
def tidy(name: str, title: bool = False) -> str:
    """Kanal- oder Titelname ohne Laender-Praefix, Qualitaets- und Anbieter-Tags, sauber geschrieben.
    title=True (Filme/Serien): Qualitaetsangaben nur am Ende oder in Klammern entfernen."""
    _, rest = split_prefix(name or "")
    rest = drop_hd_plus(unicodedata.normalize("NFKC", rest))
    rest = re.sub(r"(?<=\w)\s+\+(?=\s|$)", "+", rest)  # "SPORT1 + HD" -> "SPORT1+": das Plus gehoert zum Namen

    def bracket(m: re.Match) -> str:
        words = [_word(t) for t in m.group(1).split()]
        # "(A)", "(D)": Einspeisungs-Kennungen bei US-Lokalsendern
        drop = all(w in BRACKET_WORDS or w in COUNTRY_WORDS or not w for w in words) or re.fullmatch(r"\s*\w\s*", m.group(1))
        return " " if drop else m.group(0)

    cleaned = _BRACKET_RE.sub(bracket, rest)
    toks = cleaned.split()
    if not title:  # "HD/4K" zaehlt wie "HD"
        toks = [t for t in toks if not all(_word(p) in QUALITY_WORDS for p in t.split("/") if p)]
    while toks and (_word(toks[-1]) in TAIL_WORDS or not _letters(toks[-1]) and not re.search(r"\d", toks[-1])):
        toks.pop()
    out = " ".join(toks).strip(_EDGE)
    if not _letters(re.sub(r"\d", "", out)):  # "UHD 1": ohne das Wort bliebe nur die Zahl
        out = re.sub(r"\s+", " ", rest).strip(_EDGE)
    return _smart_case(re.sub(r"\s+", " ", out)) if out else ""


def tidy_title(name: str, year: Any = None) -> str:
    """Film/Serie: "DE - THE BATMAN - 2022 [4K]" -> "The Batman (2022)"."""
    text = tidy(name, title=True)
    m = _YEAR_RE.search(text)
    found = m.group(1) if m else None
    if m:
        text = text[:m.start()].strip(_EDGE)
    if not found:
        y = str(year or "")[:4]
        found = y if re.fullmatch(r"(19|20)\d\d", y) else None
    return f"{text} ({found})" if found and text else text or name


def match_text(name: str) -> str:
    """Vergleichstext fuer Regeln und Doppelte: "Sat.1 Gold" -> "sat 1 gold"."""
    return " ".join(_rest_tokens(name))


def _top_list(cc: str) -> list[tuple[str, str]]:
    """Rangliste der wichtigsten Sender: TOP, dann TOP_MORE (genaue Namen werden zu Mustern)."""
    more = [m if isinstance(m, tuple) else ("^" + re.escape(match_text(m)) + "$", m) for m in TOP_MORE.get(cc, ())]
    return [*TOP.get(cc, ()), *more]


TOP_ALL = {cc: _top_list(cc) for cc in {*TOP, *TOP_MORE}}
_TOP = {cc: (re.compile("|".join(f"(?:{p})" for p, _ in pats)), [re.compile(p) for p, _ in pats])
        for cc, pats in TOP_ALL.items()}


def is_replay(name: str, cat_name: str) -> bool:
    """Wiederholungs-Kanal oder -Kategorie ("Bundesliga Replay", "DE| LALIGA REPLAY")."""
    return bool(_REPLAY_RE.search(name) or _REPLAY_RE.search(cat_name))


def region(cc: str, text: str) -> str | None:
    """Region eines Regionalsenders ("br fernsehen sued" -> "by")."""
    return next((k for k, rx in _REGIONS.get(cc, ()) if rx.search(text)), None)


def dedupe_key(text: str) -> str:
    """"Sky Sports Football" und "Sky Sport Football" sind derselbe Sender."""
    return re.sub(r"\bsports\b", "sport", text).replace(" ", "")


def event_name(name: str) -> str:
    """PPV-Kanaele tragen das aktuelle Spiel im Namen ("End | Pacers vs. Clippers | ... | DE: SOCCER PPV 1"):
    in der Playlist steht der feste Kanalname ("Soccer PPV 1") - das Spiel zeigt das EPG."""
    parts = [p for p in name.split("|") if p.strip()]
    out = tidy(name)
    if len(parts) > 1:
        for p in reversed(parts):
            code, rest = split_prefix(p.strip())
            if code and _letters(rest):
                out = tidy(p.strip())
                break
    for rx, repl in _EVENT_NAME_ALIASES:  # "Dplus PPV 1" -> "Discovery+ PPV 1" (wie die Gruppe)
        out = rx.sub(repl, out)
    return out


@lru_cache(maxsize=1 << 16)
def brand(cc: str, text: str) -> tuple[str, int] | None:
    for group, combined, pats in _BRANDS.get(cc, ()):
        if combined.search(text):
            return group, next(i for i, p in enumerate(pats) if p.search(text))
    return None


@lru_cache(maxsize=1 << 14)
def alias_name(cc: str, text: str) -> str | None:
    """Einheitlicher Name fuer Doppelte unter anderem Namen ("Nitro" = "RTL Nitro", "HR" = "hr-fernsehen")."""
    combined, pats = _ALIASES.get(cc, (None, ()))
    if combined is None or not combined.fullmatch(text):
        return None
    return next(n for p, n in pats if p.fullmatch(text))


def genre(cc: str, text: str, cat_names: list[str]) -> tuple[str, int]:
    """Gruppe nach Inhalt fuer Laender mit allen Sendern: eigene Regel, sonst Sport, Woerter im Namen,
    Kategorie des Anbieters (Mehrheit der Quellen), sonst die Anbieter-Gruppe oder "Unterhaltung"."""
    hit = brand(cc, text)
    if hit and hit[0] in _GENRE_SET:
        return hit
    if (shared := GENRE_SHARED.get(cc)) and (other := brand(shared, text)) and other[0] in _GENRE_SET:
        return other  # Schweiz/Oesterreich: "Disney Channel", "Sky Cinema" wie in Deutschland
    if is_sport(text) or (hit and hit[0] in SPORT_GROUPS):
        return "Sport", NO_ORDER
    for group, pat in _GENRE_WORDS:
        if pat.search(text):
            return group, NO_ORDER
    votes: dict[str, int] = {}
    for cat in cat_names:
        low = match_text(category_label(cat)) if cat else ""
        found = next((g for g, pat in _CAT_GENRE_WORDS if pat.search(low)), None)
        if found:
            votes[found] = votes.get(found, 0) + 1
    if votes:
        return max(votes, key=lambda g: (votes[g], -GENRES.index(g))), NO_ORDER
    return (hit[0], NO_ORDER) if hit else (GENRE_FALLBACK, NO_ORDER)


@lru_cache(maxsize=1 << 12)
def event_group(cat_name: str) -> str:
    """Event-Kategorie als Gruppe: "DE| DAZN PPV SKY GO" und "DE| DAZN PPV" -> "Events: DAZN"."""
    label = category_label(cat_name)
    if not label:
        return EVENTS_GROUP
    if not _EVENT_CAT_RE.search(label.lower()):  # "24/7 Magenta Serie" (bei eingeschalteten 24/7-Kanaelen)
        return label
    rest = " ".join(_EVENT_DROP_RE.sub(" ", label).split()).strip(_EDGE)
    return EVENTS_PREFIX + rest if rest else EVENTS_GROUP


@lru_cache(maxsize=1 << 12)
def category_label(name: str) -> str:
    """Kategorie als Gruppenname: "DE| GERMANY SPORT ᴴᴰ" -> "Sport", "US| ️HULU NETWORK" -> "Hulu Network"."""
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cf", "Mn", "So", "Sk", "Co"))
    text = re.sub(r"^\s*[A-Za-z]{2,3}\s*\|\s*", "", tidy(name))  # "WT| World Cricket" -> "World Cricket"
    toks = [t for t in text.split() if _word(t) not in COUNTRY_WORDS]
    return " ".join(toks).strip(_EDGE)


def cc_label(cc: str) -> str:
    return cc.upper()


def _natural(s: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s.lower()))


def _tier(name: str) -> float:
    c = claimed(name)
    return float(RANK[c]) if c else 1.0  # ohne Angabe: wie HD


def source_order(sources: list[dict[str, Any]], quality: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Beste Quelle zuerst: gemessen und funktionierend > ungeprueft > gemessen mit Fehler; dann hoehere Qualitaet
    (gemessen, sonst laut Name)."""
    def score(item: tuple[int, dict[str, Any]]) -> tuple:
        pos, ch = item
        r = quality.get(str(ch.get("id"))) or {}
        if r.get("q"):
            return (0, -RANK[r["q"]], pos)
        name = ch.get("name") or ""
        # bei gleicher Stufe die Quelle mit Angabe zuerst - ihr Name verraet die Qualitaet
        return (2 if r.get("err") else 1, -_tier(name), claimed(name) is None, pos)
    return [ch for _, ch in sorted(enumerate(sources), key=score)]


def channel_country(ch: dict[str, Any], cat_names: dict[str, str]) -> str | None:
    hint = split_prefix(cat_names.get(str(ch.get("cat") or ""), ""))[0] or ""
    return country_hint(ch.get("name") or "", ch.get("epg") or "", hint) or name_country(ch.get("name") or "") or None


def country_categories(channels: list[dict[str, Any]], categories: list[list[str]], countries: set[str],
                       full: set[str] | None = None, no_loop: bool = False, no_replay: bool = False) -> set[str]:
    """Kategorie-IDs mit mindestens einem Sender, der in die Playlist kommt (nur diese brauchen ein EPG).
    full: komplett uebernommene Laender (None = alle); in den uebrigen zaehlen nur Sport und Top-Sender."""
    cat_names = {str(cid): name for cid, name in categories}
    keep: set[str] = set()
    for ch in channels:
        cat = str(ch.get("cat") or "")
        if cat in keep:
            continue
        cc = channel_country(ch, cat_names)
        if cc not in countries:
            continue
        name, cat_name = ch.get("name") or "", cat_names.get(cat, "")
        if no_loop and is_loop(name, cat_name):
            continue
        if no_replay and is_replay(name, cat_name):
            continue
        if full is not None and cc not in full:
            kind = classify(name, cat_name)
            if kind == "header":
                continue
            text = match_text(event_name(name) if kind == "event" else tidy(name))
            if not keep_limited(cc, kind, text, cat_name):
                continue
        keep.add(cat)
    return keep


def is_sport(text: str) -> bool:
    return bool(_SPORT_RE.search(text))


def top_index(cc: str, text: str) -> int | None:
    """Position in der Liste der wichtigsten Sender ("bbc one" und "bbc 1" -> dieselbe)."""
    combined, pats = _TOP.get(cc, (None, ()))
    if combined is None or not combined.fullmatch(text):
        return None
    return next(i for i, p in enumerate(pats) if p.fullmatch(text))


def is_top(cc: str, text: str) -> bool:
    return top_index(cc, text) is not None


def keep_limited(cc: str, kind: str, text: str, cat_name: str) -> bool:
    """Land ohne Komplett-Uebernahme: nur Sport (Sender, Sport-Kategorien, PPV-Events) und die wichtigsten Sender.
    text: Vergleichsschluessel des Senders, cat_name: Kategoriename des Anbieters."""
    if is_top(cc, text) or is_sport(text):
        return True
    cat = match_text(category_label(cat_name)) if cat_name else ""
    if kind == "event":  # "DAZN PPV", "Live Football": ja - "24/7 Comedy", "24/7 PPV" (Serien in Schleife): nein
        return is_sport(cat) or (bool(_PPV_CAT_RE.search(cat)) and not _247_RE.search(cat_name.lower()))
    if (hit := brand(cc, text)) and hit[0] in SPORT_GROUPS:
        return True
    return is_sport(cat) and not _247_RE.search(cat_name.lower())


def is_loop(name: str, cat_name: str) -> bool:
    """24/7-Kanal (Serie oder Film in Schleife)."""
    return bool(_247_RE.search(name) or _247_RE.search(cat_name))


def with_quality(name: str, q: str | None, measured: bool) -> str:
    """Gemessene Qualitaet ans Ende, damit der Player sie erkennt: "Das Erste" + FHD -> "Das Erste FHD".
    Nur gemessen - die Angabe im Namen des Anbieters stimmt zu oft nicht. Eigene Namen mit Angabe bleiben."""
    if not q or not measured or claimed(name):
        return name
    return f"{name} {q}"


def pick_versions(srcs: list[dict[str, Any]], quality: dict[str, dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Bis zu `limit` Quellen je Bildqualitaet (4K, FHD, HD, SD) als eigene Eintraege: [{"ch", "q", "measured", "slot",
    "src", "main"}], hoechste Qualitaet zuerst. main: die Quelle, die source_order fuer die beste haelt (eine gemessene
    kann vor einer ungemessenen "4K" liegen). srcs: in der Reihenfolge von source_order. Ohne Angabe im Namen zaehlt wie HD (q = None).
    Quellen mit Messfehler bekommen keinen eigenen Eintrag, bleiben aber Ersatzquellen (src: eigene Quelle, dann
    gleiche Qualitaet - nicht gezeigte zuerst -, dann der Rest)."""
    infos, seen = [], set()
    for ch in srcs:
        sid = str(ch.get("id"))
        if sid in seen:
            continue
        seen.add(sid)
        r = quality.get(sid) or {}
        q = r.get("q") or claimed(ch.get("name") or "")
        infos.append({"ch": ch, "q": q, "measured": bool(r.get("q")), "tier": q or "HD", "err": bool(r.get("err"))})
    counts: dict[str, int] = {}
    shown = []
    for n, x in enumerate(infos):
        if n and (x["err"] or infos[0]["err"] or counts.get(x["tier"], 0) >= limit):
            continue
        counts[x["tier"]] = counts.get(x["tier"], 0) + 1
        shown.append({**x, "main": not n, "slot": f"{x['tier']}|{counts[x['tier']]}"})
    shown_ids = {str(x["ch"].get("id")) for x in shown}
    for n, x in enumerate(shown):
        rest = [y for y in infos if y["ch"] is not x["ch"]]
        if n:  # der erste Eintrag behaelt die Reihenfolge von source_order
            rest.sort(key=lambda y: (y["err"], y["tier"] != x["tier"], str(y["ch"].get("id")) in shown_ids))
        x["src"] = [x["ch"].get("id"), *(y["ch"].get("id") for y in rest)]
    return sorted(shown, key=lambda x: -RANK[x["tier"]])


def version_names(name: str, versions: list[dict[str, Any]], tag: bool, renamed: bool) -> list[str]:
    """Unterscheidbare Namen: "DAZN 1 4K", "DAZN 1 4K (2)", "DAZN 1 FHD" ... Bei mehreren Versionen zaehlt auch die
    Angabe des Anbieters - sonst hiessen ungemessene alle gleich. Eine einzelne: nur gemessen (with_quality)."""
    if len(versions) == 1:
        return [with_quality(name, versions[0]["q"], versions[0]["measured"]) if tag else name]
    own = claimed(name)
    base = name
    if own and renamed and tag:  # eigener Name "DAZN 1 FHD": die Angabe passt nicht zu jeder Version
        base, own = tidy(name) or name, None
    out: list[str] = []
    counts: dict[str, int] = {}
    for x in versions:
        # "UHD 1", "SPORT1 HD" (eigenes Programm): die Angabe gehoert zum Sendernamen, nur durchzaehlen
        label = f"{base} {x['q']}" if tag and x["q"] and not own else base
        counts[label] = counts.get(label, 0) + 1
        out.append(label if counts[label] == 1 else f"{label} ({counts[label]})")
    return out


class _Ids:
    """Stabile Nummern: bekannte Schluessel behalten ihre ID, neue bekommen die naechste freie."""

    def __init__(self, ids: dict[str, int]) -> None:
        self.ids = ids
        self.next = max(ids.values(), default=0) + 1

    def __call__(self, key: str) -> int:
        if key not in self.ids:
            self.ids[key] = self.next
            self.next += 1
        return self.ids[key]


def merge_old_genres(cfg: dict[str, Any]) -> None:
    """Regeln v9: "Filme" und "Serien" gehoeren zu "Unterhaltung" - gespeicherte Gruppennamen mitnehmen."""
    def fix(label: str) -> str:
        head, _, tail = label.rpartition(" | ")
        return f"{head} | {GENRE_FALLBACK}" if head and tail in OLD_GENRES else label
    cfg["moves"] = {k: fix(v) for k, v in (cfg.get("moves") or {}).items()}
    cfg["group_names"] = {fix(k): v for k, v in (cfg.get("group_names") or {}).items()}
    cfg["group_order"] = list(dict.fromkeys(fix(x) for x in cfg.get("group_order") or []))
    # eine ausgeblendete "DE | Filme" blendet nicht gleich die ganze Unterhaltung aus
    cfg["hidden_groups"] = [x for x in cfg.get("hidden_groups") or [] if fix(x) == x]
    cfg["drop_genres"] = [g for g in cfg.get("drop_genres") or [] if g not in OLD_GENRES]

def _out_finder(rows: dict[str, str], run_names: dict[str, str] | None):
    """-> Funktion Kanal -> EPG-Kanal-ID aus dem letzten Lauf. Die Senderliste kommt stuendlich, das EPG nur alle paar
    Stunden: Hat der Anbieter eine Stream-ID inzwischen an einen anderen Sender vergeben, gehoert deren EPG nicht mehr
    dazu (lieber keins als das falsche). Nennt der Name sein Land selbst und kannte der letzte Lauf genau diesen Namen
    unter einer anderen Stream-ID, gilt dessen EPG - so verliert ein umgezogener Sender es nicht bis zum naechsten Lauf."""
    if not run_names:
        return lambda ch: rows.get(str(ch.get("id")), "")
    by_name: dict[str, set[str]] = {}

    def find(ch: dict[str, Any]) -> str:
        sid, name = str(ch.get("id")), ch.get("name") or ""
        was = run_names.get(sid)
        if was == name or (was is None and sid in rows) or (was is not None and (normalize(was), split_prefix(was)[0]) ==
                           (normalize(name), split_prefix(name)[0])):
            return rows.get(sid, "")
        if not split_prefix(name)[0]:
            return ""
        if not by_name:
            for other, n in run_names.items():
                by_name.setdefault(n, set()).add(rows.get(other, ""))
        outs = by_name.get(name, set())
        return next(iter(outs)) if len(outs) == 1 else ""
    return find


def build_live(channels: list[dict[str, Any]], categories: list[list[str]], *, rows: dict[str, str],
               epg_has: set[str], quality: dict[str, dict[str, Any]], cfg: dict[str, Any], ids: dict[str, int],
               cat_ids: dict[str, int], counts: dict[str, dict[str, int]] | None = None,
               now: datetime | None = None, tz: str = "Europe/Berlin",
               run_names: dict[str, str] | None = None, epg_real: set[str] | None = None,
               separate: dict[str, str] | None = None) -> dict[str, Any]:
    """rows: Stream-ID -> EPG-Kanal-ID aus dem letzten Lauf; epg_has: EPG-Kanal-IDs mit Sendungen;
    epg_real: davon die mit Sendungen aus einer Quelle (nicht nur aus dem Event-Namen erzeugt).
    now/tz: Event-Filter (beendet, leere Slots, Platzhalter, > 7 Tage voraus) und EPG aus dem Event-Namen;
    run_names: Stream-ID -> Name beim letzten Lauf (Event umbenannt -> dessen EPG ist veraltet).
    separate: Stream-ID -> "hd": eigener Sender trotz gleichem Namen (engine.split_quality);
    counts: EPG-Kanal-ID -> {Wettbewerb: Uebertragungen} (rights.scan_epg) fuer die Sortierung nach Favoriten."""
    countries = [str(c) for c in cfg.get("countries") or []]
    wanted = set(countries)
    full = set(cfg["full"]) if cfg.get("full") is not None else wanted  # ohne Angabe: alles
    tag = cfg.get("quality_tag", False)
    per_q = int(cfg.get("versions") or 0)  # so viele Versionen je Bildqualitaet; 0 = ein Eintrag je Sender
    no_loop = cfg.get("no_247", False)
    cat_names = {str(cid): name for cid, name in categories}
    renames: dict[str, str] = cfg.get("renames") or {}
    moves: dict[str, str] = cfg.get("moves") or {}
    hidden = set(cfg.get("hidden") or [])
    group_names: dict[str, str] = cfg.get("group_names") or {}
    hidden_groups = set(cfg.get("hidden_groups") or [])
    excluded = set(cfg.get("excluded_categories") or [])
    dropped = set(cfg.get("drop_genres") or [])  # ganze Inhalts-Gruppen weglassen ("Musik", "Shopping" ...)
    favorites = [str(f) for f in cfg.get("favorites") or []]
    no_replay = cfg.get("no_replay", False)
    top_n = int(cfg.get("top_count") or TOP_COUNT)  # so viele aus der Rangliste kommen in "Top-Sender"
    top_add, top_del = set(cfg.get("top_add") or []), set(cfg.get("top_del") or [])
    regions = set(cfg.get("regions") or [])  # leer = alle
    sport_only = set(cfg.get("sport_only") or [])  # Laender ohne Top-Sender-Gruppe: nur Sport und Sport-Events
    region_counts: dict[str, int] = {}
    event_drops: dict[str, int] = {}
    ev_filter = now is not None and cfg.get("event_filter", True)
    stable_id, stable_cat = _Ids(ids), _Ids(cat_ids)
    real = epg_has if epg_real is None else epg_real
    # Event-Kategorie ohne aktuelles Event ("SPORT EUROPE PPV", alle Slots leer): der erste Slot bleibt mit
    # "Derzeit kein Event" stehen - die Kategorie verschwindet nicht und taucht beim naechsten Event wieder auf.
    spare: dict[str, list[dict[str, Any]]] = {}
    with_event: set[str] = set()
    idle_ids: set[int] = set()

    out_of = _out_finder(rows, run_names)

    def _all_channels():
        yield from channels
        for slot_group, chs in spare.items():
            if slot_group not in with_event:
                pick = min(chs, key=lambda c: _natural(event_name(c.get("name") or "")))
                idle_ids.add(id(pick))
                yield pick

    found: dict[str, int] = {}
    merged: dict[str, dict[str, Any]] = {}
    for ch in _all_channels():
        name = ch.get("name") or ""
        idle = id(ch) in idle_ids
        cat = str(ch.get("cat") or "")
        kind = classify(name, cat_names.get(cat, ""))
        if kind == "header":
            continue
        cc = channel_country(ch, cat_names)
        if not cc:
            continue
        if not idle:
            found[cc] = found.get(cc, 0) + 1
        if cc not in wanted or cat in excluded:
            continue
        if no_loop and is_loop(name, cat_names.get(cat, "")):
            continue
        if no_replay and is_replay(name, cat_names.get(cat, "")):
            continue
        clean = event_name(name) if kind == "event" else tidy(name)
        text = match_text(clean)
        if not text:
            continue
        if cc not in full and not keep_limited(cc, kind, text, cat_names.get(cat, "")):
            continue
        # "Sky Sport Top Event", "Sky Replay": fester Sender eines bekannten Anbieters, kein wechselndes Event
        if kind == "event" and "|" not in name and "ppv" not in text.split() and brand(cc, text) \
                and not _EVENT_CAT_RE.search(cat_names.get(cat, "").lower()):
            kind = "channel"
        fixed = False
        if kind == "event" and ev_filter:
            why = drop_reason(name, now, tz)
            if why == "leerer Slot" and rows.get(str(ch.get("id")), "") in real:
                # fester PPV-Kanal mit echtem EPG ("DE: MAGENTA SPORT PPV 3" = Sport 3 - myTeamTV): behalten.
                # Ein Programm, das der letzte Lauf nur aus dem damaligen Event-Namen erzeugt hat, zaehlt nicht.
                why, fixed = "", True
            # je Playlist-Gruppe: "DYN PPV" und "DYN PPV EXCLUSIVE" landen beide in "DE | Events: DYN"
            slot_group = f"{cc}|{event_group(cat_names.get(cat, ''))}"
            if why and idle:
                why = ""
            elif why in ("leerer Slot", "beendet"):
                spare.setdefault(slot_group, []).append(ch)
            elif not why:
                with_event.add(slot_group)
            if why:
                event_drops[why] = event_drops.get(why, 0) + 1
                continue
        # Der Name nennt selbst ein anderes Land als die Kategorie ("SPORT1 (AT)" in "DE| SPORT"): eigener Sender,
        # das Land bleibt sichtbar ("RTL AUSTRIA" traegt es ohnehin im Namen)
        land = name_country(name) if kind != "event" else ""
        if land and land != cc and not re.search(_COUNTRY_IN_TEXT, text):
            clean = f"{clean} ({land.upper()})"
            text = match_text(clean)
        else:
            land = ""
        # Events/PPV wechseln taeglich den Namen - nicht zusammenfassen
        top = None if kind == "event" else top_index(cc, text)
        alias = None if kind == "event" or top is not None else alias_name(cc, text)
        if alias:  # "Nitro" und "RTL Nitro": ein Eintrag, Schluessel aus dem einheitlichen Namen
            text = match_text(alias)
            top = top_index(cc, text)  # "Sky Cinema Premiere" -> "Sky Cinema Premieren" steht in der Rangliste
        if kind == "event":
            key = f"{cc}|ev|{ch.get('id')}"
        elif top is not None:  # Schluessel aus dem offiziellen Namen: "BBC 1" = "BBC One", IDs bleiben wie bisher
            key = f"{cc}|{dedupe_key(match_text(TOP_ALL[cc][top][1]))}"
        else:
            key = f"{cc}|{dedupe_key(text)}"
        sep = separate.get(str(ch.get("id"))) if separate and kind != "event" else None
        if sep:  # HD-Fassung mit eigenem Programm (engine.split_quality): eigener Eintrag
            key = f"{key}|{sep}"
        entry = merged.setdefault(key, {"key": key, "cc": cc, "kind": kind, "text": text, "top": top,
                                        "alias": alias, "suffix": sep.upper() if sep else "",
                                        "clean": clean if land else "", "sources": [], "fixed": fixed, "idle": idle})
        if entry["top"] is None and top is not None:  # "LA1" kam zuerst, "La 1" ist der Top-Sender
            entry["top"], entry["text"] = top, text
        entry["sources"].append(ch)

    groups: dict[str, dict[str, Any]] = {}
    for key, entry in merged.items():
        cc = entry["cc"]
        srcs = source_order(entry["sources"], quality)
        best = srcs[0]
        raw_name = best.get("name") or ""
        auto_name = TOP_ALL[cc][entry["top"]][1] if entry["top"] is not None else entry["alias"] or \
            (event_name(raw_name) if entry["kind"] == "event" else entry["clean"] or tidy(raw_name)) or raw_name
        if entry["suffix"]:
            auto_name = f"{auto_name} {entry['suffix']}"
        name = renames.get(key) or auto_name
        hit = None if entry["kind"] == "event" else \
            brand(cc, match_text(auto_name) if entry["top"] is not None else entry["text"])
        # Top-Sender: die ersten top_n der Rangliste, dazu eigene, ohne abgewaehlte
        in_top = entry["kind"] != "event" and (key in top_add or (
            entry["top"] is not None and entry["top"] < top_n and key not in top_del))
        top_rank = entry["top"] if entry["top"] is not None else NO_ORDER
        if entry["kind"] == "event":  # nach Anbieter-Paket: "DE | Events: DAZN"
            group, rank = event_group(cat_names.get(str(best.get("cat") or ""), "")), NO_ORDER
        elif cc not in full:  # "Sport + Top": eine Gruppe wichtigste Sender, eine Gruppe Sport ("Nur Sport": ohne Top)
            if in_top and cc not in sport_only:
                group, rank = TOP_GROUP, top_rank
            elif entry["top"] is not None and not is_sport(entry["text"]):
                continue  # aus den Top-Sendern genommen: in diesem Land gibt es sonst keine Gruppe dafuer
            else:  # Reihenfolge wie bei den Anbieter-Gruppen: Sky Sports, TNT Sports, ESPN ... dann alphabetisch
                b_names = [b for b, _ in BRANDS.get(cc, ())]
                group, rank = SPORT_GROUP, (b_names.index(hit[0]) * 1000 + hit[1]) if hit else NO_ORDER * 1000
        elif in_top:
            group, rank = TOP_GROUP, top_rank
        else:  # nach Inhalt: Sport, Unterhaltung, Dokus ...
            group, rank = genre(cc, entry["text"], [cat_names.get(str(s.get("cat") or ""), "") for s in srcs])
            if group in dropped and key not in moves:
                continue
            if group == "Regional" and cc in _REGIONS:  # nur gewaehlte Bundeslaender
                reg = region(cc, entry["text"]) or ""
                region_counts[reg] = region_counts.get(reg, 0) + 1
                if regions and reg not in regions and key not in moves:
                    continue
        auto_label = f"{cc_label(cc)} | {group}"
        label = moves.get(key) or auto_label
        label = group_names.get(label, label)
        # Event-Slots behalten ihre Stream-ID und wechseln nur den Namen (wird unten geprueft)
        outs = [rows.get(str(s.get("id")), "") if entry["kind"] == "event" else out_of(s) for s in srcs]
        epg = next((o for o in outs if o and o in epg_has), next((o for o in outs if o), ""))
        has_epg = epg in epg_has
        if entry["kind"] == "event" and now is not None and not entry["fixed"] and not (
                epg in real and (run_names or {}).get(str(best.get("id"))) == raw_name):
            # Event ohne Quellen-EPG: Sendungen stuendlich aus dem aktuellen Namen (Playlist-EPG) - nicht das, was der
            # letzte Lauf (bis zu 12 h alt) aus dem damaligen Namen erzeugt hat; dessen Bloecke laufen ab.
            epg, has_epg = f"ev.{best.get('id')}", True
        q = quality.get(str(best.get("id"))) or {}
        versions = []
        if per_q and entry["kind"] != "event":
            versions = pick_versions(srcs, quality, per_q)
            for v, v_name in zip(versions, version_names(name, versions, tag, key in renames)):
                v["name"] = v_name
        g = groups.setdefault(label, {"label": label, "cc": cc, "channels": [], "auto": auto_label == label,
                                      "events": 0, "limited": cc not in full})
        g["events"] += entry["kind"] == "event"
        g["channels"].append({
            "key": key, "id": stable_id(key), "name": name, "auto_name": auto_name, "rank": rank, "text": entry["text"],
            "src": [s.get("id") for s in srcs], "src_names": [s.get("name") or "" for s in srcs[:5]],
            "icon": next((s.get("icon") for s in srcs if s.get("icon")), ""), "epg": epg, "has_epg": has_epg,
            "q": q.get("q") or claimed(raw_name) or (claimed(name) if key in renames else None),
            "measured": bool(q.get("q")),
            "arch": int(best.get("arch") or 0), "archd": int(best.get("archd") or 0),
            "hidden": key in hidden, "moved": key in moves, "ev": entry["kind"] == "event", "top": in_top,
            "versions": versions,
            **({"raw": raw_name} if entry["kind"] == "event" else {}),
        })

    # Favoriten: Sportsender nach dem Anbieter sortieren, der die liebsten Wettbewerbe zeigt
    rights: dict[str, dict[str, Any]] = {}
    fam_order: dict[str, list[str]] = {}
    if favorites:
        by_cc: dict[str, list[dict[str, Any]]] = {}
        for g in groups.values():
            if g["label"].split(" | ", 1)[-1] == SPORT_GROUP or g["events"]:
                by_cc.setdefault(g["cc"], []).extend(c for c in g["channels"] if not c["ev"])
        for cc, chans in by_cc.items():
            keys, report, order = rights_rank(favorites, chans, counts or {}, cc)
            rights[cc], fam_order[cc] = report, order
            for c in chans:
                c["fav"] = keys.get(c["key"], (1,))

    def default_pos(g: dict[str, Any]) -> tuple:
        cc = g["cc"]
        c_pos = countries.index(cc) if cc in countries else len(countries)
        name = g["label"].split(" | ", 1)[-1]
        b_names = [TOP_GROUP, SPORT_GROUP] if g["limited"] else [TOP_GROUP, *GENRES]
        events = g["events"] * 2 > len(g["channels"])  # Event-/24-7-Gruppen nach den Sendern
        b_pos = b_names.index(name) if name in b_names else NO_ORDER
        order = fam_order.get(cc) or []  # Event-Pakete der Lieblings-Anbieter zuerst ("Events: DAZN")
        fam = family(match_text(name.removeprefix(EVENTS_PREFIX))) if events and order else ""
        return (c_pos, events, b_pos, order.index(fam) if fam in order else len(order), _natural(name))

    order = {label: i for i, label in enumerate(cfg.get("group_order") or [])}
    ordered = sorted(groups.values(), key=lambda g: (order.get(g["label"], NO_ORDER), default_pos(g)))
    live_cats, live, num = [], [], 0
    cat_cc: dict[str, str] = {}  # Kategorie -> Land (eigener Player-Zugang je Land)
    for g in ordered:
        # Sender ohne EPG ans Ende ihrer Gruppe (nicht bei den Top-Sendern: deren Reihenfolge ist fest)
        top = g["label"].split(" | ", 1)[-1] == TOP_GROUP
        g["channels"].sort(key=lambda c: (c.get("fav", (1,)), not (top or c["ev"] or c["has_epg"]), c["rank"],
                                          _natural(c["name"])))
        g["hidden"] = g["label"] in hidden_groups
        visible = [c for c in g["channels"] if not c["hidden"]]
        if g["hidden"] or not visible:
            continue
        cid = stable_cat(g["label"])
        live_cats.append({"category_id": str(cid), "category_name": g["label"], "parent_id": 0})
        cat_cc[str(cid)] = g["cc"]
        for c in visible:
            # alle Versionen direkt untereinander; die beste behaelt die ID des Senders (Favoriten im Player bleiben)
            for v in c["versions"]:
                num += 1
                live.append({"num": num, "id": stable_id(f"{c['key']}|v|{v['slot']}") if not v["main"] else c["id"],
                             "key": c["key"], "name": v["name"], "cat": cid, "icon": c["icon"], "ev": False,
                             "epg": c["epg"], "src": v["src"], "arch": int(v["ch"].get("arch") or 0),
                             "archd": int(v["ch"].get("archd") or 0), **({} if v["main"] else {"ver": v["slot"]})})
            if c["versions"]:
                continue
            num += 1
            name = with_quality(c["name"], c["q"], c["measured"]) if tag else c["name"]
            live.append({"num": num, "id": c["id"], "key": c["key"], "name": name, "cat": cid, "icon": c["icon"],
                         "ev": c["ev"], **({"raw": c["raw"]} if "raw" in c else {}),
                         "epg": c["epg"], "src": c["src"], "arch": c["arch"], "archd": c["archd"]})
    return {"categories": live_cats, "cat_cc": cat_cc, "streams": live, "groups": ordered, "countries": found, "rights": rights,
            "regions": region_counts, "event_drops": event_drops}


def _vod_brand(name: str) -> tuple[str, int] | None:
    low = unicodedata.normalize("NFKC", name).lower()
    for i, (group, pat) in enumerate(_VOD_BRANDS):
        if pat.search(low):
            return group, i
    return None


def _vod_genre(name: str) -> tuple[str, int] | None:
    low = unicodedata.normalize("NFKC", name).lower()
    for i, (group, pat) in enumerate(_VOD_GENRES):
        if pat.search(low):
            return group, i
    return None


def vod_language(name: str) -> str:
    """Sprache einer Film-/Serienkategorie: "DE| NETFLIX" -> DE, "GERMANY SERIE" -> DE, "NETFLIX SERIES" -> EN."""
    code = split_prefix(name)[0]
    if code:
        return VOD_LANG.get(code, code.upper())
    letters = [c for c in name if c.isalpha()]
    if letters and sum(not ("LATIN" in unicodedata.name(c, "")) for c in letters) * 2 > len(letters):
        return "XX"  # arabische, kyrillische ... Schrift
    if m := re.match(r"\s*([A-Za-z]{2})\s+-\s", name):  # "BN - Bengali", "QC - Films"
        return VOD_LANG.get(m.group(1).lower(), m.group(1).upper())
    words = match_text(name).split()
    first = words[0] if words else ""
    if first in ("pt", "br") or name.strip().lower().startswith("pt/br"):
        return "PT"
    return VOD_LANG_WORDS.get(first, "EN")


GENERIC_RANK = NO_ORDER + 2  # "Filme"/"Serien": am Ende, jede andere Kategorie ist aussagekraeftiger
COLLECTION = "Sammlung"  # 4K/UHD/Bluray/3D: wird aufgeloest (Dienst per TMDB, sonst "Filme"/"Serien")
_YEAR_TAIL = re.compile(r"\s*\((\d{4})\)\s*$")
# Kategorien ohne eigenen Inhalt: allgemein, nur Jahrgang/Neuerscheinung, Untertitel, Studio. Ihre Titel kommen zum
# Dienst (TMDB) oder nach "Filme"/"Serien".
_GENERIC_WORDS = {"serie", "serien", "series", "filme", "film", "movies", "movie", "peliculas", "películas", "pelis",
                  "new", "neu", "neue", "neuheiten", "release", "releases", "novedades", "latest", "recent", "recently",
                  "added", "subtitles", "subtitulos", "subtitulado", "subtitled", "sub", "subs", "eng", "vose", "omu",
                  "italian", "universal", "warner", "bros", "sony", "mgm", "lionsgate", "a24", "studio", "studios",
                  "hd", "fhd", "vip", "premium", "multi", "audio", "dual", "mix", "plus", "all", "alle", "todas"}
_CAT_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def generic_group(label: str, year: int | None = None) -> bool:
    """Allgemeine Film-/Serienkategorie ohne Dienst/Genre: "Serie", "Series", "Filme 1940/2024", "2020 & Old",
    "Filme 2025/2026", "New Release", "Italian Sub Eng". Jahrgaenge sind keine Gruppe - die Titel kommen zum Dienst."""
    low = label.lower()
    years = _CAT_YEAR_RE.findall(low)
    words = re.sub(r"\b(?:19|20)\d{2}\b|\b\d{2}\b|[/&,+–()\[\]-]|\b(?:old|and|und|y)\b", " ", low).split()
    return bool(words or years) and all(w in _GENERIC_WORDS for w in words)  # nur Jahre ("2020 & Old") zaehlt auch


PLOT_MAX = 200  # Zeichen der Beschreibung in der Gesamtliste


def slim_item(item: dict[str, Any]) -> dict[str, Any]:
    """Titel fuer die Gesamtliste des Players: lange Texte und Bilderlisten machen sie bei tausenden Serien so gross,
    dass Geraete mit wenig Speicher (Fire TV) ins Stocken kommen. Vollstaendig stehen sie in den Infos zum Titel, die
    der Player beim Oeffnen abruft. Die Felder selbst bleiben - manche Player erwarten sie."""
    out = dict(item)
    for key in ("cast", "director", "youtube_trailer", "trailer"):
        if isinstance(out.get(key), str):
            out[key] = ""
    if isinstance(out.get("backdrop_path"), list):
        out["backdrop_path"] = []
    plot = out.get("plot")
    if isinstance(plot, str) and len(plot) > PLOT_MAX:
        out["plot"] = plot[:PLOT_MAX - 1].rstrip() + "…"
    return out


def build_vod(items: list[dict[str, Any]], categories: list[dict[str, Any]], *, id_field: str,
              langs: list[str], hidden_groups: set[str], cat_ids: dict[str, int], prefix: str,
              services: dict[str, str] | None = None, year: int | None = None,
              min_group: int = MIN_VOD_GROUP) -> dict[str, Any]:
    """Filme (id_field="stream_id") oder Serien ("series_id"): nur Kategorien der gewaehlten Sprachen (eigene Auswahl,
    unabhaengig von den Live-Laendern), nach Dienst gebuendelt, Titel bereinigt, Doppelte (gleicher Titel und Jahr)
    nur einmal - in bester Qualitaet. "available": Titel je Sprache beim Anbieter (fuer die Auswahl im Panel).
    services: "Sprache|Titel" -> Dienst-Gruppe (TMDB) fuer Titel aus Sammelgruppen ("DE 4K", Kategorien ohne Dienst);
    "unresolved": solche Titel ohne Eintrag [(Schluessel, Titel ohne Jahr, Jahr, Sprache, Art)] fuer die naechste
    Abfrage. Sammelgruppen (4K, Bluray ...) verschwinden: Dienst laut TMDB, sonst "Filme"/"Serien".
    Gruppen je Sprache: Dienste, dann einheitliche Genres (VOD_GENRES), dann uebrige Anbieter-Kategorien, zuletzt
    "Filme"/"Serien"; Gruppen unter `min_group` Titeln gehen in "Filme"/"Serien" auf."""
    langs = [str(x).upper() for x in dict.fromkeys(langs)]
    is_series = id_field == "series_id"
    generic, kind, svc_prefix = ("Serien", "tv", "") if is_series else ("Filme", "movie", "m|")
    year = year or datetime.now().year
    info: dict[str, tuple[str, str, int]] = {}  # Kategorie-ID -> (Sprache, Gruppe, Rang)
    cat_lang: dict[str, str] = {}
    samples: dict[str, list[str]] = {}  # Sprache -> Beispiel-Kategorien (Panel: was steckt hinter "JP", "LA" ...)
    for c in categories:
        if not isinstance(c, dict):
            continue
        name = str(c.get("category_name") or "")
        lang = vod_language(name)
        if lang == "XX" or _ADULT_RE.search(name):
            continue
        cat_lang[str(c.get("category_id"))] = lang
        if len(samples.setdefault(lang, [])) < 3:
            samples[lang].append(name.strip()[:40])
        if lang not in langs:
            continue
        hit = _vod_brand(name)
        if hit and hit[0] == COLLECTION:  # jede andere Kategorie mit demselben Titel ist aussagekraeftiger
            group, rank = COLLECTION, NO_ORDER + 1
        elif hit:
            group, rank = hit
        else:
            label = category_label(name) or FALLBACK_GROUP
            g_hit = None if generic_group(label, year) else _vod_genre(name)
            if g_hit:
                group, rank = g_hit[0], len(_VOD_BRANDS) + g_hit[1]
            elif generic_group(label, year):
                group, rank = generic, GENERIC_RANK
            else:
                group, rank = label, NO_ORDER
        info[str(c.get("category_id"))] = (lang, group, rank)
    available: dict[str, int] = {}
    for item in items:
        if isinstance(item, dict) and (lang := cat_lang.get(str(item.get("category_id")))):
            available[lang] = available.get(lang, 0) + 1

    stable_cat = _Ids(cat_ids)
    best: dict[str, tuple[tuple, dict[str, Any], str, int]] = {}
    for pos, item in enumerate(items):
        if not isinstance(item, dict) or str(item.get("category_id")) not in info:
            continue
        lang, group, rank = info[str(item.get("category_id"))]
        raw = str(item.get("name") or item.get("title") or "")
        title = tidy_title(raw, item.get("year") or item.get("releaseDate") or item.get("releasedate"))
        if not title:
            continue
        key = f"{lang}|{match_text(title)}"
        score = (-_tier(raw), pos)
        old = best.get(key)
        if old is None:
            best[key] = (score, {**item, "name": title}, f"{lang} | {group}", rank)
        else:
            # beste Qualitaet liefert den Stream, die "markanteste" Kategorie (Streaming-Dienst) den Platz
            s, it, label, r = old
            if score < s:
                s, it = score, {**item, "name": title}
            if rank < r:
                label, r = f"{lang} | {group}", rank
            best[key] = (s, it, label, r)

    def merge_small() -> None:
        sizes: dict[str, int] = {}
        for _, _, label, _ in best.values():
            sizes[label] = sizes.get(label, 0) + 1
        for key, (s, item, label, rank) in list(best.items()):
            lang, group = label.split(" | ", 1)
            if group not in (generic, COLLECTION) and sizes[label] < min_group:
                best[key] = (s, item, f"{lang} | {generic}", GENERIC_RANK)

    merge_small()  # vor TMDB: deren Titel bekommen so auch einen Dienst
    brand_rank = {g: i for i, (g, _) in enumerate(_VOD_BRANDS)}
    unresolved: list[tuple[str, str, str, str, str]] = []
    for key, (s, item, label, rank) in list(best.items()):
        lang, group = label.split(" | ", 1)
        if group not in (COLLECTION, generic):  # Dienste und Genres ("Western", "Anime") bleiben, wie sie sind
            continue
        svc = (services or {}).get(svc_prefix + key)
        if svc and svc in brand_rank:
            best[key] = (s, item, f"{lang} | {svc}", brand_rank[svc])
        elif group == COLLECTION:
            best[key] = (s, item, f"{lang} | {generic}", GENERIC_RANK)
        if svc is None:
            m = _YEAR_TAIL.search(item["name"])
            unresolved.append((svc_prefix + key, _YEAR_TAIL.sub("", item["name"]), m.group(1) if m else "", lang, kind))

    merge_small()  # TMDB hat einzelne Titel einem sonst kleinen Dienst zugeordnet
    by_label: dict[str, list[dict[str, Any]]] = {}
    ranks: dict[str, tuple] = {}
    for _, item, label, rank in best.values():
        by_label.setdefault(label, []).append(item)
        lang, group = label.split(" | ", 1)
        ranks[label] = (langs.index(lang), rank, _natural(group))
    cats, out, preview = [], [], []
    for label in sorted(by_label, key=ranks.__getitem__):
        entries = sorted(by_label[label], key=lambda x: _natural(x["name"]))
        hidden = label in hidden_groups
        preview.append({"label": label, "count": len(entries), "hidden": hidden})
        if hidden:
            continue
        cid = stable_cat(f"{prefix}{label}")
        cats.append({"category_id": str(cid), "category_name": label, "parent_id": 0})
        for n, item in enumerate(entries, 1):
            item = {k: v for k, v in item.items() if k not in ("num", "category_ids")}
            out.append({**item, "num": n, "category_id": str(cid), "category_ids": [cid]})
    return {"categories": cats, "items": out, "preview": preview, "ids": {str(i.get(id_field)) for i in out},
            "available": available, "samples": samples, "unresolved": unresolved}
