"""Lieblings-Wettbewerbe: welcher Anbieter zeigt sie gerade? (keine Home-Assistant-Imports)

Statt einer Rechte-Tabelle, die jede Saison veraltet, schaut das Tool ins fertige EPG: Nach jedem Lauf werden die
Sendungen aller Playlist-Sender nach Wettbewerben durchsucht ("LaLiga: Barcelona - Real Madrid" auf DAZN 1).
Wer einen Wettbewerb in den naechsten Tagen live zeigt, hat die Rechte. Daraus entsteht die Reihenfolge der
Sportsender: zuerst die Anbieter-Familie (DAZN 1, DAZN 2 ...) mit dem liebsten Wettbewerb, dann die naechste.
Nur wenn das EPG zu einem Wettbewerb nichts findet (Sommerpause, Quelle ohne Sport-Titel), greift die kleine
Rechte-Liste unten als Notloesung.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from .scan import ChannelFilter, Utf8Reader, scan_programmes, sub_title_of, tag_times, title_of
from .sports import LEAGUES, SPORT_DE, _SKIP_RE, _SPORT_WORDS
from .xmltv import open_xml, parse_time

# (Schluessel, Anzeigename, Erkennung im Titel, Sportart) - Ligen aus sports.py, dazu Wettbewerbe ohne Spielplan
_EXTRA = [
    ("x/f1", "Formel 1", r"\bformel ?1\b|\bformula ?1\b|\bf1\b(?!\s*(?:academy|tv|news))", "Motorsport"),
    ("x/motogp", "MotoGP", r"\bmoto ?gp\b", "Motorsport"),
    ("x/tennis", "Tennis", r"\btennis\b|\batp\b|\bwta\b|wimbledon|roland garros|australian open|\bus open\b",
     "Tennis"),
    ("x/ufc", "UFC", r"\bufc\b", "Kampfsport"),
    ("x/boxing", "Boxen", r"\bbox(?:en|ing|kampf)\b|fight night", "Kampfsport"),
    ("x/handball", "Handball", r"\bhandball\b|\bhbl\b|\behf\b", "Handball"),
    ("x/wintersport", "Wintersport", r"ski ?alpin|biathlon|skispringen|langlauf|ski jumping|alpine ski|"
                                     r"nordische kombination|rodeln|bobsport", "Wintersport"),
    ("x/golf", "Golf", r"\bgolf\b|\bpga\b|ryder cup|\bdp world tour\b", "Golf"),
    ("x/cycling", "Radsport", r"radsport|tour de france|giro d.italia|vuelta|\bcycling\b", "Radsport"),
    ("x/wwe", "Wrestling", r"\bwwe\b|\baew\b|wrestling", "Wrestling"),
]
COMPETITIONS: list[tuple[str, str, re.Pattern, str]] = [
    (key, name, rx, SPORT_DE.get(sport, sport)) for key, name, rx, sport in LEAGUES
] + [(key, name, re.compile(rx, re.I), sport) for key, name, rx, sport in _EXTRA]
NAMES = {key: name for key, name, _, _ in COMPETITIONS}
_LEAGUE_SPORT = {key: sport for key, _, _, sport in LEAGUES}  # englische Sportart (wie _SPORT_WORDS)
_ANY = re.compile("|".join(f"(?:{rx.pattern})" for _, _, rx, _ in COMPETITIONS), re.I)
MIN_LENGTH = timedelta(minutes=50)  # kuerzer: Nachrichten, Magazine, Vorberichte
MAX_FAVORITES = 20

# Anbieter-Familie aus dem Vergleichsschluessel des Senders (sonst das erste Wort): "dazn 1" und "dazn 2" -> DAZN
_FAMILIES: list[tuple[re.Pattern, str]] = [(re.compile(p), f) for p, f in [
    (r"my team tv", "MyTeamTV"), (r"^sport ?1\b", "SPORT1"), (r"^sky ?go\b|^sky\b", "Sky"), (r"^dazn", "DAZN"),
    (r"^magenta|^ms (sport|golf)", "MagentaSport"), (r"^more than sports", "More Than Sports"),
    (r"^(eurosport ?\d*|discovery|tnt sports?|bt sports?)\b", "Eurosport / TNT Sports"),
    (r"^(amazon|prime)\b", "Prime Video"), (r"^(rtl|nitro)\b", "RTL"), (r"^(prosieben|pro 7|ran)\b", "ProSieben"),
    (r"^(das erste|ard|zdf|sportschau|tagesschau)\b|^one$", "ARD/ZDF"), (r"^dyn\b", "Dyn"),
    (r"^sportdigital", "sportdigital"), (r"^servus", "ServusTV"), (r"^orf", "ORF"), (r"^(srf|rts|rsi)\b", "SRG"),
    (r"^blue\b", "blue Sport"), (r"^teleclub", "Teleclub"), (r"^my ?sports", "MySports"),
    (r"^premier sports?", "Premier Sports"), (r"^viaplay", "Viaplay"), (r"^bbc|^cbbc", "BBC"), (r"^itv", "ITV"),
    (r"^espn|^sec network|^acc network", "ESPN"), (r"^(fox|fs ?[12])\b", "FOX"), (r"^cbs", "CBS"),
    (r"^(nbc|peacock)", "NBC"), (r"^bein", "beIN"), (r"^(movistar|m ?(plus|laliga|liga|l?campeones|deportes|vamos|golf))\b|^(vamos|ellas)\b", "Movistar"),
    (r"^la ?liga", "LaLiga TV"), (r"^(gt )?msg\b", "MSG"), (r"^(gt )?yes network", "YES Network"), (r"^canal ?(plus)?\b", "Canal+"), (r"^rai\b", "Rai"), (r"^tsn", "TSN"),
    (r"^sportsnet", "Sportsnet"), (r"^ziggo", "Ziggo"), (r"^sport ?tv\b", "Sport TV"),
]]

# Notloesung, wenn das EPG zu einem Wettbewerb nichts liefert (Stand Saison 2026/27; das EPG hat immer Vorrang)
FALLBACK: dict[str, dict[str, list[str]]] = {
    "de": {
        "soccer/esp.1": ["DAZN"], "soccer/ita.1": ["DAZN"], "soccer/ger.1": ["Sky", "DAZN"],
        "soccer/ger.2": ["Sky"], "soccer/eng.1": ["Sky"], "soccer/ger.dfb_pokal": ["Sky", "ARD/ZDF"],
        "soccer/uefa.champions": ["DAZN", "Prime Video"], "soccer/uefa.europa": ["RTL"],
        "soccer/uefa.europa.conf": ["RTL"], "football/nfl": ["DAZN", "RTL"], "x/f1": ["Sky"],
        "ol/darts": ["DAZN", "SPORT1"], "ol/del": ["MagentaSport"], "x/handball": ["Dyn"],
    },
    "at": {"soccer/aut.1": ["Sky"], "soccer/ger.1": ["Sky", "DAZN"], "soccer/uefa.champions": ["Sky"]},
    "ch": {"soccer/uefa.champions": ["blue Sport"]},
}


def family(text: str) -> str:
    """Anbieter-Familie eines Senders (Vergleichsschluessel): "sky sport bundesliga 1" -> "Sky"."""
    for rx, name in _FAMILIES:
        if rx.search(text):
            return name
    first = text.split()[0] if text.split() else ""
    return first.upper() if len(first) <= 4 else first.capitalize()


def competition(text: str) -> str | None:
    """Wettbewerb, den ein Sendungstitel nennt (der spezifischste zuerst, z. B. "2. Bundesliga" vor "Bundesliga")."""
    if not _ANY.search(text) or _SKIP_RE.search(text):
        return None
    for key, _name, rx, _sport in COMPETITIONS:
        if not rx.search(text):
            continue
        sport = _LEAGUE_SPORT.get(key)  # "Handball-Bundesliga" ist nicht die Fussball-Bundesliga
        if sport and any(srx.search(text) for srx, sp in _SPORT_WORDS if sp != sport):
            continue
        return key
    return None


class _All(set):
    def __contains__(self, item: object) -> bool:  # jede Kanal-ID ist gesucht
        return True


def scan_epg(path: str, now: datetime, days: int = 8) -> dict[str, dict[str, int]]:
    """EPG-Kanal-ID (klein) -> {Wettbewerb: Anzahl Uebertragungen} fuer Sendungen der naechsten Tage.
    Wiederholungen (<previously-shown>) und kurze Sendungen zaehlen nicht."""
    lo, hi = now - timedelta(hours=6), now + timedelta(days=days)
    out: dict[str, dict[str, int]] = {}
    with open_xml(path) as raw:
        for cid, tag, block in scan_programmes(Utf8Reader(raw), ChannelFilter(_All())):
            if b"<previously-shown" in block:
                continue
            start_b, stop_b = tag_times(tag)
            start, stop = parse_time(start_b.decode() if start_b else None), \
                parse_time(stop_b.decode() if stop_b else None)
            if start is None or not lo <= start <= hi or (stop is not None and stop - start < MIN_LENGTH):
                continue
            title = title_of(block)
            if not title:
                continue
            key = competition(f"{title} {sub_title_of(block)}")
            if key:
                per = out.setdefault(cid, {})
                per[key] = per.get(key, 0) + 1
    return out


def _bucket(n: int, best: int) -> int:
    """Grob statt genau: ein falsch erkanntes Spiel soll keine Familie nach vorne schieben."""
    if n <= 0 or best <= 0:
        return 0
    share = n / best
    return 3 if share >= 0.5 else 2 if share >= 0.2 else 1 if n >= 2 else 0


def rank(favorites: list[str], channels: list[dict[str, Any]], counts: dict[str, dict[str, int]],
         cc: str) -> tuple[dict[str, tuple], dict[str, Any], list[str]]:
    """Sortierschluessel je Sender und ein Bericht fuer das Panel.

    channels: [{"key", "text" (Vergleichsschluessel), "epg"}] - die Sportsender eines Landes.
    -> ({Sender-Schluessel: Sortierschluessel}, {Wettbewerb: [(Familie, Anzahl, "epg"|"liste"), ...]},
        [Familien mit Treffern, beste zuerst])
    Sortierung: Familien nach dem liebsten Wettbewerb, den sie zeigen, dann nach dem naechsten ...;
    in der Familie Sender mit Uebertragungen zuerst. Familien ohne Treffer behalten ihre Reihenfolge (hinten)."""
    if not favorites or not channels:
        return {}, {}, []
    fam_of = {c["key"]: family(c["text"]) for c in channels}
    fam_n: dict[str, list[int]] = {}
    chan_n: dict[str, list[int]] = {}
    for c in channels:
        per = counts.get(str(c.get("epg") or "").lower()) or {}
        chan_n[c["key"]] = [per.get(f, 0) for f in favorites]
    seen: set[tuple[str, str]] = set()
    for c in channels:  # gleicher EPG-Kanal in einer Familie nur einmal zaehlen
        fam, epg = fam_of[c["key"]], str(c.get("epg") or "").lower() or c["key"]
        tot = fam_n.setdefault(fam, [0] * len(favorites))
        if (fam, epg) in seen:
            continue
        seen.add((fam, epg))
        for i, n in enumerate(chan_n[c["key"]]):
            tot[i] += n
    report: dict[str, list[tuple[str, int, str]]] = {}
    fam_b: dict[str, list[int]] = {f: [0] * len(favorites) for f in fam_n}
    fallback = FALLBACK.get(cc, {})
    for i, comp in enumerate(favorites):
        best = max((v[i] for v in fam_n.values()), default=0)
        if best > 0:
            for f, v in fam_n.items():
                fam_b[f][i] = _bucket(v[i], best)
            report[comp] = sorted(((f, v[i], "epg") for f, v in fam_n.items() if fam_b[f][i]), key=lambda x: -x[1])
        else:  # nichts im EPG: Rechte-Liste (nur Familien, die es in der Playlist gibt)
            names = [f for f in fallback.get(comp, []) if f in fam_n]
            for pos, f in enumerate(names):
                fam_b[f][i] = 2 - min(pos, 1)
            report[comp] = [(f, 0, "liste") for f in names]
    def fam_key(fam: str) -> tuple:
        weighted = sum(n * (len(favorites) - i) for i, n in enumerate(fam_n.get(fam, [])))
        return (*[-b for b in fam_b[fam]], -weighted, fam)

    order = sorted((f for f in fam_b if any(fam_b[f])), key=fam_key)
    keys: dict[str, tuple] = {}
    for c in channels:
        fam = fam_of[c["key"]]
        if fam not in order:
            keys[c["key"]] = (1,)  # ohne Treffer: hinten, in der bisherigen Reihenfolge
            continue
        # in der Familie: Sender mit Uebertragungen vor den anderen ("Sky Sport News" hinter "Sky Sport Bundesliga"),
        # sonst die gewohnte Reihenfolge (DAZN 1 vor DAZN 2)
        keys[c["key"]] = (0, *fam_key(fam), 0 if any(chan_n[c["key"]]) else 1)
    return keys, {k: [list(x) for x in v] for k, v in report.items()}, order

