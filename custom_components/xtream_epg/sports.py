"""Sport-Programme anreichern: "LaLiga Spieltag" -> "FC Barcelona vs. Real Madrid – LaLiga".

Spielplaene kommen aus zwei oeffentlichen APIs ohne Schluessel: ESPN (Liga + Monat) und OpenLigaDB
(Liga + Saison; DEL, DEL2, PDC-Darts und - mit deutschen Teamnamen - Bundesliga, DFB-Pokal, Champions League).
Liefern beide eine Liga, gewinnt OpenLigaDB; faellt eine Quelle aus, springt die andere ein. Ein Programm wird nur umbenannt, wenn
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
OL_API = "https://api.openligadb.de"
MAX_BYTES = 8 * 1024 * 1024
TOTAL_TIMEOUT = 90  # Sekunden fuer alle Spielplaene zusammen - was bis dahin da ist, wird genutzt

# (Schluessel, Anzeigename, Erkennung im Titel, Sportart) - spezifischere Ligen zuerst.
# Schluessel = ESPN-Pfad; "ol/..." gibt es nur bei OpenLigaDB.
LEAGUES: list[tuple[str, str, re.Pattern, str]] = [(p, n, re.compile(r, re.I), sp) for p, n, r, sp in [
    ("soccer/ger.2", "2. Bundesliga", r"\b2\.\s*(?:fu(?:ss|ß)ball-?)?bundesliga\b|\b2\.\s*bl\b", "soccer"),
    ("soccer/aut.1", "Admiral Bundesliga", r"admiral[- ]bundesliga|österreichische bundesliga", "soccer"),
    ("soccer/ger.dfb_pokal", "DFB-Pokal", r"dfb[- ]?pokal", "soccer"),
    ("soccer/ger.1", "Bundesliga", r"\bbundesliga\b|\bbl\b", "soccer"),  # Sky: "Live: BL" (2. BL steht oben)
    ("soccer/esp.2", "LaLiga 2", r"la\s?liga\s?(?:2|hypermotion|smartbank)\b|segunda divisi", "soccer"),
    ("soccer/esp.copa_del_rey", "Copa del Rey", r"copa del rey", "soccer"),
    ("soccer/esp.1", "LaLiga", r"\bla\s?liga\b|primera divisi", "soccer"),
    ("soccer/eng.league_cup", "EFL Cup", r"\befl[- ]cup\b|carabao|\bleague cup\b", "soccer"),
    ("soccer/eng.fa", "FA Cup", r"\bfa[- ]cup\b", "soccer"),
    ("soccer/eng.2", "Championship", r"\befl championship\b|sky bet championship", "soccer"),
    ("soccer/eng.1", "Premier League", r"premier league", "soccer"),
    ("soccer/ita.coppa_italia", "Coppa Italia", r"coppa italia", "soccer"),
    ("soccer/ita.1", "Serie A", r"\bserie a\b", "soccer"),
    ("soccer/fra.1", "Ligue 1", r"\bligue 1\b", "soccer"),
    ("soccer/ned.1", "Eredivisie", r"eredivisie", "soccer"),
    ("soccer/por.1", "Liga Portugal", r"liga portugal|primeira liga", "soccer"),
    ("soccer/tur.1", "Süper Lig", r"s[uü]per lig\b", "soccer"),
    ("soccer/sco.1", "Premiership", r"scottish premiership|\bspfl\b", "soccer"),
    ("soccer/bel.1", "Pro League", r"jupiler|\bpro league\b", "soccer"),
    ("soccer/usa.1", "MLS", r"\bmls\b", "soccer"),
    ("soccer/mex.1", "Liga MX", r"\bliga mx\b", "soccer"),
    ("soccer/uefa.champions", "Champions League", r"champions league|ligue des champions|liga de campeones", "soccer"),
    ("soccer/uefa.europa.conf", "Conference League", r"conference league", "soccer"),
    ("soccer/uefa.europa", "Europa League", r"europa league", "soccer"),
    ("football/nfl", "NFL", r"\bnfl\b", "football"),
    ("basketball/nba", "NBA", r"\bnba\b", "basketball"),
    ("hockey/nhl", "NHL", r"\bnhl\b", "hockey"),
    ("ol/del2", "DEL2", r"(?-i:\bDEL\s?-?2\b)|\bdel2\b", "hockey"),
    # "DEL" nur in Grossbuchstaben - "del" ist Spanisch ("Copa del Rey", "Resumen del partido")
    ("ol/del", "DEL", r"(?-i:\bDEL\b)(?!\s?-?2)|penny[- ]del\b|deutsche eishockey[- ]liga", "hockey"),
    ("ol/darts", "Darts", r"\bdarts?\b|\bpdc\b", "darts"),
    ("baseball/mlb", "MLB", r"\bmlb\b", "baseball"),
]]
_ANY_LEAGUE = re.compile("|".join(f"(?:{rx.pattern})" for _, _, rx, _ in LEAGUES), re.I)  # schneller Vorfilter
# Nicht anfassen: andere Sportarten/Wettbewerbe mit gleichem Liga-Wort und Sendungen rund ums Spiel
_SKIP_RE = re.compile(
    r"frauen|women|femenin|féminin|volley|futsal|rugby|"
    r"esports?|e-?football|ea fc|\bu1[79]\b|\bu2[13]\b|highlight|zusammenfassung|resumen|r[ée]sum[ée]|"
    r"magazin|magazine|news|talk|review|analyse|vorbericht|vorschau|preview|countdown|studio|features?\b|"
    r"on the fly|interview|\binside\b|road to|"
    r"wiederholung|re-?live|replay|aufzeichnung|classic|legends|best of|tor des|goles|gol[s]? de|"
    r"doppelpass|sportschau|sportstudio|tor-?show|pressekonferenz|press conference|dokumentation",
    re.I)
# Sportart-Woerter: "Handball-Bundesliga" ist kein Fussball, "Eishockey: PENNY DEL" aber sehr wohl DEL
_SPORT_WORDS = [(re.compile(r, re.I), sp) for r, sp in (
    (r"handball", "handball"), (r"basketball|\bbbl\b", "basketball"), (r"eishockey|ice hockey|\bhockey\b", "hockey"),
    (r"\bdarts?\b", "darts"), (r"fu(?:ss|ß)ball|soccer|f[uú]tbol", "soccer"))]
# Titel nennt schon eine Paarung ("Barça vs Real"); "Bayern - Dortmund" erkennt der Teamnamen-Abgleich
_PAIRING_RE = re.compile(r"\S\s+(?:vs\.?|v\.|gegen|contra|@)\s+\S", re.I)
_LIVE_RE = re.compile(r"\b(?:live|en directo|en vivo|direct|in diretta|ao vivo)\b", re.I)
KICKOFF_BEFORE = timedelta(minutes=20)  # Anstoss darf so lange VOR Sendungsbeginn liegen
KICKOFF_AFTER = timedelta(minutes=60)   # ... bzw. so lange danach (Vorberichte vor dem Spiel)
MIN_LENGTH = timedelta(minutes=75)      # kuerzere Sendungen sind keine Spieluebertragungen
MAX_LISTED = 6
SESSION_SPORTS = {"darts"}
SPORT_DE = {"soccer": "Fußball", "hockey": "Eishockey", "basketball": "Basketball", "football": "American Football",
            "baseball": "Baseball", "darts": "Darts", "handball": "Handball"}
# Sportart aus Freitext (PPV-Kanalnamen, Sendungstitel) - Reihenfolge: Spezifisches zuerst
_SPORT_GUESS = [(re.compile(r, re.I), sp) for r, sp in (
    (r"\b(?:ufc|mma|bkfc|ksw|pfl|oktagon|cage warriors|bellator)\b", "Kampfsport (MMA)"),
    (r"\b(?:boxing|boxen|boxkampf|fight night|wbc|wba|ibf|wbo|matchroom|queensberry)\b", "Boxen"),
    (r"\b(?:wwe|aew|wrestling|tna)\b", "Wrestling"),
    (r"\b(?:darts?|pdc)\b", "Darts"),
    (r"\b(?:rugby|six nations|nrl|super rugby|top 14|premiership rugby|gallagher premiership|united rugby|urc|"
     r"investec|(?<!concacaf )champions cup|challenge cup)\b", "Rugby"),
    # Feldhockey vor Eishockey ("Hockey-Bundesliga" bei Dyn ist Feld-/Hallenhockey)
    (r"\b(?:feldhockey|hallenhockey|hockey[- ]?bundesliga|fih|hockey pro league|field hockey)\b", "Hockey"),
    (r"\b(?:eishockey|ice hockey|hockey|nhl|ahl|khl|del2?|ice tigers|eisbären|pinguins)\b", "Eishockey"),
    (r"\b(?:basketball|nba|wnba|bbl|euroleague|eurocup|baskets|ncaab)\b", "Basketball"),
    (r"\b(?:handball|ehf|hbl)\b", "Handball"),
    (r"\b(?:volleyball|volley|superlega|cev)\b", "Volleyball"),
    (r"\b(?:tennis|atp|wta|davis cup|wimbledon|roland garros|us open)\b", "Tennis"),
    (r"\b(?:nfl|ncaaf|super bowl|american football)\b", "American Football"),
    (r"\b(?:mlb|baseball)\b", "Baseball"),
    (r"\b(?:f1|f2|f3|formel|formula|motogp|moto2|moto3|nascar|indycar|dtm|rally|rallye|wrc|wec|superbike|grand prix)\b",
     "Motorsport"),
    (r"\b(?:golf|pga|lpga|dp world tour|ryder cup|liv golf)\b", "Golf"),
    (r"\b(?:cycling|radsport|tour de|giro|vuelta|cyclocross|bahnrad)\b", "Radsport"),
    (r"\b(?:ski|biathlon|skispringen|ski jumping|langlauf|rodeln|bobsport|eiskunstlauf|figure skating|snowboard|"
     r"eisschnelllauf)\b", "Wintersport"),
    (r"\b(?:cricket|ipl|t20|test match)\b", "Cricket"),
    (r"\b(?:snooker|pool billiard|billard)\b", "Snooker/Billard"),
    (r"\b(?:tischtennis|table tennis|ttf)\b", "Tischtennis"),
    (r"\b(?:leichtathletik|athletics|marathon|diamond league)\b", "Leichtathletik"),
    (r"turnen\b|\bgymnastics\b", "Turnen"),
    (r"\b(?:tchoukball|floorball|unihockey|squash|badminton|fechten|fencing|schwimmen|swimming|wasserball|"
     r"water polo|rudern|rowing|kanu|canoe|judo|ringen|wrestling-em|karate|taekwondo|triathlon|bowling|"
     r"faustball|korfball|lacrosse|esports?)\b", None),
    (r"\b(?:fu(?:ss|ß)ball|soccer|f[uú]tbol|calcio|bundesliga|la ?liga|premier league|serie a|ligue 1|"
     r"champions league|europa league|conference league|uefa|fifa|concacaf|conmebol|dfb|pokal|copa|uwcl|"
     r"k?fc|fsv|vfl|vfb|tsv|sv|ssv|spvgg|sc|1\.\s?fc|united|athletic|atl[eé]tico|real|sporting|olympique)\b",
     "Fußball"),
)]


_SPORT_DE_WORD = {"tchoukball": "Tchoukball", "floorball": "Floorball", "unihockey": "Floorball", "squash": "Squash",
                  "badminton": "Badminton", "fechten": "Fechten", "fencing": "Fechten", "schwimmen": "Schwimmen",
                  "swimming": "Schwimmen", "wasserball": "Wasserball", "water polo": "Wasserball", "rudern": "Rudern",
                  "rowing": "Rudern", "kanu": "Kanu", "canoe": "Kanu", "judo": "Judo", "ringen": "Ringen",
                  "wrestling-em": "Ringen", "karate": "Karate", "taekwondo": "Taekwondo", "triathlon": "Triathlon",
                  "bowling": "Bowling", "faustball": "Faustball", "korfball": "Korfball", "lacrosse": "Lacrosse",
                  "esport": "E-Sport", "esports": "E-Sport"}


def guess_sport(text: str) -> str:
    """Sportart aus einem Titel oder PPV-Kanalnamen ("BBC Coburg vs. Basketball Löwen" -> Basketball)."""
    for rx, sp in _SPORT_GUESS:
        m = rx.search(text or "")
        if m:
            return sp or _SPORT_DE_WORD.get(m.group(0).lower(), m.group(0).title())
    return ""


def find_fixture(fixtures: dict[str, list[Match]], text: str, start: datetime,
                 window: timedelta = timedelta(hours=6)) -> tuple[Match, str, str] | None:
    """Paarung aus einem Freitext im Spielplan finden: beide Teams muessen vorkommen, Anstoss nahe `start`.
    -> (Spiel, Liga-Anzeige, Sportart deutsch) oder None."""
    norm = _norm(text or "")
    if len(norm) < 6:
        return None
    for path, label, _rx, sport in LEAGUES:
        for m in fixtures.get(path) or ():
            if abs(m.kickoff - start) > window:
                continue
            if any(k in norm for k in m.home_keys) and any(k in norm for k in m.away_keys):
                return m, (m.comp or label), SPORT_DE.get(sport, "")
    return None


def add_category(elem: ET.Element, sport: str, lang: str = "de") -> None:
    """XMLTV-<category> setzen (viele TV-Apps zeigen sie als Genre/Farbe), vorhandene gleiche nicht doppelt."""
    if not sport or any((c.text or "").strip().lower() == sport.lower() for c in elem.findall("category")):
        return
    cat = ET.Element("category", {"lang": lang})
    cat.text = sport
    anchor = [i for i, ch in enumerate(elem) if ch.tag in ("title", "sub-title", "desc", "credits", "date")]
    elem.insert(anchor[-1] + 1 if anchor else len(elem), cat)  # eine Sendung = mehrere Partien hintereinander -> alle Partien der Sendung auflisten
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
    comp: str = ""  # Wettbewerb, falls genauer als die Liga ("PDC Darts-WM")
    home_keys: set[str] = field(default_factory=set)
    away_keys: set[str] = field(default_factory=set)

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
        hk, ak = _team_keys(home), _team_keys(away)
        out.append(Match(ko, _TEAM_NAMES.get(h, h), _TEAM_NAMES.get(a, a), hk | ak, home_keys=hk, away_keys=ak))
    return out


# Woerter, die in vielen Teamnamen vorkommen - taugen nicht zur Erkennung
_GENERIC = {"borussia", "eintracht", "united", "sporting", "athletic", "olympique", "hockey", "eishockey",
            "football", "fussball", "verein", "tigers", "eagles", "panther", "pinguins", "pinguine", "lions"}


def _ol_keys(team: dict) -> set[str]:
    keys = set()
    name = str(team.get("teamName") or "")
    for v in (name, str(team.get("shortName") or "")):
        n = _norm(v)
        if len(n) >= 5:
            keys.add(n)
    for word in re.split(r"[\s.\-/]+", name):  # "Straubing" aus "Straubing Tigers"
        n = _norm(word)
        if len(n) >= 6 and n not in _GENERIC:
            keys.add(n)
    return keys


def _ol_comp(league_name: str) -> str:
    """"PDC Darts WM 2027" -> "PDC Darts WM"; "DEL 2026/2027" -> "DEL"."""
    return re.sub(r"\s*\b(?:19|20)\d\d(?:\s*/\s*(?:19|20)?\d\d)?\b\s*", " ", league_name).strip(" -")


def parse_openligadb(data: list) -> list[Match]:
    out: list[Match] = []
    for m in data if isinstance(data, list) else []:
        try:
            ko = datetime.fromisoformat(str(m["matchDateTimeUTC"]).replace("Z", "+00:00"))
            t1, t2 = m["team1"] or {}, m["team2"] or {}
        except (KeyError, TypeError, ValueError):
            continue
        h, a = str(t1.get("teamName") or "").strip(), str(t2.get("teamName") or "").strip()
        if not h or not a or h == a:
            continue
        if ko.tzinfo is None:
            ko = ko.replace(tzinfo=timezone.utc)
        hk, ak = _ol_keys(t1), _ol_keys(t2)
        out.append(Match(ko, h, a, hk | ak, _ol_comp(str(m.get("leagueName") or "")), hk, ak))
    return out


def _season(dt: datetime) -> int:
    """OpenLigaDB-Saison = Startjahr ("2026/2027" -> 2026)."""
    return dt.year if dt.month >= 7 else dt.year - 1


# Ligen mit festem OpenLigaDB-Kuerzel; Darts-Turniere werden aus der Ligenliste gesucht (wechseln staendig)
_OL_FIXED = {"ol/del": "del", "ol/del2": "del2", "soccer/ger.1": "bl1", "soccer/ger.2": "bl2",
             "soccer/ger.dfb_pokal": "dfb", "soccer/uefa.champions": "ucl"}
_OL_DARTS = re.compile(r"^pdc", re.I)
MAX_DARTS_LEAGUES = 40


def _venue_match(home: str, desc: str) -> bool:
    """Steht der Ort des Heimteams in der Beschreibung? "Kölner Haie" ~ "Köln", "Schwenninger" ~ "Schwenningen"."""
    tokens = {_norm(t) for t in re.split(r"[\s,.;:()\-/]+", desc)}
    tokens = {t for t in tokens if len(t) >= 4}
    for word in re.split(r"[\s.\-/]+", home):
        w = _norm(word)
        if len(w) < 5 or w in _GENERIC:
            continue
        stems = {w, w[:-2] if w.endswith("er") else w}
        for t in tokens:
            if any(t == c or (len(c) >= 5 and t.startswith(c)) or (len(t) >= 5 and c.startswith(t)) for c in stems):
                return True
    return False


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

    sem = asyncio.Semaphore(4)
    espn: dict[str, list[Match]] = {}
    ol: dict[str, list[Match]] = {}

    async def get_json(url: str, params: dict | None = None):
        async with sem:
            try:
                resp = await get_safe(session, url, params=params, same_host_only=True, headers=headers,
                                      timeout=aiohttp.ClientTimeout(total=timeout))
                try:
                    if resp.status != 200:
                        _LOGGER.debug("Spielplan %s: HTTP %s", url, resp.status)
                        return None
                    return json.loads(await read_limited(resp, MAX_BYTES))
                finally:
                    resp.release()
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                _LOGGER.debug("Spielplan %s nicht abrufbar: %s", url, err)
                return None

    async def espn_one(path: str, month: str) -> None:
        data = await get_json(API.format(path), {"dates": month, "limit": "500"})
        try:  # unerwartetes Datenformat kostet nur diese Liga, nie den ganzen Lauf
            found = [m for m in parse_scoreboard(data if isinstance(data, dict) else {}) if lo <= m.kickoff <= hi]
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Spielplan ESPN %s: unerwartetes Format (%s)", path, type(err).__name__)
            return
        espn.setdefault(path, []).extend(found)

    async def ol_one(key: str, shortcut: str, season: int) -> None:
        data = await get_json(f"{OL_API}/getmatchdata/{shortcut}/{season}")
        try:
            found = [m for m in parse_openligadb(data) if lo <= m.kickoff <= hi]
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Spielplan OpenLigaDB %s: unerwartetes Format (%s)", shortcut, type(err).__name__)
            return
        ol.setdefault(key, []).extend(found)

    seasons = sorted({_season(lo), _season(hi)})
    jobs = [espn_one(p, m) for p, *_ in LEAGUES if not p.startswith("ol/") for m in _months(lo, hi)]
    jobs += [ol_one(k, sc, y) for k, sc in _OL_FIXED.items() for y in seasons]
    leagues = await get_json(f"{OL_API}/getavailableleagues")
    darts = [lg for lg in (leagues if isinstance(leagues, list) else [])
             if isinstance(lg, dict) and _OL_DARTS.match(str(lg.get("leagueShortcut") or ""))
             and str(lg.get("leagueSeason") or "") in {str(lo.year), str(hi.year), str(hi.year + 1)}]
    jobs += [ol_one("ol/darts", str(lg["leagueShortcut"]), int(lg["leagueSeason"]))
             for lg in darts[:MAX_DARTS_LEAGUES] if re.fullmatch(r"[\w\-]{1,40}", str(lg["leagueShortcut"]))]
    tasks = [asyncio.ensure_future(j) for j in jobs]
    _done, pending = await asyncio.wait(tasks, timeout=TOTAL_TIMEOUT)
    for t in pending:
        t.cancel()
    if pending:
        _LOGGER.warning("Spielpläne: %s von %s Abrufen nach %s s abgebrochen", len(pending), len(tasks), TOTAL_TIMEOUT)
    return merge_fixtures(espn, ol)


def merge_fixtures(espn: dict[str, list[Match]], ol: dict[str, list[Match]]) -> dict[str, list[Match]]:
    """OpenLigaDB vor ESPN (deutsche Namen); doppelte Spiele (zwei Darts-Turnierlisten) nur einmal."""
    result: dict[str, list[Match]] = {}
    for key in set(espn) | set(ol):
        chosen = ol.get(key) or espn.get(key) or []
        seen, uniq = set(), []
        for m in sorted(chosen, key=lambda m: m.kickoff):
            ident = (m.kickoff, _norm(m.home), _norm(m.away))
            if ident not in seen:
                seen.add(ident)
                uniq.append(m)
        if uniq:
            result[key] = uniq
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
        # Nach einem Aufruf: Darts-Session in einzelne Sendungen je Partie zerlegt (sonst None) - der XMLTV-Bau
        # schreibt dann diese Elemente statt des Originals
        self.pieces: list[ET.Element] | None = None
        self._session: list[Match] = []
        self._session_label = ""
        self._sport = ""

    def __call__(self, elem: ET.Element, start: datetime, stop: datetime | None) -> str | None:
        """Gibt den angezeigten Text der Ergaenzung zurueck (oder None)."""
        self.pieces = None
        self._session = []
        self._sport = ""
        titles = elem.findall("title")
        if not titles or not self.fixtures:
            return None
        title = (titles[0].text or "").strip()
        sub_el = elem.find("sub-title")
        sub = (sub_el.text or "").strip() if sub_el is not None else ""
        if not _ANY_LEAGUE.search(f"{title} {sub}"):  # fast alle Programme: sofort weiter
            return None
        hit, reason = self._lookup(title, sub, start, stop, elem.findtext("desc") or "")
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
        add_category(elem, self._sport, titles[0].get("lang") or "de")  # Genre "Eishockey" fuer TV-Apps
        if len(self._session) > 1:
            self.pieces = _split_session(elem, title, start, stop, self._session, self._session_label)
            shown = " · ".join(m.label for m in self._session[:MAX_LISTED])
            if len(self.samples) < 15:
                self.samples.append((title, f"{len(self.pieces)} Sendungen: {shown}"))
            return shown
        shown = new_title or f"{title} | {new_sub}"
        if len(self.samples) < 15:
            self.samples.append((title, shown))
        return shown

    def _lookup(self, title: str, sub: str, start: datetime, stop: datetime | None, desc: str = ""):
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
        for path, label, rx, sport in LEAGUES:
            if not rx.search(hay):
                continue
            if any(srx.search(hay) for srx, sp in _SPORT_WORDS if sp != sport):
                return None, "Highlights/Magazin/andere Sportart"
            matches = self.fixtures.get(path) or []
            if not matches:
                return None, f"kein Spielplan fuer {label}"
            norm = _norm(hay)
            if any(k in norm for m in matches if abs(m.kickoff - start) < timedelta(hours=12) for k in m.keys):
                return None, "Mannschaft steht schon im Titel"
            if sport in SESSION_SPORTS:  # Darts: alle Partien, die waehrend der Sendung beginnen
                end = stop or start + timedelta(hours=4)
                hits = [m for m in matches if start - timedelta(minutes=10) <= m.kickoff <= end - timedelta(minutes=15)]
            else:
                hits = [m for m in matches
                        if start - KICKOFF_BEFORE <= m.kickoff <= start + KICKOFF_AFTER
                        and (stop is None or m.kickoff < stop - timedelta(minutes=30))]
            if not hits:
                return None, f"kein {label}-Spiel zur Sendezeit (Wiederholung?)"
            if len(hits) > 1 and desc and sport not in SESSION_SPORTS:
                # Einzelspiel-Kanaele (Magenta Sport 3-8): "Aus dem Eisstadion am Pulverturm in Straubing" -> Heimteam
                at_home = [m for m in hits if _venue_match(m.home, desc)]
                if len(at_home) == 1:
                    hits = at_home
            self._sport = SPORT_DE.get(sport, "")
            if len(hits) == 1:
                live = "Live: " if _LIVE_RE.search(title) else ""
                comp = (hits[0].comp or label) if sport in SESSION_SPORTS else label  # "PDC Darts WM" statt "Darts"
                return (f"{live}{hits[0].label} – {comp}", (title if not sub else "")), None
            self._sport = SPORT_DE.get(sport, "")
            listed = " · ".join(m.label for m in hits[:MAX_LISTED]) + (" …" if len(hits) > MAX_LISTED else "")
            if sport in SESSION_SPORTS:  # Darts: jede Partie eine eigene Sendung (Paarung im Titel)
                self._session = sorted(hits, key=lambda m: m.kickoff)
                self._session_label = label
            return ("", listed), None
        return None, ""


def _xmltv_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def _split_session(elem: ET.Element, title: str, start: datetime, stop: datetime | None,
                   hits: list[Match], label: str) -> list[ET.Element]:
    """Darts-Session (19:00-23:00, 4 Partien) -> Vorlauf bis zur ersten Partie + je Partie eine Sendung bis zur
    naechsten. Viele TV-Apps zeigen nur den Titel - so steht die Paarung dort, wo man sie sieht."""
    end = stop or start + timedelta(hours=4)
    live = "Live: " if _LIVE_RE.search(title) else ""
    out: list[ET.Element] = []
    first = max(hits[0].kickoff, start)
    if first - start >= timedelta(minutes=10):  # Vorbericht behaelt Originaltitel (+ Paarungen im Untertitel)
        pre = _copy(elem)
        pre.set("stop", _xmltv_ts(first))
        out.append(pre)
    for i, m in enumerate(hits):
        p_start = max(m.kickoff, start)
        p_stop = min(hits[i + 1].kickoff, end) if i + 1 < len(hits) else end
        if p_stop <= p_start:
            continue
        piece = _copy(elem)
        piece.set("start", _xmltv_ts(p_start))
        piece.set("stop", _xmltv_ts(p_stop))
        for t in piece.findall("title"):
            t.text = f"{live}{m.label} – {m.comp or label}"
        sub_el = piece.find("sub-title")
        if sub_el is None:
            sub_el = ET.Element("sub-title")
            titles = piece.findall("title")
            if titles and titles[0].get("lang"):
                sub_el.set("lang", titles[0].get("lang"))
            piece.insert(list(piece).index(titles[-1]) + 1 if titles else 0, sub_el)
        sub_el.text = f"{title} · Partie {i + 1}/{len(hits)}"
        out.append(piece)
    return out or [elem]


def _copy(elem: ET.Element) -> ET.Element:
    new = ET.Element(elem.tag, dict(elem.attrib))
    for child in elem:
        c = ET.SubElement(new, child.tag, dict(child.attrib))
        c.text = child.text
        for sub in child:  # z. B. <credits><actor/>
            c.append(sub)
    return new
