"""Bekannte freie XMLTV-Quellen je Land/Dienst - fuer die Empfehlung "Welche Quelle fehlt?".

Stand 18.12.2026: rund 320 Dateien von 30 Anbietern (iptv-epg.org, epgshare01, epg.pw, i.mjh.nz, free-epg.de,
EPGTalk, xmltvfr.fr, iptvx.one sowie Community-Projekten auf GitHub fuer einzelne Anbieter wie Zattoo, OSN,
Shahid, beIN, YuppTV, JioTV ...). Alle Eintraege in _BEST und SERVICES wurden gegen eine echte Kanalliste
(57.000 Kanaele, davon 17.000 ohne EPG) mit dem Matcher getestet, mit check_xmltv geprueft und nach
Zusatztreffern sortiert. Bewusst nicht aufgenommen: Programm-Dumps anderer IPTV-Anbieter (instabil, unklare
Herkunft) und Dateien, die generische Namen falsch zuordnen.
Externe URLs koennen sich aendern; das Panel bietet sie nur als Vorschlag an.
"""
from __future__ import annotations

import re

_IPTV_EPG = "https://iptv-epg.org/files/epg-{}.xml.gz"
_EPGSHARE = "https://epgshare01.online/epgshare01/epg_ripper_{}.xml.gz"

