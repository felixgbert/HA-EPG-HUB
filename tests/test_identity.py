"""Senderidentitaet: Was zusammengehoert, was getrennt bleibt - und dass Wiederholungen nichts verdoppeln.

Viele Namen und IDs stammen aus echten Anbieterlisten, in denen Versionen bis 2.9 falsch zusammengefasst haben."""
import json
import random
import time
from datetime import timedelta

import pytest

from test_matching import COOKING, NOW, SPORT, build, chan, ts, xmltv
from xtream_epg import lineup as L
from xtream_epg.engine import MATCH_RULES
from xtream_epg.identity import conflicting_id, country_fits, name_country, safe_fuzzy, skeleton
from xtream_epg.matcher import ProviderChannel, SourceIndex, find_candidates, normalize, override_key

NEWS = ["Nachrichten", "Wetter", "Boerse", "Talk am Abend"]
QUIZ = ["Quiz A", "Quiz B", "Quiz C", "Quiz D"]


def used(rep):
    """Sendername -> verwendete Quell-Kanaele"""
    return {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}


def cats_build(tmp_path, sources, channels, cats, overrides=None):
    from xtream_epg.engine import run_build
    srcs = []
    for i, data in enumerate(sources):
        p = tmp_path / f"s{i}.xml"
        p.write_bytes(data)
        srcs.append({"name": f"s{i}", "path": str(p), "order": i})
    run_build(channels=channels, sources=srcs, overrides=overrides or {}, opts={}, out_path=str(tmp_path / "out.xml"),
              gz_path=str(tmp_path / "out.gz"), report_path=str(tmp_path / "x_report.json"), categories=cats, now=NOW)
    return json.loads((tmp_path / "x_report.json").read_text(encoding="utf-8"))


# ---------- Zusaetze ----------

@pytest.mark.parametrize("a, b", [
    ("DE: SPORT1", "DE: SPORT1+"), ("DE: SPORT1", "DE: SPORT1 PLUS HD"), ("DE: SPORT1", "DE: SPORT1⁺"),
    ("DE: SPORT1", "DE: SPORT1 ᴾᴸᵁˢ ᴴᴰ"), ("DE: SPORT1", "DE: SPORT2"), ("DE: SPORT1", "DE: SPORT1 EXTRA"),
    ("DE: SPORT1", "DE: SPORT1 NEWS"), ("DE: SPORT1", "DE: SPORT1 AUSTRIA"), ("DE: SPORT1", "DE: SPORT1 SCHWEIZ"),
    ("DE: SPORT1 EXTRA", "DE: SPORT1 NEWS"), ("DE: RTL", "DE: RTL 2"), ("DE: RTL", "DE: RTL+"),
])
def test_suffixes_make_a_different_channel(a, b):
    assert normalize(a) != normalize(b)
    assert not safe_fuzzy(normalize(a), normalize(b))


@pytest.mark.parametrize("names", [
    ["DE: SPORT1", "DE: SPORT 1", "|DE| Sport 1 HD", "DE: SPORT-1 FHD", "SPORT1 ᴿᴬᵂ", "SKYGO: SPORT 1 4K"],
    ["DE: SPORT1+", "DE: SPORT1 +", "DE: SPORT 1 PLUS HD", "DE: SPORT1⁺ ᴴᴰ", "SKYGO: SPORT 1 PLUS 4K"],
    ["DE: RTL", "DE: RTL HD+", "DE: RTL ᴴᴰ⁺", "DE: RTL HD PLUS"],
    ["CH: 3+", "CH: 3 + HD", "CH: 3 PLUS"],
])
def test_spelling_does_not_split(names):
    assert len({normalize(n) for n in names}) == 1


