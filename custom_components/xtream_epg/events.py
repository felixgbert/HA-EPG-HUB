"""EPG fuer Event-/PPV-Kanaele aus dem Kanalnamen bauen.

Anbieter schreiben das Event direkt in den Namen, z. B.
  "LIVE | DÄNEMARK - NIEDERLANDE | SPIEL UM PLATZ 5 | Fri 18 Dec 14:50 CET (DE) | 8K EXCLUSIVE | DE: DYN PPV 1"
Daraus wird eine Sendung "Dänemark - Niederlande" (Untertitel "Spiel um Platz 5") ab 14:50 und davor
ein Block "Demnächst: …". Ohne erkennbaren Termin wird nichts erfunden.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

EVENT_LENGTH = timedelta(hours=3)  # Sport inkl. Verlaengerung/Vor- und Nachbericht
PRE_LENGTH = timedelta(hours=48)  # so lange vorher steht "Demnächst: …" im EPG

_SEP = re.compile(r"\s*[|│┃]\s*")
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "mär": 3, "mae": 3, "apr": 4, "may": 5, "mai": 5, "jun": 6, "jul": 7,
           "aug": 8, "sep": 9, "oct": 10, "okt": 10, "nov": 11, "dec": 12, "dez": 12}
_WDAYS = {"mon": 0, "mo": 0, "tue": 1, "di": 1, "wed": 2, "mi": 2, "thu": 3, "do": 3, "fri": 4, "fr": 4,
          "sat": 5, "sa": 5, "sun": 6, "so": 6}
# Kuerzel -> Zeitzone (Sommer-/Winterzeit ergibt sich aus der Zone; Anbieter schreiben oft "CET" auch im Sommer)
_TZ = {**dict.fromkeys(("cet", "cest", "mez", "mesz"), "Europe/Berlin"),
       **dict.fromkeys(("gmt", "bst", "uk"), "Europe/London"),
       **dict.fromkeys(("wet", "west"), "Europe/Lisbon"), **dict.fromkeys(("eet", "eest"), "Europe/Athens"),
       **dict.fromkeys(("et", "est", "edt"), "America/New_York"), **dict.fromkeys(("ct", "cst", "cdt"), "America/Chicago"),
       **dict.fromkeys(("mt", "mst", "mdt"), "America/Denver"), **dict.fromkeys(("pt", "pst", "pdt"), "America/Los_Angeles"),
       **dict.fromkeys(("aest", "aedt"), "Australia/Sydney"), "utc": "UTC"}

_WD = (r"(?:\b(?P<wd>mon|tue|wed|thu|fri|sat|sun|mo|di|mi|do|fr|sa|so)"
       r"(?:day|sday|nesday|rsday|urday|ntag|nstag|ttwoch|nnerstag|eitag|mstag|nnabend|s|r|rs|urs)?\.?,?\s+)?")
_TIME = r"(?:um\s+|@\s*|at\s+)?(?P<h>\d{1,2})[:.h](?P<mi>\d{2})\s*(?P<ap>[ap]\.?m\.?)?\s*(?:uhr\s*)?(?P<tz>[a-z]{2,4}\b)?"
_DATE_PATTERNS = [
    # "Fri 18 Dec 14:50 CET", "18. Dez 2026 20:15"
    re.compile(_WD + r"(?P<d>\d{1,2})\.?\s+(?P<mon>[a-zä]{3})[a-zä]*\.?\s+(?:(?P<y>\d{4})\s+)?" + _TIME, re.I),
    # "Sat Dec 19 7:30PM ET", "Dec 19th, 2026 @ 7:30 PM EST"
    re.compile(_WD + r"(?P<mon>[a-zä]{3})[a-zä]*\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?:(?P<y>\d{4})\s+)?" + _TIME, re.I),
    # "Sa 19.12. 20:30", "19.12.2026 um 20:30 Uhr"
    re.compile(_WD + r"(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{2,4})?,?\s+" + _TIME, re.I),
    # "2026-12-19 20:30"
    re.compile(r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})[ T]" + _TIME, re.I),
]
_STATUS = re.compile(r"^(?P<s>live|next|upcoming|now|soon|coming up|replay|ended|finished|jetzt|gleich|demnächst)"
                     r"(?:\s*[:\-–]\s*|$)", re.I)
_CHANNEL = re.compile(r"^[A-Z]{2,4}\s*[:|]\s*\S")  # "DE: DYN PPV 1"
_CHANNEL_THEN_TITLE = re.compile(r"^([A-Z]{2,4}\s*:\s*[^:]*?\b(?:PPV|EVENTS?)\b\s*\d*)\s*[:\-–]\s*(\S.*)$", re.I)
_TAIL_CHANNEL = re.compile(r"\s:(?=\S)([^:|@]{1,30})$")  # Sender am Ende nach " :"
_AT_SEP = re.compile(r"\s+@\s+(?=[A-Za-z]{3}\b|\d)")  # "Titel @ Dec 18 07:30" -> eigenes Segment
_LEAD_TAG = re.compile(r"^[A-Z]{2}\s*:\s+(?=\S)")
PLACEHOLDER_AFTER = timedelta(days=366)  # "(2098-12-31 08:00:01)" = Platzhalter des Anbieters
_JUNK_WORDS = {"8k", "4k", "uhd", "fhd", "hd", "sd", "exclusive", "raw", "hevc", "multi", "audio", "de", "en",
               "ger", "eng", "ᴴᴰ", "ᵁᴴᴰ", "ᴿᴬᵂ", "only", "backup"}
_JUNK_RE = re.compile(r"^\d+(?:fps|p|k)$", re.I)
# bleiben in Grossbuchstaben ("UFC", "FC Bayern", "NBA")
_ABBR = {"ufc", "nba", "nfl", "nhl", "mlb", "wwe", "aew", "pfl", "fc", "sc", "sv", "vfb", "vfl", "bvb", "psg", "usa",
         "uk", "wm", "em", "dfb", "uefa", "fifa", "ehf", "ihf", "f1", "f2", "gp", "tsg", "rb", "ac", "ssc", "afc",
         "ii", "iii", "iv", "ncaa", "pdc", "ny", "tv", "ppv", "dfl", "atp", "wta", "mma", "ko", "cf", "cd",
         "ud", "sd", "us", "dyn", "bkfc", "ksw", "ibf", "wbc", "wba", "wbo", "ufc", "nrl", "afl", "ipl"}
_SMALL = {"vs", "vs.", "v", "v.", "und", "and", "de", "del", "der", "die", "das", "of", "the", "um", "im", "in", "at",
          "von", "zu", "gegen", "en", "et"}


@dataclass
class Event:
    start: datetime  # UTC
    title: str
    sub: str
    status: str
    channel: str
    zone: str  # fuer die Anzeige ("Fr. 18.12. 14:50")


def _zone(name: str | None, fallback: str) -> tzinfo:
    for z in (name, fallback):
        if z:
            try:
                return ZoneInfo(z)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                continue
    return timezone.utc  # ohne Zeitzonen-Datenbank


def _find_date(text: str, now: datetime, local: str):
    """-> (Start in UTC, Zone, Match) oder None."""
    for rx in _DATE_PATTERNS:
        for m in rx.finditer(text):
            gd = m.groupdict()
            if gd.get("mon"):
                month = _MONTHS.get(gd["mon"][:3].lower())
            else:
                month = int(gd["m"])
            day, hour, minute = int(gd["d"]), int(gd["h"]), int(gd["mi"])
            if not month or not 1 <= month <= 12 or not 1 <= day <= 31 or minute > 59:
                continue
            ap = (gd.get("ap") or "").lower().replace(".", "")
            if ap:
                if not 1 <= hour <= 12:
                    continue
                hour = hour % 12 + (12 if ap == "pm" else 0)
            if hour > 23:
                continue
            tz_name = _TZ.get((gd.get("tz") or "").lower())
            zone = _zone(tz_name, local)
            wd = _WDAYS.get((gd.get("wd") or "").lower())
            if gd.get("y"):
                y = int(gd["y"])
                years = [y + 2000 if y < 100 else y]
            else:
                years = [now.year - 1, now.year, now.year + 1]
            best = None
            for check_wd in (True, False):  # Wochentag hilft beim Jahr - passt er nirgends, ignorieren
                for y in years:
                    try:
                        dt = datetime(y, month, day, hour, minute, tzinfo=zone)
                    except ValueError:
                        continue
                    if check_wd and wd is not None and dt.weekday() != wd:
                        continue
                    if best is None or abs(dt - now) < abs(best - now):
                        best = dt
                if best is not None:
                    break
            if best is not None:
                return best.astimezone(timezone.utc), zone, m
    return None


def _recase(text: str) -> str:
    """"DÄNEMARK - NIEDERLANDE" -> "Dänemark - Niederlande"; gemischte Schreibweise bleibt unberuehrt."""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.8:
        return text
    out = []
    for i, word in enumerate(text.split(" ")):
        core = word.strip(".,:;!?()[]\"'").lower()
        if core in _ABBR or any(ch.isdigit() for ch in core) and len(core) <= 4:
            out.append(word.upper())
        elif i and core in _SMALL:
            out.append(word.lower())
        else:
            out.append("-".join(p[:1].upper() + p[1:] for p in word.lower().split("-")))
    return " ".join(out)


def _is_junk(seg: str) -> bool:
    words = re.findall(r"[^\s()\[\]]+", seg.lower())
    return not words or all(w in _JUNK_WORDS or _JUNK_RE.match(w) for w in words)


def parse_event(name: str, now: datetime, local: str = "Europe/Berlin") -> tuple[Event | None, str]:
    """-> (Event, "") oder (None, Grund)."""
    status, channel, parts, maybe_title = "", "", [], ""
    tail = _TAIL_CHANNEL.search(name)  # "SC: Top 50 Saves @ Dec 18 07:30 :TSN+ 03"
    if tail:
        channel, name = tail.group(1).strip(), name[:tail.start()]
    name = _AT_SEP.sub(" | ", name)
    found = _find_date(name, now, local)
    if found is None:
        return None, "kein Termin im Namen"
    start, zone, m = found
    if start - now > PLACEHOLDER_AFTER:
        return None, "Platzhalter-Datum (kein echter Termin)"
    pos = 0
    for seg in _SEP.split(name):
        seg_start = name.find(seg, pos)
        pos = max(pos, seg_start + len(seg))
        if seg_start <= m.start() < seg_start + max(len(seg), 1):  # Datum aus dem Segment entfernen
            seg = (name[seg_start:m.start()] + " " + name[m.end():seg_start + len(seg)])
            seg = re.sub(r"\(\s*[A-Za-z]{2,3}\s*\)", " ", seg)
        seg = seg.strip(" -–:,·")
        if not seg:
            continue
        sm = _STATUS.match(seg)
        if sm:
            status = status or sm.group("s").lower()
            seg = seg[sm.end():].strip(" -–:,·")
            if not seg:
                continue
        cm = _CHANNEL_THEN_TITLE.match(seg)
        if cm:  # "DE: DAZN PPV 3: FC Bayern - BVB"
            channel, seg = cm.group(1), cm.group(2)
        elif _CHANNEL.match(seg) and (re.search(r"\b(?:ppv|event|events|live)\b|\d\s*$", seg, re.I)):
            if not re.search(r"\b(?:ppv|event|events|live)\b", seg, re.I):
                maybe_title = maybe_title or seg  # "US: UFC 300" - Sender oder Titel? Titel, falls sonst nichts
            channel = channel or seg
            continue
        if _is_junk(seg):
            continue
        if not parts:
            seg = _LEAD_TAG.sub("", seg) or seg  # "SC: Top 50 Saves" -> "Top 50 Saves"
        parts.append(_recase(seg))
    if not parts and maybe_title:
        parts.append(_recase(_LEAD_TAG.sub("", maybe_title) or maybe_title))
        channel = "" if channel == maybe_title else channel
    if not parts:
        return None, "kein Titel im Namen"
    return Event(start, parts[0], " · ".join(parts[1:]), status, channel, getattr(zone, "key", "UTC")), ""


def when_label(dt: datetime, local: str = "Europe/Berlin") -> str:
    """"Fr. 18.12. 14:50" in der lokalen Zeit."""
    when = dt.astimezone(_zone(local, "UTC"))
    return f"{('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So')[when.weekday()]}. {when:%d.%m. %H:%M}"


def programmes(ev: Event, lo: datetime, hi: datetime, local: str = "Europe/Berlin", sport: str = "",
               league: str = "") -> list[tuple]:
    """-> [(start, stop, titel, untertitel, beschreibung, kategorie)] im Zeitfenster [lo, hi).
    `sport`/`league`: aus Spielplan-Abgleich bzw. Stichworten ("Eishockey", "DEL") - landen im Untertitel."""
    stop = ev.start + EVENT_LENGTH
    if stop <= lo or ev.start >= hi:
        return []
    label = when_label(ev.start, local)
    desc = "EPG aus dem Kanalnamen erzeugt (Xtream EPG Hub)" + (f" · {ev.channel}" if ev.channel else "")
    kind = " · ".join(dict.fromkeys(x for x in (sport, league) if x))  # "Eishockey · DEL"
    sub = " · ".join(x for x in (kind, ev.sub) if x)
    out = []
    pre = max(lo, ev.start - PRE_LENGTH)
    if pre < ev.start:
        out.append((pre, ev.start, f"Demnächst: {ev.title}", " · ".join(x for x in (f"ab {label}", sub) if x), desc,
                    sport))
    out.append((ev.start, stop, ev.title, sub, desc, sport))
    return out
