"""Sport-Programme anreichern: "LaLiga Spieltag" -> "FC Barcelona vs. Real Madrid – LaLiga".

Spielplaene kommen aus der oeffentlichen ESPN-Scoreboard-API (ohne Schluessel, nur Liga + Monat werden
abgefragt). Ein Programm wird nur umbenannt, wenn
  * der Titel eine bekannte Liga nennt, aber noch keine Mannschaft,
  * es lang genug fuer ein Spiel ist (keine Highlights/Magazine) und
  * genau ein Spiel dieser Liga kurz nach Sendungsbeginn anpfeift.
Mehrere Spiele zur gleichen Zeit (Konferenz) werden als Untertitel aufgelistet, der Titel bleibt.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

_LOGGER = logging.getLogger(__name__)
API = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard"
MAX_BYTES = 8 * 1024 * 1024

# (ESPN-Pfad, Anzeigename, Erkennung im Titel) - spezifischere Ligen zuerst
LEAGUES: list[tuple[str, str, re.Pattern]] = [(p, n, re.compile(r, re.I)) for p, n, r in [
    ("soccer/ger.2", "2. Bundesliga", r"\b2\.\s*(?:fu(?:ss|ß)ball-?)?bundesliga\b|\b2\.\s*bl\b"),
    ("soccer/aut.1", "Admiral Bundesliga", r"admiral[- ]bundesliga|österreichische bundesliga"),
    ("soccer/ger.dfb_pokal", "DFB-Pokal", r"dfb[- ]?pokal"),
    ("soccer/ger.1", "Bundesliga", r"\bbundesliga\b|\bbl\b"),  # Sky: "Live: BL" (2. BL steht oben)
    ("soccer/esp.2", "LaLiga 2", r"la\s?liga\s?(?:2|hypermotion|smartbank)\b|segunda divisi"),
    ("soccer/esp.copa_del_rey", "Copa del Rey", r"copa del rey"),
    ("soccer/esp.1", "LaLiga", r"\bla\s?liga\b|primera divisi"),
    ("soccer/eng.league_cup", "EFL Cup", r"\befl[- ]cup\b|carabao|\bleague cup\b"),
    ("soccer/eng.fa", "FA Cup", r"\bfa[- ]cup\b"),
    ("soccer/eng.2", "Championship", r"\befl championship\b|sky bet championship"),
    ("soccer/eng.1", "Premier League", r"premier league"),
    ("soccer/ita.coppa_italia", "Coppa Italia", r"coppa italia"),
    ("soccer/ita.1", "Serie A", r"\bserie a\b"),
    ("soccer/fra.1", "Ligue 1", r"\bligue 1\b"),
    ("soccer/ned.1", "Eredivisie", r"eredivisie"),
    ("soccer/por.1", "Liga Portugal", r"liga portugal|primeira liga"),
    ("soccer/tur.1", "Süper Lig", r"s[uü]per lig\b"),
    ("soccer/sco.1", "Premiership", r"scottish premiership|\bspfl\b"),
    ("soccer/bel.1", "Pro League", r"jupiler|\bpro league\b"),
    ("soccer/usa.1", "MLS", r"\bmls\b"),
    ("soccer/mex.1", "Liga MX", r"\bliga mx\b"),
    ("soccer/uefa.champions", "Champions League", r"champions league|ligue des champions|liga de campeones"),
    ("soccer/uefa.europa.conf", "Conference League", r"conference league"),
    ("soccer/uefa.europa", "Europa League", r"europa league"),
    ("football/nfl", "NFL", r"\bnfl\b"),
    ("basketball/nba", "NBA", r"\bnba\b"),
    ("hockey/nhl", "NHL", r"\bnhl\b"),
    ("baseball/mlb", "MLB", r"\bmlb\b"),
]]
_ANY_LEAGUE = re.compile("|".join(f"(?:{rx.pattern})" for _, _, rx in LEAGUES), re.I)  # schneller Vorfilter
# Nicht anfassen: andere Sportarten/Wettbewerbe mit gleichem Liga-Wort und Sendungen rund ums Spiel
_SKIP_RE = re.compile(
    r"frauen|women|femenin|féminin|handball|basketball(?!.*\bnba\b)|eishockey|volley|futsal|darts|rugby|"
    r"esports?|e-?football|ea fc|\bu1[79]\b|\bu2[13]\b|highlight|zusammenfassung|resumen|r[ée]sum[ée]|"
    r"magazin|magazine|news|talk|review|analyse|vorbericht|vorschau|preview|countdown|studio|"
    r"wiederholung|re-?live|replay|aufzeichnung|classic|legends|best of|tor des|goles|gol[s]? de|"
    r"doppelpass|sportschau|sportstudio|tor-?show|pressekonferenz|press conference|dokumentation",
    re.I)
# Titel nennt schon eine Paarung ("Barça vs Real"); "Bayern - Dortmund" erkennt der Teamnamen-Abgleich
_PAIRING_RE = re.compile(r"\S\s+(?:vs\.?|v\.|gegen|contra|@)\s+\S", re.I)
_LIVE_RE = re.compile(r"\b(?:live|en directo|en vivo|direct|in diretta|ao vivo)\b", re.I)
KICKOFF_BEFORE = timedelta(minutes=20)  # Anstoss darf so lange VOR Sendungsbeginn liegen
KICKOFF_AFTER = timedelta(minutes=60)   # ... bzw. so lange danach (Vorberichte vor dem Spiel)
MIN_LENGTH = timedelta(minutes=75)      # kuerzere Sendungen sind keine Spieluebertragungen
MAX_LISTED = 6
# Englische ESPN-Namen -> gebraeuchliche Schreibweise
_TEAM_NAMES = {
    "Bayern Munich": "FC Bayern München", "FC Cologne": "1. FC Köln", "Hamburg SV": "Hamburger SV",
    "Borussia Monchengladbach": "Borussia Mönchengladbach", "Fortuna Dusseldorf": "Fortuna Düsseldorf",
    "1. FC Nurnberg": "1. FC Nürnberg", "Hertha Berlin": "Hertha BSC", "Internazionale": "Inter Mailand",
    "AC Milan": "AC Mailand", "Atletico Madrid": "Atlético Madrid", "Greuther Furth": "Greuther Fürth",
    "TSG Hoffenheim": "TSG Hoffenheim", "Karlsruher SC": "Karlsruher SC",
}


@dataclass
class Match:
    kickoff: datetime
    home: str
    away: str
    keys: set[str] = field(default_factory=set)  # normalisierte Teamnamen zur Erkennung im Titel

    @property
    def label(self) -> str:
        return f"{self.home} vs. {self.away}"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower().replace("ß", "ss"))
    return "".join(c for c in s if c.isalnum() and not unicodedata.combining(c))


def _team_keys(team: dict) -> set[str]:
    keys = set()
    for k in ("displayName", "shortDisplayName", "name", "location"):
        v = _norm(str(team.get(k) or ""))
        if len(v) >= 5:
            keys.add(v)
    de = _TEAM_NAMES.get(str(team.get("displayName") or ""))
    if de:
        keys.add(_norm(de))
    return keys


def parse_scoreboard(data: dict) -> list[Match]:
    out: list[Match] = []
    for ev in data.get("events") or []:
        try:
            ko = datetime.fromisoformat(str(ev["date"]).replace("Z", "+00:00"))
            comp = ev["competitions"][0]
            teams = {c.get("homeAway"): c.get("team") or {} for c in comp.get("competitors") or []}
            home, away = teams.get("home"), teams.get("away")
            if not home or not away:
                continue
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if ko.tzinfo is None:
            ko = ko.replace(tzinfo=timezone.utc)
        h = str(home.get("displayName") or "").strip()
        a = str(away.get("displayName") or "").strip()
        if not h or not a:
            continue
        out.append(Match(ko, _TEAM_NAMES.get(h, h), _TEAM_NAMES.get(a, a), _team_keys(home) | _team_keys(away)))
    return out


def _months(lo: datetime, hi: datetime) -> list[str]:
    months, cur = [], datetime(lo.year, lo.month, 1)
    while cur <= hi.replace(tzinfo=None):
        months.append(cur.strftime("%Y%m"))
        cur = datetime(cur.year + cur.month // 12, cur.month % 12 + 1, 1)
    return months


async def fetch_fixtures(session, lo: datetime, hi: datetime, headers: dict | None = None,
                         timeout: float = 20) -> dict[str, list[Match]]:
    """Spielplaene aller bekannten Ligen fuer [lo, hi]. Fehler einzelner Ligen werden nur geloggt."""
    import aiohttp  # erst hier: das Modul bleibt ohne aiohttp testbar

    from .net import get_safe, read_limited

    sem = asyncio.Semaphore(6)
    result: dict[str, list[Match]] = {}

    async def one(path: str, month: str) -> None:
        async with sem:
            try:
                resp = await get_safe(session, API.format(path), params={"dates": month, "limit": "500"},
                                      same_host_only=True, headers=headers,
                                      timeout=aiohttp.ClientTimeout(total=timeout))
                try:
                    if resp.status != 200:
                        return
                    data = json.loads(await read_limited(resp, MAX_BYTES))
                finally:
                    resp.release()
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                _LOGGER.debug("Spielplan %s %s nicht abrufbar: %s", path, month, err)
                return
        result.setdefault(path, []).extend(
            m for m in parse_scoreboard(data if isinstance(data, dict) else {}) if lo <= m.kickoff <= hi)

    await asyncio.gather(*(one(p, m) for p, _, _ in LEAGUES for m in _months(lo, hi)))
    for matches in result.values():
        matches.sort(key=lambda m: m.kickoff)
    return result


class Enricher:
    """Wird beim XMLTV-Bau fuer jedes geschriebene Programm aufgerufen (im Executor)."""

    def __init__(self, fixtures: dict[str, list[Match]]) -> None:
        self.fixtures = fixtures
        self.count = 0
        self.samples: list[tuple[str, str]] = []
        # Diagnose: Sendungen mit Liga im Titel, die NICHT ergaenzt wurden (Grund -> Anzahl / Beispiele)
        self.skipped: Counter = Counter()
        self.skip_samples: dict[str, list[tuple[str, str]]] = {}

    def __call__(self, elem: ET.Element, start: datetime, stop: datetime | None) -> str | None:
        """Gibt den angezeigten Text der Ergaenzung zurueck (oder None)."""
        titles = elem.findall("title")
        if not titles or not self.fixtures:
            return None
        title = (titles[0].text or "").strip()
        sub_el = elem.find("sub-title")
        sub = (sub_el.text or "").strip() if sub_el is not None else ""
        if not _ANY_LEAGUE.search(f"{title} {sub}"):  # fast alle Programme: sofort weiter
            return None
        hit, reason = self._lookup(title, sub, start, stop)
        if hit is None:
            if reason:
                self.skipped[reason] += 1
                lst = self.skip_samples.setdefault(reason, [])
                if len(lst) < 4:
                    lst.append((start.astimezone(timezone.utc).strftime("%a %d.%m. %H:%M UTC"), title))
            return None
        new_title, new_sub = hit
        if new_title:
            for t in titles:
                t.text = new_title
        if new_sub:
            if sub_el is None:
                sub_el = ET.Element("sub-title")
                lang = titles[0].get("lang")
                if lang:
                    sub_el.set("lang", lang)
                elem.insert(list(elem).index(titles[-1]) + 1, sub_el)
                sub_el.text = new_sub
            else:  # vorhandenen Untertitel behalten, Paarungen in die Beschreibung
                desc = elem.find("desc")
                if desc is None:
                    desc = ET.Element("desc")
                    elem.insert(list(elem).index(sub_el) + 1, desc)
                desc.text = f"{new_sub}\n{desc.text or ''}".strip()
        self.count += 1
        shown = new_title or f"{title} | {new_sub}"
        if len(self.samples) < 15:
            self.samples.append((title, shown))
        return shown

    def _lookup(self, title: str, sub: str, start: datetime, stop: datetime | None):
        """-> ((neuer Titel, Untertitel), None) oder (None, Grund)."""
        hay = f"{title} {sub}"
        if not title:
            return None, ""
        if _SKIP_RE.search(hay):
            return None, "Highlights/Magazin/andere Sportart"
        if _PAIRING_RE.search(title):
            return None, "Paarung steht schon im Titel"
        if stop is not None and stop - start < MIN_LENGTH:
            return None, "kuerzer als 75 min"
        for path, label, rx in LEAGUES:
            if not rx.search(hay):
                continue
            matches = self.fixtures.get(path) or []
            if not matches:
                return None, f"kein Spielplan fuer {label}"
            norm = _norm(hay)
            if any(k in norm for m in matches if abs(m.kickoff - start) < timedelta(hours=12) for k in m.keys):
                return None, "Mannschaft steht schon im Titel"
            hits = [m for m in matches
                    if start - KICKOFF_BEFORE <= m.kickoff <= start + KICKOFF_AFTER
                    and (stop is None or m.kickoff < stop - timedelta(minutes=30))]
            if not hits:
                return None, f"kein {label}-Spiel zur Sendezeit (Wiederholung?)"
            if len(hits) == 1:
                live = "Live: " if _LIVE_RE.search(title) else ""
                return (f"{live}{hits[0].label} – {label}", (title if not sub else "")), None
            listed = " · ".join(m.label for m in hits[:MAX_LISTED]) + (" …" if len(hits) > MAX_LISTED else "")
            return ("", listed), None
        return None, ""