def test_plus_with_the_main_channels_provider_id(tmp_path):
    """Der Anbieter gibt SPORT1+ die ID von SPORT1. Keine Quelle kennt SPORT1+: lieber kein EPG als das falsche."""
    src = xmltv({"Sport1.de": "SPORT1"}, {"Sport1.de": SPORT})
    chans = [chan(1, "DE: SPORT1 HD", "Sport1.de"), chan(2, "DE: SPORT1+ HD", "Sport1.de"),
             chan(3, "DE: SPORT1 EXTRA", "Sport1.de"), chan(4, "DE: SPORT1 NEWS", "Sport1.de")]
    _, rep = build(tmp_path, [src], chans)
    assert used(rep) == {"DE: SPORT1 HD": ["Sport1.de"], "DE: SPORT1+ HD": [], "DE: SPORT1 EXTRA": [], "DE: SPORT1 NEWS": []}
    assert len({c["out"] for c in rep["channels"]}) == 4


@pytest.mark.parametrize("key, id_key, land, hint, conflict", [
    ("sport1plus", "sport1", "de", "de", True), ("sport1", "sport1news", "de", "de", True),
    ("skysportbundesliga3", "skybundesliga2", "de", "de", True), ("mplusdeportes6", "mdeportes5", "es", "es", True),
    ("amcplus", "amc", "us", "us", True), ("rtlaustria", "rtl", "de", "at", True),
    ("skysportbundesliga2", "skybundesliga2", "de", "de", False), ("sixxaustria", "sixx", "at", "at", False),
    ("mtv", "mtvgermany", "de", "de", False), ("cnn", "cnninternational", "", "de", False),
    ("eurosport", "eurosport1", "de", "de", False), ("daznbar1", "dazn", "de", "de", False),
    ("skysportnews", "skysportsnews", "uk", "uk", False), ("movistarplusplus", "movistarplus", "es", "es", False),
    ("prosieben", "pro7", "de", "de", False), ("sport1", "de12", "", "de", False),
])
def test_conflicting_provider_id(key, id_key, land, hint, conflict):
    assert conflicting_id(key, id_key, land, hint) is conflict


def test_wrong_number_in_provider_id_is_ignored(tmp_path):
    """Echter Fall: "SKY SPORT BUNDESLIGA 3 HD (SAT)" traegt "SkyBundesliga2.de"."""
    src = xmltv({f"B{i}.de": f"Sky Sport Bundesliga {i}" for i in (2, 3)}, {"B2.de": SPORT, "B3.de": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "DE: SKY SPORT BUNDESLIGA 2 HD", "SkyBundesliga2.de"),
                                     chan(2, "DE: SKY SPORT BUNDESLIGA 3 HD (SAT)", "SkyBundesliga2.de")])
    assert used(rep) == {"DE: SKY SPORT BUNDESLIGA 2 HD": ["B2.de"], "DE: SKY SPORT BUNDESLIGA 3 HD (SAT)": ["B3.de"]}


# ---------- Laender ----------

def test_same_name_in_two_countries_stays_apart(tmp_path):
    de = xmltv({"SPORT1.de": "SPORT1"}, {"SPORT1.de": SPORT})
    de2 = xmltv({"sport1.de": "Sport 1"}, {"sport1.de": SPORT})
    at = xmltv({"SPORT1.at": "SPORT1"}, {"SPORT1.at": COOKING})
    nl = xmltv({"SPORT1.nl": "Sport 1"}, {"SPORT1.nl": NEWS})
    chans = [chan(1, "DE: SPORT1"), chan(2, "AT: SPORT1"), chan(3, "NL: SPORT1"), chan(4, "SE: SPORT1")]
    for order in (chans, chans[::-1]):
        _, rep = build(tmp_path, [de, de2, at, nl], order)
        got = used(rep)
        assert got == {"DE: SPORT1": ["SPORT1.de", "sport1.de"], "AT: SPORT1": ["SPORT1.at"], "NL: SPORT1": ["SPORT1.nl"],
                       "SE: SPORT1": []}
        assert len({c["out"].lower() for c in rep["channels"]}) == 4


def test_country_from_category_counts(tmp_path):
    """Gleicher Name, das Land steht nur in der Kategorie ("DE| JOYN", "AT| JOYN")."""
    src = xmltv({"SPORT1.de": "SPORT1", "SPORT1.at": "SPORT1"}, {"SPORT1.de": SPORT, "SPORT1.at": COOKING})
    rep = cats_build(tmp_path, [src], [chan(1, "SPORT1", cat="1"), chan(2, "SPORT1", cat="2")],
                     [["1", "DE| SPORT"], ["2", "AT| SPORT"]])
    assert [rep["epg"][c["out"]]["m"][0][1] for c in rep["channels"]] == ["SPORT1.de", "SPORT1.at"]


