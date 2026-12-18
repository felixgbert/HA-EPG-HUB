"""Bekannte freie XMLTV-Quellen je Land/Dienst - fuer die Empfehlung "Welche Quelle fehlt?".

Stand 18.12.2026: Dateilisten von iptv-epg.org, epgshare01.online, epg.pw und i.mjh.nz. Die vorderen Eintraege in _BEST
wurden gegen eine echte Kanalliste (57.000 Kanaele) mit dem Matcher getestet und nach Zusatztreffern sortiert;
weitere Eintraege sind ungetestete Ergaenzungen derselben Anbieter.
Externe URLs koennen sich aendern; das Panel bietet sie nur als Vorschlag an.
"""
from __future__ import annotations

import re

_IPTV_EPG = "https://iptv-epg.org/files/epg-{}.xml.gz"
_EPGSHARE = "https://epgshare01.online/epgshare01/epg_ripper_{}.xml.gz"

_MJH = "https://i.mjh.nz/{}.xml.gz"  # Matt Huisman: FAST-Dienste (Samsung TV Plus, Roku, Plex, Pluto), DStv
_EPGPW = "https://epg.pw/xmltv/epg_{}.xml.gz"
# Getestet (Treffer bei bisher EPG-losen Kanaelen): bevorzugte Reihenfolge je Land/Gruppe
_BEST = {
    "us": [_EPGSHARE.format("US_LOCALS1"), _MJH.format("Roku/all"), _MJH.format("Plex/us"),
           _MJH.format("SamsungTVPlus/us"), _MJH.format("PlutoTV/us")],
    "mx": [_IPTV_EPG.format("mx"), _MJH.format("PlutoTV/mx"), _EPGSHARE.format("MX1")],
    "latam": [_IPTV_EPG.format("mx"), _EPGSHARE.format("UY1"), _IPTV_EPG.format("co"), _IPTV_EPG.format("ar")],
    "ar": [_EPGSHARE.format("AE1"), _EPGSHARE.format("SA2"), _IPTV_EPG.format("eg")],
    "al": [_EPGSHARE.format("AL1"), _IPTV_EPG.format("al")],
    "fr": [_IPTV_EPG.format("fr"), _EPGSHARE.format("FR1"), _MJH.format("SamsungTVPlus/fr")],
    "in": [_EPGSHARE.format("IN1"), _EPGSHARE.format("IN4"), _MJH.format("SamsungTVPlus/in")],
    "asia": [_EPGSHARE.format("IN1"), _EPGSHARE.format("IN4"), _EPGSHARE.format("PH2"), _EPGSHARE.format("ID1"),
             _EPGPW.format("MY")],
    "ph": [_EPGSHARE.format("PH2"), _EPGPW.format("PH")], "id": [_EPGSHARE.format("ID1")],
    "rs": [_EPGSHARE.format("RS1"), _EPGSHARE.format("BA1"), _IPTV_EPG.format("rs")],
    "ex": [_EPGSHARE.format("RS1"), _EPGSHARE.format("BA1"), _EPGSHARE.format("HR1")],
    "me": [_EPGSHARE.format("RS1"), _EPGSHARE.format("BA1")], "ba": [_EPGSHARE.format("BA1")],
    "hr": [_EPGSHARE.format("HR1")], "cz": [_EPGSHARE.format("CZ1"), _EPGSHARE.format("SK1")],
    "afr": [_EPGSHARE.format("KE1"), _MJH.format("DStv/za"), _EPGSHARE.format("NG1")],
    "za": [_MJH.format("DStv/za"), _EPGSHARE.format("ZA1")],
    "ca": [_IPTV_EPG.format("ca"), _EPGSHARE.format("CA2"), _MJH.format("SamsungTVPlus/ca")],
    "br": [_IPTV_EPG.format("br"), _EPGSHARE.format("BR2")], "pt": [_EPGSHARE.format("PT1"), _IPTV_EPG.format("pt")],
    "gr": [_EPGSHARE.format("GR1"), _IPTV_EPG.format("gr")], "be": [_EPGSHARE.format("BE2"), _IPTV_EPG.format("be")],
    "nl": [_EPGSHARE.format("NL1"), _IPTV_EPG.format("nl")],
    "tr": [_EPGSHARE.format("TR3"), _EPGSHARE.format("TR1"), _IPTV_EPG.format("tr")],
    "au": [_EPGSHARE.format("AU1"), _IPTV_EPG.format("au")], "ru": [_EPGPW.format("RU"), _IPTV_EPG.format("ru")],
    "ro": [_EPGSHARE.format("RO1")], "bg": [_IPTV_EPG.format("bg"), _EPGSHARE.format("BG1")],
    "vn": [_EPGPW.format("VN"), _EPGSHARE.format("VN1")], "hk": [_EPGPW.format("HK"), _EPGSHARE.format("HK1")],
    "kr": [_EPGSHARE.format("KR1")], "jp": [_EPGPW.format("JP")], "my": [_EPGPW.format("MY")],
    "de": [_EPGSHARE.format("DE1"), _MJH.format("SamsungTVPlus/de"), _MJH.format("PlutoTV/de")],
    "at": [_EPGSHARE.format("AT1"), _MJH.format("SamsungTVPlus/de")],
}
# Laendercodes, fuer die iptv-epg.org eine Datei anbietet (ISO; "gb" statt "uk")
_IPTV_EPG_CODES = frozenset(
    "al am ar at au ba be bg bo br bs by ca ch cl co cr cw cz de dk do ec eg es fi fr gb ge gh gr gt hk hn hr hu "
    "id il in is it jm lt lu lv me mk mt mx my ni nl no nz pa pe pl pt py ro rs ru sa se sg sv th tr tt tw ua ug "
    "us uy ve vn za".split()
)
# epgshare01: Dateikennung je Land (ohne Endung)
_EPGSHARE_FILES = {
    "ae": ["AE1"], "al": ["AL1"], "at": ["AT1"], "au": ["AU1"], "ba": ["BA1"], "be": ["BE2"], "bg": ["BG1"],
    "br": ["BR2"], "ca": ["CA2"], "ch": ["CH1"], "cl": ["CL1"], "co": ["CO1"], "cr": ["CR1"], "cy": ["CY1"],
    "cz": ["CZ1"], "de": ["DE1"], "dk": ["DK1"], "do": ["DO1"], "ec": ["EC1"], "es": ["ES1"], "fi": ["FI1"],
    "fr": ["FR1"], "gr": ["GR1"], "hk": ["HK1"], "hr": ["HR1"], "hu": ["HU1"], "id": ["ID1"], "ie": ["IE1"],
    "il": ["IL1"], "in": ["IN1", "IN4"], "it": ["IT1"], "jm": ["JM1"], "jp": ["JP1"], "ke": ["KE1"], "kr": ["KR1"],
    "kz": ["KZ1"], "lt": ["LT1"], "lu": ["LU1"], "lv": ["LV1"], "mt": ["MT1"], "mx": ["MX1"], "my": ["MY1"],
    "ng": ["NG1"], "nl": ["NL1"], "no": ["NO1"], "nz": ["NZ1"], "pa": ["PA1"], "pe": ["PE1"], "ph": ["PH2"],
    "pl": ["PL1"], "pt": ["PT1"], "ro": ["RO1"], "rs": ["RS1"], "sa": ["SA2"], "se": ["SE1"], "sg": ["SG1"],
    "sk": ["SK1"], "sv": ["SV1"], "th": ["TH1"], "tr": ["TR1"], "ua": ["UA1"], "uk": ["UK1"], "us": ["US2"],
    "uy": ["UY1"], "vn": ["VN1"], "za": ["ZA1"],
}
# Sammel-Kuerzel der Anbieter -> passende Laender ("AR|" = arabisch, "EX-YU" = Balkan, "AFR" = Afrika)
_GROUPS = {
    "ar": ["ae", "sa", "eg"], "ex": ["rs", "hr", "ba"], "afr": ["za", "ng", "ke"], "latam": ["mx", "co", "cl"],
    "asia": ["in", "ph", "th"], "kw": ["ae"], "qa": ["ae"], "iq": ["ae"], "jo": ["ae"], "lb": ["ae"],
    "ma": ["ae"], "dz": ["ae"], "tn": ["ae"], "sy": ["ae"],
}
NAMES = {
    "de": "Deutschland", "at": "Österreich", "ch": "Schweiz", "uk": "Großbritannien", "us": "USA",
    "fr": "Frankreich", "it": "Italien", "es": "Spanien", "pt": "Portugal", "nl": "Niederlande", "be": "Belgien",
    "pl": "Polen", "tr": "Türkei", "ru": "Russland", "ua": "Ukraine", "se": "Schweden", "no": "Norwegen",
    "dk": "Dänemark", "fi": "Finnland", "gr": "Griechenland", "ro": "Rumänien", "hu": "Ungarn",
    "cz": "Tschechien", "sk": "Slowakei", "hr": "Kroatien", "rs": "Serbien", "si": "Slowenien",
    "ba": "Bosnien", "bg": "Bulgarien", "al": "Albanien", "mk": "Nordmazedonien", "me": "Montenegro",
    "ex": "Ex-Jugoslawien", "ar": "Arabisch", "ae": "VAE", "sa": "Saudi-Arabien", "eg": "Ägypten",
    "ma": "Marokko", "iq": "Irak", "ir": "Iran", "af": "Afghanistan", "pk": "Pakistan", "in": "Indien",
    "bd": "Bangladesch", "ph": "Philippinen", "th": "Thailand", "vn": "Vietnam", "id": "Indonesien",
    "my": "Malaysia", "sg": "Singapur", "cn": "China", "hk": "Hongkong", "tw": "Taiwan", "jp": "Japan",
    "kr": "Südkorea", "za": "Südafrika", "ng": "Nigeria", "ke": "Kenia", "afr": "Afrika", "ca": "Kanada",
    "au": "Australien", "nz": "Neuseeland", "br": "Brasilien", "mx": "Mexiko", "latam": "Lateinamerika",
    "co": "Kolumbien", "pe": "Peru", "cl": "Chile", "ve": "Venezuela", "ie": "Irland", "il": "Israel",
    "ku": "Kurdisch", "asia": "Asien", "lt": "Litauen", "lv": "Lettland", "ee": "Estland", "lu": "Luxemburg",
    "is": "Island", "am": "Armenien", "ge": "Georgien", "az": "Aserbaidschan", "kz": "Kasachstan",
    "by": "Belarus", "mt": "Malta", "cy": "Zypern",
}
# Dienste/Kategorien mit eigener Quelle: (Schluessel, Anzeige, Regex auf Kategorie+Name, Land oder None, URLs)
SERVICES = [
    ("us_locals", "US-Lokalsender (NBC, CBS, ABC, FOX, CW)",
     re.compile(r"\b(?:nbc|cbs|abc|fox|cw|pbs|locals?|city)\b"), "us", [_EPGSHARE.format("US_LOCALS1")]),
    ("us_sports", "US-Sport (ESPN, NFL, NBA, NCAA …)",
     re.compile(r"\b(?:espn|nfl|nba|nhl|mlb|ncaa|march madness|sec network|big ten)\b"), "us",
     [_EPGSHARE.format("US_SPORTS1")]),
    ("fast_us", "US-FAST-Sender (Prime, Roku, Tubi, AT&T, Pluto, Samsung)",
     re.compile(r"\b(?:roku|rk|tubi|pluto|samsung|prime|at&t|xumo|freevee|fast)\b"), "us",
     [_MJH.format("Roku/all"), _MJH.format("Plex/us"), _MJH.format("SamsungTVPlus/us"), _MJH.format("PlutoTV/us")]),
    ("fast_de", "FAST-Sender DE/AT (Joyn, Prime, Samsung, Pluto)", re.compile(r"\b(?:joyn|samsung|pluto)\b"), None,
     [_MJH.format("SamsungTVPlus/de"), _MJH.format("PlutoTV/de")]),
    ("plex", "Plex", re.compile(r"\bplex\b"), None, [_MJH.format("Plex/us"), _EPGSHARE.format("PLEX1")]),
    ("rakuten", "Rakuten TV", re.compile(r"\brakuten\b"), None, [_EPGSHARE.format("RAKUTEN1")]),
    ("peacock", "Peacock", re.compile(r"\bpeacock\b"), None, [_EPGSHARE.format("PEACOCK1")]),
    ("distro", "DistroTV", re.compile(r"\bdistro\s?tv\b"), None, [_EPGSHARE.format("DISTROTV1")]),
    ("bein", "beIN Sports", re.compile(r"\bbein\b"), None, [_EPGSHARE.format("BEIN1")]),
    ("directv", "DirecTV Sports", re.compile(r"\bdirectv\b"), None, [_EPGSHARE.format("DIRECTVSPORTS1")]),
]


def country_name(cc: str) -> str:
    return NAMES.get(cc, cc.upper())


def country_urls(cc: str) -> list[str]:
    """Vorschlaege fuer ein Land (bzw. Sammel-Kuerzel); leer, wenn keine freie Quelle bekannt ist."""
    urls: list[str] = list(_BEST.get(cc, []))
    for code in _GROUPS.get(cc, [cc]):
        iso = "gb" if code == "uk" else code
        if iso in _IPTV_EPG_CODES:
            urls.append(_IPTV_EPG.format(iso))
        urls += [_EPGSHARE.format(f) for f in _EPGSHARE_FILES.get(code, [])]
    return list(dict.fromkeys(urls))


def id_suffixes(cc: str) -> set[str]:
    """Kanal-ID-Endungen, an denen man Quellen-Kanaele dieses Landes erkennt ("RTL.de")."""
    codes = set(_GROUPS.get(cc, [cc])) | {cc}
    if "uk" in codes:
        codes.add("gb")
    return codes
