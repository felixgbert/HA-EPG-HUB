"""EPG fuer Event-/PPV-Kanaele aus dem Kanalnamen bauen.

Anbieter schreiben das Event direkt in den Namen, z. B.
  "LIVE | DÄNEMARK - NIEDERLANDE | SPIEL UM PLATZ 5 | Fri 18 Dec 14:50 CET (DE) | 8K EXCLUSIVE | DE: DYN PPV 1"
Daraus wird eine Sendung "Dänemark - Niederlande" (Untertitel "Spiel um Platz 5") ab 14:50 und davor
ein Block "Demnächst: …".
Ohne Termin im Namen wird keine Uhrzeit erfunden: nur klar erkennbare Events ("LIVE | A - B | Liga | DE: DAZN PPV 1")
bekommen Bloecke "Sendezeit unbekannt" fuer die naechsten Stunden, damit der Player wenigstens zeigt, was laeuft.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

EVENT_LENGTH = timedelta(hours=3)  # Sport inkl. Verlaengerung/Vor- und Nachbericht
PRE_LENGTH = timedelta(hours=48)  # so lange vorher steht "Demnächst: …" im EPG
UNDATED_LENGTH = timedelta(hours=24)  # Event ohne Termin: so weit ab Build-Zeit (naechster Lauf erneuert es)
GENERATED_NOTE = "EPG aus dem Kanalnamen erzeugt (Xtream IPTV Hub)"
_LIVE_STATUS = {"live", "now", "jetzt"}
_SOON_STATUS = {"next", "upcoming", "soon", "coming up", "gleich", "demnächst"}
# Paarung im Titel: "A - B", "A vs. B", "A @ B" (Zahlen/Daten wie "2025 - 2026" zaehlen nicht)
# Platzhalter statt Event ("SKY BOX OFFICE - NO EVENT", "PPV 3 - OFFLINE")
_NO_EVENT = re.compile(r"\b(?:no|kein(?:e)?)\s+(?:event|stream|sendung|signal|programm)\b|\boffline\b|"
                       r"\bnot live\b|\bstay tuned\b|\bcoming soon\b|\btb[ad]\b|\bend of stream\b|\bsendeschluss\b",
                       re.I)
_PAIR = re.compile(r"[^\W\d]{2,}\.?\s+(?:[-–]|vs\.?|v\.?|gegen|@)\s+[^\W\d]{2,}", re.I)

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
_TIME = r"(?:um\s+|@\s*|at\s+)?(?P<h>\d{1,2})[:.h](?P<mi>\d{2})\s*(?P<ap>[ap]\.?m\.?)?\s*(?:uhr\s*)?\(?(?P<tz>[a-z]{2,4}\b)?\)?"
_DATE_PATTERNS = [
    # "Fri 18 Dec 14:50 CET", "18. Dez 2026 20:15"
    re.compile(_WD + r"(?P<d>\d{1,2})\.?\s+(?P<mon>[a-zä]{3})[a-zä]*\.?\s+(?:(?P<y>\d{4})\s+)?" + _TIME, re.I),
    # "Sat Dec 19 7:30PM ET", "Dec 19th, 2026 @ 7:30 PM EST"
    re.compile(_WD + r"(?P<mon>[a-zä]{3})[a-zä]*\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?:(?P<y>\d{4})\s+)?" + _TIME, re.I),
    # "Sa 19.12. 20:30", "19.12.2026 um 20:30 Uhr"
    re.compile(_WD + r"(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{2,4})?,?\s+" + _TIME, re.I),
    # "2026-12-19 20:30", "2026-12-22 | 00:30 (GMT)"
    re.compile(r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?:[ T]|\s*[|│┃·,]\s*)" + _TIME, re.I),
    # "23-12-2026 | 13:24 (GMT)", "23-12-2026 13:24" (Tag zuerst; mit Schraegstrich waere es mehrdeutig)
    re.compile(r"\b(?P<d>\d{1,2})-(?P<m>\d{1,2})-(?P<y>\d{4})(?:[ T]|\s*[|│┃·,]\s*)" + _TIME, re.I),
]
_STATUS = re.compile(r"^(?P<s>live|next|upcoming|now|soon|coming up|replay|ended|end|finished|jetzt|gleich|demnächst)"
                     r"(?:\s*[:\-–]\s*|$)", re.I)
_CHANNEL = re.compile(r"^[A-Z]{2,4}\s*[:|]\s*\S")  # "DE: DYN PPV 1"
_CHANNEL_THEN_TITLE = re.compile(r"^([A-Z]{2,4}\s*:\s*[^:]*?\b(?:PPV|EVENTS?)\b\s*\d*)\s*[:\-–]\s*(\S.*)$", re.I)
_TAIL_CHANNEL = re.compile(r"\s:(?=\S)([^:|@]{1,30})$")  # Sender am Ende nach " :"
_AT_SEP = re.compile(r"\s+@\s+(?=[A-Za-z]{3}\b|\d)")  # "Titel @ Dec 18 07:30" -> eigenes Segment
_LEAD_TAG = re.compile(r"^[A-Z]{2}\s*:\s+(?=\S)")
PLACEHOLDER_AFTER = timedelta(days=366)  # "(2098-12-31 08:00:01)" = Platzhalter des Anbieters
_JUNK_WORDS = {"8k", "4k", "uhd", "fhd", "hd", "sd", "exclusive", "raw", "hevc", "multi", "audio", "de", "en",
               "ger", "eng", "ᴴᴰ", "ᵁᴴᴰ", "ᴿᴬᵂ", "only", "backup", "all"}  # "all": Sprachangabe ("| all |")
_JUNK_RE = re.compile(r"^\d+(?:fps|p|k)$", re.I)
# bleiben in Grossbuchstaben ("UFC", "FC Bayern", "NBA")
_ABBR = {"ufc", "bbc", "nba", "nfl", "nhl", "mlb", "wwe", "aew", "pfl", "fc", "sc", "sv", "vfb", "vfl", "bvb", "psg", "usa",
         "uk", "wm", "em", "dfb", "uefa", "fifa", "ehf", "ihf", "f1", "f2", "gp", "tsg", "rb", "ac", "ssc", "afc",
         "ii", "iii", "iv", "ncaa", "pdc", "ny", "tv", "ppv", "dfl", "atp", "wta", "mma", "ko", "cf", "cd",
         "ud", "sd", "us", "dyn", "bkfc", "ksw", "ibf", "wbc", "wba", "wbo", "ufc", "nrl", "afl", "ipl", "hsg",
         "thsv", "tvb", "thw", "hc", "ehc", "ev", "esv", "sg", "dhfk", "mt", "chl"}
_SMALL = {"vs", "vs.", "v", "v.", "und", "and", "de", "del", "der", "die", "das", "of", "the", "um", "im", "in", "at",
          "von", "zu", "gegen", "en", "et"}


@dataclass
class Event:
    start: datetime | None  # UTC; None = kein Termin im Namen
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


MAX_NAME = 400  # echte Event-Namen sind < 250 Zeichen; laengere wuerden die Datums-Suche quadratisch verlangsamen
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f]+")


def _prepare(name: str) -> tuple[str, str]:
    """-> (Name ohne Sender am Ende, Sender). Steuerzeichen raus (sonst ungueltiges XML im EPG), Laenge begrenzt."""
    name = _CTRL.sub(" ", str(name or ""))[:MAX_NAME]
    channel = ""
    tail = _TAIL_CHANNEL.search(name)  # "SC: Top 50 Saves @ Dec 18 07:30 :TSN+ 03"
    if tail:
        channel, name = tail.group(1).strip(), name[:tail.start()]
    return _AT_SEP.sub(" | ", name), channel


def parse_event(name: str, now: datetime, local: str = "Europe/Berlin") -> tuple[Event | None, str]:
    """-> (Event, "") oder (None, Grund)."""
    name, channel = _prepare(name)
    found = _find_date(name, now, local)
    if found is None:
        return None, "kein Termin im Namen"
    start, zone, m = found
    if start - now > PLACEHOLDER_AFTER:
        return None, "Platzhalter-Datum (kein echter Termin)"
    status, channel, parts = _segments(name, m, channel)
    if not parts:
        return None, "kein Titel im Namen"
    return Event(start, parts[0], " · ".join(parts[1:]), status, channel, getattr(zone, "key", "UTC")), ""


def parse_undated(name: str) -> Event | None:
    """Event ohne Termin im Namen - nur wenn es eindeutig ein laufendes/angekuendigtes Event ist:
    Status ("LIVE", "NEXT" ...) oder eine Paarung im Titel. Reine Kanalnamen ("DE: DYN PPV 4",
    "DE: BUNDESLIGA REPLAY 1") und beendete Events ("ENDED | …") ergeben None."""
    name, channel = _prepare(name)
    status, channel, parts = _segments(name, None, channel)
    if not parts or status in ("replay", "ended", "end", "finished") or _NO_EVENT.search(name):
        return None
    if status not in _LIVE_STATUS | _SOON_STATUS and not _PAIR.search(parts[0]):
        return None
    return Event(None, parts[0], " · ".join(parts[1:]), status, channel, "")


def _segments(name: str, m, channel: str) -> tuple[str, str, list[str]]:
    """Name in Status, Sender und Titelteile zerlegen; `m` = Datums-Treffer (wird entfernt) oder None."""
    status, parts, maybe_title = "", [], ""
    pos = 0
    for seg in _SEP.split(name):
        seg_start = name.find(seg, pos)
        pos = max(pos, seg_start + len(seg))
        seg_end = seg_start + max(len(seg), 1)
        if m is not None and seg_start < m.end() and m.start() < seg_end:  # Datum (auch ueber "|" hinweg) entfernen
            seg = name[seg_start:max(seg_start, m.start())] + " " + name[min(seg_end, m.end()):seg_start + len(seg)]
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
    return status, channel, parts


def when_label(dt: datetime, local: str = "Europe/Berlin") -> str:
    """"Fr. 18.12. 14:50" in der lokalen Zeit."""
    when = dt.astimezone(_zone(local, "UTC"))
    return f"{('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So')[when.weekday()]}. {when:%d.%m. %H:%M}"


_NOISE = re.compile(r"\s*\((?:original ?kommentar|original commentary|ohne kommentar|multi ?audio)\)", re.I)


def titles(ev: Event, sport: str = "", league: str = "") -> tuple[str, str]:
    """-> (Titel der Sendung, Kern ohne Sportart). Viele Player zeigen nur den Titel - deshalb stehen Sportart und
    Wettbewerb dort: "Rugby: Stade Français - Northampton Saints – Champions Cup". Titel mit eigenem Vorspann
    ("UFC 310: Pantoja vs Asakura") bleiben unveraendert."""
    core = _NOISE.sub("", ev.title).strip()
    if league and league.lower() not in core.lower() and core.lower() not in league.lower():
        core = f"{core} – {league}"
    elif not league and ev.sub:  # ohne bekannte Liga: Angaben des Anbieters ("Courchevel – Slalom, 1. Lauf")
        extra: list[str] = []
        for part in (_NOISE.sub("", p).strip() for p in ev.sub.split(" · ")):
            if part and part.lower() not in core.lower() and len(", ".join(extra + [part])) <= 45:
                extra.append(part)
        if extra:
            core = f"{core} – {', '.join(extra)}"
    if sport and ":" not in ev.title and sport.lower() not in ev.title.lower():
        return f"{sport}: {core}", core
    return core, core


def programmes(ev: Event, lo: datetime, hi: datetime, local: str = "Europe/Berlin", sport: str = "",
               league: str = "") -> list[tuple]:
    """-> [(start, stop, titel, untertitel, beschreibung, kategorie)] im Zeitfenster [lo, hi).
    `sport`/`league`: aus Spielplan-Abgleich bzw. Stichworten ("Eishockey", "DEL") - stehen im Titel,
    im Untertitel, in der Beschreibung und als Kategorie (Genre)."""
    stop = ev.start + EVENT_LENGTH
    if stop <= lo or ev.start >= hi:
        return []
    label = when_label(ev.start, local)
    sub = _sub(ev, sport, league)
    desc = _desc(ev, sport, league, f"Beginn: {label}")
    title, core = titles(ev, sport, league)
    out = []
    pre = max(lo, ev.start - PRE_LENGTH)
    if pre < ev.start:
        out.append((pre, ev.start, f"Demnächst: {core}", " · ".join(x for x in (f"ab {label}", sub) if x), desc,
                    sport))
    out.append((ev.start, stop, title, sub, desc, sport))
    return out


def _sub(ev: Event, sport: str, league: str) -> str:
    """Untertitel "Sportart · Liga · Runde" - doppelte Angaben (Liga steht schon im Namen) nur einmal."""
    items: list[str] = []
    for x in (sport, league, *ev.sub.split(" · ")):
        if x and not any(x.lower() in y.lower() or y.lower() in x.lower() for y in items):
            items.append(x)
    return " · ".join(items)


def _desc(ev: Event, sport: str, league: str, when: str) -> str:
    """Beschreibung - viele Player zeigen nur Titel + Beschreibung, daher Sportart/Liga auch hier."""
    lines = [_sub(ev, sport, league), when, f"Sender: {ev.channel}" if ev.channel else "", GENERATED_NOTE]
    return "\n".join(x for x in lines if x)


def undated_programmes(ev: Event, now: datetime, lo: datetime, hi: datetime, sport: str = "",
                       league: str = "") -> list[tuple]:
    """Event ohne Termin: Bloecke a EVENT_LENGTH ab der vollen Stunde fuer UNDATED_LENGTH, Titel ohne erfundene Zeit."""
    start = now.replace(minute=0, second=0, microsecond=0)
    end = min(start + UNDATED_LENGTH, hi)
    title, core = titles(ev, sport, league)
    title = f"Demnächst: {core}" if ev.status in _SOON_STATUS else title
    sub = " · ".join(x for x in (_sub(ev, sport, league), "Sendezeit unbekannt") if x)
    desc = _desc(ev, sport, league, "Sendezeit unbekannt – der Kanalname nennt keinen Termin")
    out = []
    t = max(start, lo)
    while t < end:
        out.append((t, min(t + EVENT_LENGTH, end), title, sub, desc, sport))
        t += EVENT_LENGTH
    return out


IDLE_TITLE = "Derzeit kein Event"
IDLE_BLOCK = timedelta(hours=4)
IDLE_SPAN = timedelta(hours=48)


def idle_programmes(now: datetime) -> list[tuple]:
    """Slot ohne Event: Hinweis-Bloecke ab der vollen Stunde statt leerem EPG (sonst wirkt der Sender kaputt).
    Der stuendliche Abgleich ersetzt sie, sobald der Anbieter dem Slot ein Event gibt."""
    t = now.replace(minute=0, second=0, microsecond=0)
    end = t + IDLE_SPAN
    desc = "Auf diesem Event-Kanal ist gerade nichts angekündigt. Kommt ein Event, steht es nach dem nächsten " \
           "stündlichen Abgleich hier."
    out = []
    while t < end:
        out.append((t, t + IDLE_BLOCK, IDLE_TITLE, "", desc, ""))
        t += IDLE_BLOCK
    return out


EVENT_AHEAD = timedelta(days=7)  # Events weiter in der Zukunft erst spaeter in die Playlist
_DONE_STATUS = {"ended", "end", "finished"}


def drop_reason(name: str, now: datetime, local: str = "Europe/Berlin", ahead: timedelta = EVENT_AHEAD) -> str:
    """Warum ein Event-Kanal nicht in die Playlist gehoert ("" = behalten): Termin vorbei, "ENDED", Platzhalter
    (2098-12-31), leerer Slot (kein Termin und keine Paarung - "DE: DYN PPV 4") oder mehr als `ahead` entfernt.
    Wird der Slot spaeter belegt, nimmt ihn der naechste (stuendliche) Abgleich wieder auf."""
    ev, why = parse_event(name, now, local)
    if ev is None:
        if why == "kein Termin im Namen":
            prepared, channel = _prepare(name)
            status = _segments(prepared, None, channel)[0]
            if status in _DONE_STATUS:
                return "beendet"
            return "" if parse_undated(name) is not None else "leerer Slot"
        return "Platzhalter" if why.startswith("Platzhalter") else "leerer Slot"
    if ev.status in _DONE_STATUS or ev.start + EVENT_LENGTH <= now:
        return "beendet"
    if ev.start - now > ahead:
        return "mehr als 7 Tage voraus"
    return ""


def name_programmes(name: str, now: datetime, local: str = "Europe/Berlin", sport: str = "",
                    league: str = "") -> list[tuple]:
    """EPG eines Event-Kanals allein aus seinem (aktuellen) Namen - fuer die Playlist zwischen zwei Laeufen."""
    lo, hi = now - timedelta(hours=EVENT_LENGTH.total_seconds() // 3600), now + EVENT_AHEAD + timedelta(days=1)
    ev, why = parse_event(name, now, local)
    if ev is not None:
        return programmes(ev, lo, hi, local, sport, league)
    if why != "kein Termin im Namen":
        return []
    ev = parse_undated(name)
    return undated_programmes(ev, now, lo, hi, sport, league) if ev is not None else []