def test_country_word_is_not_dropped(tmp_path):
    """"RTL AUSTRIA" bekommt nicht das EPG von RTL.de, "SPORT1" nicht das von "Sport1 Austria"."""
    src = xmltv({"RTL.de": "RTL", "a1": "Sport1 Austria"}, {"RTL.de": SPORT, "a1": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "DE: RTL"), chan(2, "DE: RTL AUSTRIA"), chan(3, "DE: RTL (AT)"),
                                     chan(4, "DE: SPORT1"), chan(5, "SPORT1"), chan(6, "AT: SPORT1")])
    assert used(rep) == {"DE: RTL": ["RTL.de"], "DE: RTL AUSTRIA": [], "DE: RTL (AT)": [], "DE: SPORT1": [], "SPORT1": [],
                         "AT: SPORT1": ["a1"]}
    at = xmltv({"RTL.at": "RTL"}, {"RTL.at": QUIZ})
    _, rep = build(tmp_path, [src, at], [chan(1, "DE: RTL"), chan(2, "DE: RTL AUSTRIA")])
    assert used(rep) == {"DE: RTL": ["RTL.de"], "DE: RTL AUSTRIA": ["RTL.at"]}


def test_missing_country_is_not_guessed(tmp_path):
    """Kein Land beim Sender, die Quellen kennen den Namen aus mehreren Laendern: keine Zuordnung. Nur ein Land oder
    ueberall dasselbe Programm ist eindeutig."""
    a = xmltv({"Sport1.de": "Sport1"}, {"Sport1.de": SPORT})
    b = xmltv({"Sport1.nl": "Sport1"}, {"Sport1.nl": COOKING})
    _, rep = build(tmp_path, [a, b], [chan(1, "SPORT1")])
    assert used(rep) == {"SPORT1": []}
    assert {r[5] for r in rep["epg"][rep["channels"][0]["out"]]["r"]} == {"foreign_only"}
    _, rep = build(tmp_path, [a], [chan(1, "SPORT1")])
    assert used(rep) == {"SPORT1": ["Sport1.de"]}
    same = xmltv({"Sport1.nl": "Sport1"}, {"Sport1.nl": SPORT})
    _, rep = build(tmp_path, [a, same], [chan(1, "SPORT1")])
    assert used(rep) == {"SPORT1": ["Sport1.de", "Sport1.nl"]}


def test_neighbour_country_still_works_when_it_is_the_only_one(tmp_path):
    """"DE: ORF 1" steht nur in oesterreichischen Quellen - bleibt zugeordnet."""
    _, rep = build(tmp_path, [xmltv({"ORF1.at": "ORF 1"}, {"ORF1.at": SPORT})], [chan(1, "DE: ORF 1 HD")])
    assert used(rep) == {"DE: ORF 1 HD": ["ORF1.at"]}


def test_provider_id_of_another_country(tmp_path):
    """Echter Fall: "SKYGO: SKY SPORT NEWS" (DE) mit "SkySportsNews.uk", "UK: SKY SPORT NEWS" mit derselben ID."""
    src = xmltv({"SkySportNews.de": "Sky Sport News", "SkySportsNews.uk": "Sky Sports News"},
                {"SkySportNews.de": SPORT, "SkySportsNews.uk": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "DE: SKY SPORT NEWS HD", "SkySportsNews.uk"),
                                     chan(2, "UK: SKY SPORT NEWS HD", "SkySportsNews.uk")])
    assert used(rep) == {"DE: SKY SPORT NEWS HD": ["SkySportNews.de"], "UK: SKY SPORT NEWS HD": ["SkySportsNews.uk"]}


def test_name_country():
    assert [name_country(n) for n in ("DE: RTL AUSTRIA ᴿᴬᵂ", "RTL (AT) HD", "SRF 1 [CH]", "CH: MY SPORTS 1 (FR)",
                                      "DE: SKY SPORT AUSTRIA 1", "DE| GERMANY", "DE: EURONEWS DEUTSCH")] == \
        ["at", "at", "ch", "", "", "", ""]
    assert country_fits("ar", "sa") and not country_fits("de", "at") and not country_fits("de", "")