_MJH = "https://i.mjh.nz/{}.xml.gz"  # Matt Huisman: FAST-Dienste (Samsung TV Plus, Roku, Plex, Pluto), DStv
_EPGPW = "https://epg.pw/xmltv/epg_{}.xml.gz"
_FREE_EPG = "https://free-epg.de/api/epg/{}.xml.gz"  # je Land, wird bei Bedarf erzeugt (anfangs ggf. HTTP 503)
_EPGTALK = "https://epgtalk.com/{}.xml.gz"  # US/UK/Latino, FAST (Pluto, Samsung, Plex, Tubi)
_GH = "https://raw.githubusercontent.com/"
_ZATTOO = _GH + "Fellfresse/Zattoo-EPG/master/zattoo_{}_epg.xml.gz"  # Zattoo DE/AT/CH, 14 Tage
_IN_EPG = _GH + "jasonramg/iptv-epg/main/epg/{}.xml.gz"  # Indien: YuppTV, JioTV, Airtel, Tata Play, Dish TV
_MENA = _GH + "Saudi23723/Unified-MENA-EPG/main/{}.xml"  # Arabisch: beIN, Thmanyah, STARZPLAY, Alwan ...
_AMWAJ = _GH + "m3bdelaziz-netizen/amwaj-epg/main/{}.xml"  # OSN, Shahid/MBC, beIN
_MUQ = "https://muq-org.github.io/tv-epg/{}.xml"  # Sky Deutschland, DAZN Deutschland, Blue/Sunrise (CH)
_DEARBULUT = "https://dearbulut.github.io/iptv/epg/{}.xml.gz"
_XMLTVFR = "https://xmltvfr.fr/xmltv/xmltv.xml.gz"  # Frankreich inkl. Canal+ Afrique, Eurosport, Outre-mer
_AFRICA = _GH + "afriafri/tv-epg/main/epg.xml.gz"  # Canal+ Afrique, DStv West, US-Lokalsender
_EXYU = _GH + "mite71-dot/exyu-epg/epg/epg.xml.gz"  # Ex-YU, Mazedonien, Albanien
_IPTVX = "https://iptvx.one/epg/epg.xml.gz"  # Russland, Ukraine, Osteuropa
_RIVERPSO = _GH + "riverpso/epg/main/epg.xml.gz"  # PT/UK/US/ES/BR/FR/IT/CA
_M3UPT = _GH + "LITUATUI/M3UPT/main/EPG/epg-m3upt.xml.gz"  # Portugal (MEO, NOS, Vodafone)
_SIGICRO = _GH + "sigicro/epg/main/guide.xml.gz"  # MAXtv, Telemach, m:tel, MTS
_BEIN_MENA = _GH + "al7omed/bein-epg/main/docs/guide.xml"
# Getestet (Treffer bei bisher EPG-losen Kanaelen): bevorzugte Reihenfolge je Land/Gruppe
_BEST = {
    "us": [_EPGSHARE.format("US_LOCALS1"), _MJH.format("Roku/all"), _MJH.format("Plex/us"),
           _EPGTALK.format("FreeTV_guide"), _MJH.format("SamsungTVPlus/us"), _MJH.format("PlutoTV/us"), _RIVERPSO,
           _EPGTALK.format("US_guide")],
    "mx": [_DEARBULUT.format("mx"), _EPGTALK.format("Latino_guide"), _IPTV_EPG.format("mx"), _MJH.format("PlutoTV/mx"),
           _EPGSHARE.format("MX1")],
    "latam": [_EPGTALK.format("Latino_guide"), _DEARBULUT.format("mx"), _IPTV_EPG.format("mx"),
              _EPGSHARE.format("UY1"), _FREE_EPG.format("ec"), _FREE_EPG.format("hn"), _IPTV_EPG.format("co"),
              _IPTV_EPG.format("ar")],
    "ar": [_MENA.format("unified_mena_epg"), _AMWAJ.format("shahid.mbc.net"), _EPGSHARE.format("AE1"),
           _AMWAJ.format("osn.com"), _EPGSHARE.format("SA2"), _IPTV_EPG.format("eg")],
    "al": [_EPGSHARE.format("AL1"), _EXYU, _IPTV_EPG.format("al")],
    "fr": [_IPTV_EPG.format("fr"), _XMLTVFR, _EPGSHARE.format("FR1"), _MJH.format("SamsungTVPlus/fr")],
    "in": [_EPGSHARE.format("IN1"), _IN_EPG.format("yupptv"), _EPGSHARE.format("IN4"), _IN_EPG.format("jiotv"),
           _IN_EPG.format("airtel"), _MJH.format("SamsungTVPlus/in")],
    "asia": [_EPGSHARE.format("IN1"), _IN_EPG.format("yupptv"), _EPGSHARE.format("IN4"), _IN_EPG.format("jiotv"),
             _EPGSHARE.format("PH2"), _EPGSHARE.format("ID1"), _IN_EPG.format("airtel"), _EPGPW.format("MY")],
    "ph": [_EPGSHARE.format("PH2"), _EPGPW.format("PH")], "id": [_EPGSHARE.format("ID1")],
    "rs": [_EPGSHARE.format("RS1"), _EXYU, _EPGSHARE.format("BA1"), _IPTV_EPG.format("rs")],
    "ex": [_EPGSHARE.format("RS1"), _EXYU, _EPGSHARE.format("BA1"), _EPGSHARE.format("HR1"), _SIGICRO],
    "me": [_EXYU, _FREE_EPG.format("me"), _EPGSHARE.format("RS1"), _EPGSHARE.format("BA1")],
    "ba": [_EPGSHARE.format("BA1"), _EXYU, _SIGICRO], "mk": [_EXYU, _FREE_EPG.format("mk")],
    "hr": [_EPGSHARE.format("HR1"), _EXYU, _SIGICRO],
    "cz": [_EPGSHARE.format("CZ1"), _EPGSHARE.format("SK1"), _FREE_EPG.format("cz")],
    "afr": [_AFRICA, _XMLTVFR, _EPGSHARE.format("KE1"), _MJH.format("DStv/za"), _EPGSHARE.format("NG1")],
    "za": [_MJH.format("DStv/za"), _EPGSHARE.format("ZA1"), _AFRICA],
    "ca": [_IPTV_EPG.format("ca"), _EPGSHARE.format("CA2"), _RIVERPSO, _MJH.format("SamsungTVPlus/ca")],
    "br": [_IPTV_EPG.format("br"), _EPGSHARE.format("BR2"), _RIVERPSO],
    "pt": [_EPGSHARE.format("PT1"), _IPTV_EPG.format("pt"), _M3UPT],
    "gr": [_EPGSHARE.format("GR1"), _IPTV_EPG.format("gr")], "be": [_EPGSHARE.format("BE2"), _IPTV_EPG.format("be")],
    "nl": [_EPGSHARE.format("NL1"), _IPTV_EPG.format("nl")],
    "tr": [_EPGSHARE.format("TR3"), _EPGSHARE.format("TR1"), _IPTV_EPG.format("tr")],
    "au": [_EPGSHARE.format("AU1"), _IPTV_EPG.format("au")],
    "ru": [_EPGPW.format("RU"), _IPTVX, _IPTV_EPG.format("ru")], "ua": [_EPGSHARE.format("UA1"), _IPTVX],
    "kz": [_IPTVX], "by": [_IPTVX],
    "pl": [_EPGSHARE.format("PL1"), _FREE_EPG.format("pl"), _IPTVX],
    "es": [_EPGSHARE.format("ES1"), _FREE_EPG.format("es"), _IPTV_EPG.format("es")],
    "uk": [_EPGSHARE.format("UK1"), _FREE_EPG.format("gb"), _EPGTALK.format("UK_guide"), _MJH.format("PlutoTV/gb"),
           _MJH.format("SamsungTVPlus/gb")],
    "nz": [_EPGSHARE.format("NZ1"), _MJH.format("nz/epg"), _MJH.format("SkyGo/epg")],
    "ro": [_EPGSHARE.format("RO1")], "bg": [_IPTV_EPG.format("bg"), _EPGSHARE.format("BG1"), _IPTVX],
    "vn": [_EPGPW.format("VN"), _EPGSHARE.format("VN1")], "hk": [_EPGPW.format("HK"), _EPGSHARE.format("HK1")],
    "kr": [_EPGSHARE.format("KR1")], "jp": [_EPGPW.format("JP")], "my": [_EPGPW.format("MY")],
    "co": [_IPTV_EPG.format("co"), _EPGTALK.format("Latino_guide")], "ec": [_FREE_EPG.format("ec")],
    "cl": [_FREE_EPG.format("cl"), _EPGSHARE.format("CL1")], "pe": [_FREE_EPG.format("pe"), _EPGSHARE.format("PE1")],
    "de": [_EPGSHARE.format("DE1"), _ZATTOO.format("de"), _MJH.format("SamsungTVPlus/de"), _MJH.format("PlutoTV/de"),
           _MUQ.format("epg_sky")],
    "at": [_EPGSHARE.format("AT1"), _ZATTOO.format("at"), _FREE_EPG.format("at"), _MUQ.format("epg_sky"),
           _MJH.format("SamsungTVPlus/de")],
    "ch": [_EPGSHARE.format("CH1"), _ZATTOO.format("ch"), _MUQ.format("epg")],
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
# Dienste/Kategorien mit eigener Quelle: (Schluessel, Anzeige, Regex auf Kategorie+Name, Land oder None, URLs).
# Reihenfolge zaehlt: der erste passende Dienst gewinnt, spezielle Muster stehen daher vorne.
SERVICES = [
    ("us_locals", "US-Lokalsender (NBC, CBS, ABC, FOX, CW)",
     re.compile(r"\b(?:nbc|cbs|abc|fox|cw|pbs|locals?|city)\b"), "us", [_EPGSHARE.format("US_LOCALS1")]),
    ("us_sports", "US-Sport (ESPN, NFL, NBA, NCAA …)",
     re.compile(r"\b(?:espn|nfl|nba|nhl|mlb|ncaa|march madness|sec network|big ten)\b"), "us",
     [_EPGSHARE.format("US_SPORTS1")]),
    ("fast_us", "US-FAST-Sender (Prime, Roku, Tubi, AT&T, Pluto, Samsung)",
     re.compile(r"\b(?:roku|rk|tubi|pluto|samsung|prime|at&t|xumo|freevee|fast)\b"), "us",
     [_MJH.format("Roku/all"), _MJH.format("Plex/us"), _EPGTALK.format("FreeTV_guide"),
      _MJH.format("SamsungTVPlus/us"), _MJH.format("PlutoTV/us")]),
    ("fast_uk", "FAST-Sender UK (Pluto, Samsung, Prime)", re.compile(r"\b(?:pluto|samsung|prime)\b"), "uk",
     [_MJH.format("PlutoTV/gb"), _MJH.format("SamsungTVPlus/gb"), _EPGTALK.format("FreeTV_guide")]),
    ("joyn", "Joyn / Zattoo (DE, AT)", re.compile(r"\b(?:joyn|zattoo)\b"), None,
     [_ZATTOO.format("de"), _ZATTOO.format("at"), _FREE_EPG.format("at")]),
    ("canal_online", "Canal+ Online (AT)", re.compile(r"canal\+ ?online"), "at",
     [_ZATTOO.format("at"), _FREE_EPG.format("at")]),
    ("sky_de", "Sky Deutschland", re.compile(r"\bsky\b"), "de", [_MUQ.format("epg_sky"), _EPGSHARE.format("DE1")]),
    ("dazn_es", "DAZN Spanien", re.compile(r"\bdazn\b"), "es", [_FREE_EPG.format("es")]),
    ("dazn", "DAZN Deutschland", re.compile(r"\bdazn\b"), "de", [_MUQ.format("epg_dazn")]),
    ("es_pay", "Spanisches Pay-TV (Movistar+, M+, Orange, Vodafone, Tivify)",
     re.compile(r"\b(?:movistar|m\+|orange|vodafone|tivify|avatel)"), "es",
     [_FREE_EPG.format("es"), _EPGSHARE.format("ES1"), _IPTV_EPG.format("es")]),
    ("pt_pay", "Portugiesisches Pay-TV (MEO, NOS, Vodafone)", re.compile(r"\b(?:meo|nos|vodafone)\b"), "pt",
     [_M3UPT, _EPGSHARE.format("PT1")]),
    ("canal_africa", "Canal+ Afrique", re.compile(r"canal\+ ?(?:afri|vip)"), None, [_AFRICA, _XMLTVFR]),
    ("eurosport_fr", "Eurosport / Sport Frankreich", re.compile(r"\beuro ?sport|\bsport\b"), "fr", [_XMLTVFR]),
    ("bein_mena", "beIN Sports / beIN Entertainment (arabisch)", re.compile(r"^ar\s*\|.*\bbein\b"), None,
     [_BEIN_MENA, _MENA.format("bein_sports_qatar_epg"), _AMWAJ.format("bein.com"), _EPGSHARE.format("BEIN1")]),
    ("osn", "OSN", re.compile(r"\bosn\b"), None, [_AMWAJ.format("osn.com"), _MENA.format("unified_mena_epg")]),
    ("shahid", "Shahid / MBC", re.compile(r"\b(?:shahid|mbc)\b"), None,
     [_AMWAJ.format("shahid.mbc.net"), _MENA.format("unified_mena_epg")]),
    ("starzplay", "STARZPLAY Sport", re.compile(r"\bstarz ?play\b"), None, [_MENA.format("starzplay_epg")]),
    ("thmanyah", "Thmanyah", re.compile(r"\btha?mm?anyah?\b"), None, [_MENA.format("thmanyah_epg")]),
    ("alwan", "Alwan / Solo", re.compile(r"\b(?:alwan|solo)\b"), None, [_MENA.format("alwan_sports_epg")]),
    ("mena_sport", "Arabischer Sport (TOD, ShaSha, AD Sports, SSC …)",
     re.compile(r"^ar\s*\|.*\b(?:tod|shasha|ad sports?|ssc|al ?kass|sport)\b"), None, [_MENA.format("unified_mena_epg")]),
    ("tabii", "tabii Spor", re.compile(r"\btabii\b"), None, [_MENA.format("tabii_spor_1_10_epg")]),
    ("yupptv", "YuppTV", re.compile(r"\byupp ?tv\b"), None, [_IN_EPG.format("yupptv")]),
    ("in_dth", "Indisches Pay-TV (JioTV, Tata Play, Airtel, Dish TV, ZEE5)",
     re.compile(r"\b(?:jio ?tv|jio|tata ?play|tata ?sky|airtel|dish ?tv|zee ?5|sun ?nxt)\b"), None,
     [_IN_EPG.format("jiotv"), _IN_EPG.format("tataplay"), _IN_EPG.format("airtel"), _IN_EPG.format("dishtv"),
      _IN_EPG.format("zee5")]),
    ("vix", "ViX", re.compile(r"\bvix\b"), None, [_EPGTALK.format("FreeTV_guide"), _DEARBULUT.format("mx")]),
    ("fast_de", "FAST-Sender DE/AT (Samsung, Pluto)", re.compile(r"\b(?:samsung|pluto)\b"), None,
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