# ---------- HD ----------

def test_hd_is_the_same_channel_unless_a_source_proves_otherwise(tmp_path):
    chans = [chan(1, "DE: SPORT1"), chan(2, "DE: SPORT1 HD"), chan(3, "DE: SPORT1 FHD")]
    same = xmltv({"SPORT1.de": "SPORT1", "SPORT1.HD.de": "SPORT1 HD"}, {"SPORT1.de": SPORT, "SPORT1.HD.de": SPORT})
    _, rep = build(tmp_path, [same], chans)
    assert len({c["out"] for c in rep["channels"]}) == 1 and not any(c.get("sep") for c in rep["channels"])
    own = xmltv({"SPORT1.de": "SPORT1", "SPORT1.HD.de": "SPORT1 HD"}, {"SPORT1.de": SPORT, "SPORT1.HD.de": COOKING})
    _, rep = build(tmp_path, [own], chans)
    assert used(rep) == {"DE: SPORT1": ["SPORT1.de"], "DE: SPORT1 HD": ["SPORT1.HD.de"], "DE: SPORT1 FHD": ["SPORT1.HD.de"]}
    assert [c.get("sep") for c in rep["channels"]] == [None, "hd", "hd"]
    res = playlist(chans, separate={"2": "hd", "3": "hd"})
    assert res == {"SPORT1": [1], "SPORT1 HD": [3, 2]}


# ---------- Unscharfe Treffer ----------

@pytest.mark.parametrize("a, b", [
    ("tudnextra2", "tudnxtra2"), ("80ssitcom", "80ssitcoms"), ("laligahypermotiontv2", "laligatvhypermotion2"),
    ("motherwell", "motherwellfc"), ("sicinternational", "sicinternacional"), ("rmcalertesecurs", "rmcalertesecours"),
    ("mligacampeones2", "mligadecampeones2"), ("discoverychanel", "discoverychannel"),
])
def test_fuzzy_accepts_spelling(a, b):
    assert safe_fuzzy(a, b) and safe_fuzzy(b, a)
    assert skeleton(a) == skeleton(b)  # sonst faende die Suche das Paar gar nicht


@pytest.mark.parametrize("a, b", [  # aus echten Listen: bis 2.9 als "aehnlich" zugeordnet oder knapp davor
    ("crimeplusinvestigationplay", "crimeplusinvestigation"), ("cnninternational", "cnbcinternational"),
    ("spectrumnewsny1", "spectrumnews1"), ("ballysportsneworleansplus", "ballysportsneworleans"),
    ("stingrayjazz", "stingraydjazz"), ("skysportmix", "skysportmax"), ("bbconeeast", "bbconewest"),
    ("skysportat", "skysport"), ("skysportspl", "skysportsplus"), ("citytvcalgary", "ctvcalgary"),
])
def test_fuzzy_rejects_other_channels(a, b):
    assert not safe_fuzzy(a, b) and not safe_fuzzy(b, a)


def test_uncertain_match_is_only_a_suggestion(tmp_path):
    src = xmltv({"ci.de": "Crime + Investigation"}, {"ci.de": SPORT})
    _, rep = build(tmp_path, [src], [chan(1, "DE: CRIME + INVESTIGATION PLAY"), chan(2, "DE: CRIME & INVESTIGATION")])
    assert used(rep) == {"DE: CRIME + INVESTIGATION PLAY": [], "DE: CRIME & INVESTIGATION": ["ci.de"]}
    assert rep["epg"][rep["channels"][0]["out"]]["s"][0][1] == "ci.de"


def test_provider_placeholder_id_collects_nobody(tmp_path):
    """Der Anbieter fuehrt voellig verschiedene Sender unter der ID "TS" - daraus wurde ein gemeinsamer Kanal."""
    prov = b'<tv><channel id="TS"><display-name>GR: ERT SPORTS 1</display-name><display-name>WOW: BUNDESLIGA' \
           b'</display-name></channel><programme channel="TS" start="' + ts(0).encode() + b'" stop="' + ts(1).encode() + \
           b'"><title>x</title></programme></tv>'
    _, rep = build(tmp_path, [prov], [chan(1, "GR: ERT SPORTS 1", "TS"), chan(2, "WOW: BUNDESLIGA", "TS")], provider=0)
    assert len({c["out"] for c in rep["channels"]}) == 2 and used(rep) == {"GR: ERT SPORTS 1": [], "WOW: BUNDESLIGA": []}


# ---------- Manuelle Zuordnungen ----------

def _overridden(channels, overrides):
    src = SourceIndex(0, "s", ids={"x.de": "X.de", "x.at": "X.at", "x": "X"})
    groups, assign = find_candidates(channels, [src], overrides=overrides)
    return [groups[g].override for g in assign]


def test_overrides_are_kept_and_respect_the_country():
    de, at = ProviderChannel(1, "DE: SPORT1"), ProviderChannel(2, "AT: SPORT1")
    assert override_key("AT: SPORT1 HD", "at") == "sport1@at"
    assert _overridden([de, at], {"sport1@at": "X.at"}) == [None, "X.at"]
    # alt (ohne Land): gilt weiter; nennt die Ziel-ID eines der beiden Laender, nur dort
    assert _overridden([de], {"sport1": "X.at"}) == ["X.at"]
    assert _overridden([de, at], {"sport1": "X.de"}) == ["X.de", None]
    assert _overridden([de, at], {"sport1": "X"}) == ["X", "X"]
    assert _overridden([de, at], {"sport1": "X", "sport1@at": "X.at"}) == ["X", "X.at"]
    # manuelle Zuordnung ueber die EPG-ID gewinnt auch gegen die Zusatz-Pruefung
    assert _overridden([ProviderChannel(1, "DE: SPORT1+", epg_id="Sport1.de")], {"sport1.de": "X.de"}) == ["X.de"]


# ---------- Playlist ----------

def playlist(channels, cats=(("1", "DE| SPORT"), ("2", "AT| SPORT")), **kw):
    ids = kw.pop("ids", {})
    res = L.build_live(channels, [list(c) for c in cats], rows={}, epg_has=set(), quality={},
                       cfg={"countries": ["de", "at", "us"], "top_count": 0}, ids=ids, cat_ids={}, **kw)
    return {c["name"]: c["src"] for g in res["groups"] for c in g["channels"]}


def test_playlist_keeps_plus_channels(tmp_path):
    """Echte Faelle: bis 2.9 waren "SPORT 1" und "SPORT 1 PLUS", "MSG"/"MSG PLUS", "NESN"/"NESN PLUS" je EIN Eintrag."""
    got = playlist([chan(1, "SKYGO: SPORT 1 4K"), chan(2, "SKYGO: SPORT 1 PLUS 4K"), chan(3, "DE: SPORT1 HD"),
                    chan(4, "DE: SPORT1 +"), chan(5, "DE: RTL HD+"), chan(6, "DE: RTL"), chan(7, "DE: RTL+")])
    assert sorted(map(sorted, got.values())) == [[1, 3], [2, 4], [5, 6], [7]]
    us = playlist([chan(1, "US: MSG HD"), chan(2, "US: MSG PLUS HD"), chan(3, "TV: NESN PLUS ᴿᴬᵂ"), chan(4, "US: NESN")],
                  cats=(("1", "US| SPORTS"),))
    assert sorted(us.values()) == [[1], [2], [3], [4]]


def test_playlist_keeps_countries_apart():
    got = playlist([chan(1, "DE: SPORT1"), chan(2, "DE: SPORT1 (AT)"), chan(3, "SPORT1", cat="2"), chan(4, "DE: SPORT1 AUSTRIA")])
    assert got["SPORT1 (AT)"] == [2] and got["SPORT1 Austria"] == [4]
    assert len(playlist([chan(1, "DE: SPORT1", cat="1"), chan(3, "AT: SPORT1", cat="2")],)) <= 2


# ---------- Wiederholung, Umstellung ----------

MIXED = [chan(1, "DE: SPORT1 HD", "Sport1.de"), chan(2, "DE: SPORT1+", "Sport1.de"), chan(3, "AT: SPORT1"),
         chan(4, "DE: SPORT 1 FHD"), chan(5, "SPORT1"), chan(6, "DE: RTL AUSTRIA")]


def test_repeated_imports_are_stable(tmp_path):
    """Zehn Laeufe, Kanalliste jedes Mal in anderer Reihenfolge: gleiche Zuordnung, keine Doppelten."""
    srcs = [xmltv({"Sport1.de": "SPORT1", "RTL.de": "RTL"}, {"Sport1.de": SPORT, "RTL.de": QUIZ}),
            xmltv({"SPORT1.at": "SPORT1", "SPORT1+.de": "SPORT1+"}, {"SPORT1.at": COOKING, "SPORT1+.de": NEWS})]
    rnd, first, ids = random.Random(1), None, {}
    for _ in range(10):
        chans = MIXED[:]
        rnd.shuffle(chans)
        _, rep = build(tmp_path, srcs, chans)
        state = {c["sid"]: (c["out"], used(rep)[c["name"]]) for c in rep["channels"]}
        first = first or state
        assert state == first
        xml = (tmp_path / "out.xml").read_text(encoding="utf-8")
        found = [part.split('"')[1] for part in xml.split("<channel ")[1:]]
        assert len(found) == len({f.lower() for f in found})  # jede Ausgabe-ID einmal
        playlist(chans, ids=ids)
        assert len(set(ids.values())) == len(ids)
    n = len(ids)
    playlist(MIXED, ids=ids)
    assert len(ids) == n  # keine neuen Eintraege bei unveraenderter Liste


def test_upgrade_backs_up_and_records_corrections(tmp_path):
    """Erster Lauf nach dem Update: alter Stand gesichert, Aenderungen festgehalten; danach bleibt beides stehen."""
    srcs = [xmltv({"Sport1.de": "SPORT1", "SPORT1.at": "SPORT1"}, {"Sport1.de": SPORT, "SPORT1.at": COOKING})]
    chans = [chan(1, "DE: SPORT1", "Sport1.de"), chan(2, "DE: SPORT1+", "Sport1.de"), chan(3, "AT: SPORT1")]
    old = {"source_names": ["s0"], "channels": [
        {"sid": c["id"], "name": c["name"], "epg": "", "cat": "1", "out": "Sport1.de", "k": "channel"} for c in chans],
        "epg": {"Sport1.de": {"m": [[0, "Sport1.de", "id", 4, [], ""]]}}}
    (tmp_path / "x_report.json").write_text(json.dumps(old), encoding="utf-8")
    rep = cats_build(tmp_path, srcs, chans, [["1", "DE| SPORT"]])
    assert rep["match_rules"] == MATCH_RULES
    fixes = json.loads((tmp_path / "x_korrekturen.json").read_text(encoding="utf-8"))
    assert sorted((i[0], i[2], i[3]) for i in fixes["items"]) == [
        ("AT: SPORT1", "s0: SPORT1.at", "getrennt"), ("DE: SPORT1+", "", "ohne EPG")]
    backup = json.loads((tmp_path / "x_zuordnung_vorher.json").read_text(encoding="utf-8"))
    assert backup["channels"]["2"] == ["DE: SPORT1+", "Sport1.de", ["s0: Sport1.de"]]
    again = cats_build(tmp_path, srcs, chans, [["1", "DE| SPORT"]])
    assert again["corrections"] == rep["corrections"] and again["corrections"]["channels"] == 2
    assert json.loads((tmp_path / "x_zuordnung_vorher.json").read_text(encoding="utf-8")) == backup


# ---------- Luecken ----------

def test_gap_in_the_middle_is_filled(tmp_path):
    """Fehlt in der ersten Quelle mitten am Tag etwas, ergaenzt es die zweite - ohne Ueberschneidungen."""
    titles = [f"Sendung {i}" for i in range(8)]
    full = xmltv({"a.de": "Alpha"}, {"a.de": titles})
    holes = "".join(f'<programme channel="a.de" start="{ts(i)}" stop="{ts(i + 1)}"><title>{t}</title></programme>'
                    for i, t in enumerate(titles) if i not in (4, 5))
    first = f'<tv><channel id="a.de"><display-name>Alpha</display-name></channel>{holes}</tv>'.encode()
    stats, _ = build(tmp_path, [first, full], [chan(1, "DE: ALPHA")])
    assert stats["programmes"] == 8
    xml = (tmp_path / "out.xml").read_text(encoding="utf-8")
    assert all(xml.count(f"<title>{t}</title>") == 1 for t in titles)


# ---------- Grosse Datenmengen ----------

def big_playlist(n: int, seed: int = 7) -> tuple[list[dict], list[list[str]], list[str]]:
    """Kanalliste wie bei einem grossen Anbieter: je Sender mehrere Fassungen, viele Laender, Zusaetze, Nummern."""
    rnd = random.Random(seed)
    lands = ["DE", "AT", "CH", "UK", "US", "ES", "FR", "IT", "NL", "SE", "PT", "PL"]
    syll = ["ka", "ro", "mi", "tel", "vo", "san", "dor", "lux", "pre", "nor", "bel", "qui", "zar", "fen", "gol", "hub"]
    bases = list({"".join(rnd.choices(syll, k=rnd.randint(2, 4))).upper() + rnd.choice(["", " TV", " SPORT", " CINEMA"])
                  for _ in range(n // 9)})
    tails = ["", "", "", " 1", " 2", " 3", "+", " PLUS", " EXTRA", " NEWS", " AUSTRIA"]
    quality = [" HD", " FHD", " 4K", " ᴿᴬᵂ", " HEVC", "", " HD (720P)"]
    chans = []
    while len(chans) < n:
        land, base = rnd.choice(lands), rnd.choice(bases) + rnd.choice(tails)
        for q in rnd.sample(quality, rnd.randint(1, 4)):
            epg = base.replace(" ", "") + "." + land.lower() if rnd.random() < 0.3 else ""
            chans.append(chan(len(chans), f"{land}: {base}{q}", epg, str(lands.index(land))))
    return chans[:n], [[str(i), f"{c}| TV"] for i, c in enumerate(lands)], bases


def test_large_playlist_is_fast_and_consistent():
    chans, cats, bases = big_playlist(20000)
    rnd = random.Random(3)
    sources = []
    for i in range(12):
        land = ["de", "at", "uk", "us", "es", "fr"][i % 6]
        s = SourceIndex(i, f"s{i}")
        for b in rnd.sample(bases, min(len(bases), 1500)):
            for t in ("", "+", " 2"):
                cid = f"{(b + t).replace(' ', '')}.{land}"
                s.ids[cid.lower()] = cid
                s.names.setdefault(normalize(b + t), []).append(cid)
        sources.append(s)
    provider = [ProviderChannel(c["id"], c["name"], c["epg"]) for c in chans]
    t0 = time.perf_counter()
    groups, assign = find_candidates(provider, sources)
    took = time.perf_counter() - t0
    assert took < 20  # rund 1-2 s auf einem PC; grosszuegig, damit langsame CI-Rechner nicht stoeren
    assert len(assign) == len(chans)
    for g in groups:  # keine Gruppe mischt Zusaetze oder Laender
        assert len({normalize(n) for _, n in g.members}) == 1, g.names
        # "US: X AUSTRIA" und "AT: X AUSTRIA" nennen dasselbe Land
        assert len({n[:2] for _, n in g.members}) == 1 or g.epg_id or "AUSTRIA" in g.names[0]
        for c in g.cands.values():
            assert not (g.hint and c.country and c.country != g.hint and c.method == "name" and not c.foreign
                        and {g.hint, c.country} - {"de", "at", "ch"})
    t0 = time.perf_counter()
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={},
                       cfg={"countries": ["de", "at", "uk"]}, ids={}, cat_ids={}, now=NOW + timedelta(0))
    assert time.perf_counter() - t0 < 20
    names = {c["id"]: c["name"] for c in chans}
    for g in res["groups"]:
        for c in g["channels"]:
            assert len({normalize(names[s]).replace("sports", "sport") for s in c["src"]}) == 1
