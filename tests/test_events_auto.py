"""Event-Filter, EPG aus dem Event-Namen, automatische EPG-Quellen und auslaendisches EPG fuer FAST-Sender."""
import gzip
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from xtream_epg import autosources as A
from xtream_epg import lineup as L
from xtream_epg import lineup_epg
from xtream_epg.events import drop_reason, name_programmes

from test_matching import COOKING, build as run, chan, xmltv

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


# ---------- Event-Filter ----------
def test_drop_reason():
    assert drop_reason("DE: DYN PPV 4", NOW) == "leerer Slot"
    assert drop_reason("DE: SKY EVENT 3", NOW) == "leerer Slot"
    assert drop_reason("ENDED | FC Bayern - BVB", NOW) == "beendet"
    assert drop_reason("DE: DAZN PPV 3: FC Bayern - BVB (2098-12-31 08:00:01)", NOW) == "Platzhalter"
    assert drop_reason("DE: DAZN PPV 3: FC Bayern - BVB @ Dec 21 10:30 CET", NOW) == "beendet"
    assert drop_reason("DE: DAZN PPV 3: FC Bayern - BVB @ Jan 10 20:30 CET", NOW) == "mehr als 7 Tage voraus"
    # behalten: heute, laeuft gerade, Paarung ohne Termin
    assert drop_reason("DE: DAZN PPV 3: FC Bayern - BVB @ Dec 22 20:30 CET", NOW) == ""
    assert drop_reason("DE: DAZN PPV 3: FC Bayern - BVB @ Dec 22 12:30 CET", NOW) == ""  # seit 11:30 UTC live
    assert drop_reason("LIVE | FC Bayern - BVB", NOW) == ""
    assert drop_reason("NBA: Lakers vs Celtics", NOW) == ""


def test_name_programmes():
    items = name_programmes("DE: DAZN PPV 3: FC Bayern - BVB @ Dec 22 20:30 CET", NOW, "Europe/Berlin", "Fußball")
    assert [it[2] for it in items] == ["Demnächst: FC Bayern - BVB", "Fußball: FC Bayern - BVB"]
    assert items[1][0] == datetime(2026, 12, 22, 19, 30, tzinfo=timezone.utc)
    assert name_programmes("DE: DYN PPV 4", NOW) == []
    assert name_programmes("LIVE | FC Bayern - BVB", NOW)  # ohne Termin: Bloecke ab der vollen Stunde


CATS = [["7", "DE| PPV EVENTS"], ["3", "DE| VOLLPROGRAMM"]]
EVENTS = [
    {"id": 1, "name": "DE: DYN PPV 4", "cat": "7", "epg": ""},
    {"id": 2, "name": "ENDED | Eisbären - Adler", "cat": "7", "epg": ""},
    {"id": 3, "name": "DE: DAZN PPV 3: FC Bayern - BVB @ Dec 22 20:30 CET", "cat": "7", "epg": ""},
    {"id": 4, "name": "DE: DAZN PPV 2: Real - Barca @ Dec 22 21:00 CET", "cat": "7", "epg": ""},
    {"id": 5, "name": "DE: ZDF HD", "cat": "3", "epg": "zdf.de"},
]


def _live(**kw):
    return L.build_live(EVENTS, CATS, rows={"4": "ev4.de", "5": "zdf.de"}, epg_has={"ev4.de", "zdf.de"}, quality={},
                        cfg={"countries": ["de"], "top_count": 34, **kw.pop("cfg", {})}, ids={}, cat_ids={}, **kw)


def test_build_live_event_filter_and_name_epg():
    res = _live(now=NOW, run_names={"4": "DE: DAZN PPV 2: Real - Barca @ Dec 22 21:00 CET"})
    streams = {s["id"] and s["src"][0]: s for s in res["streams"]}
    assert set(streams) == {3, 4, 5}  # leerer Slot und beendetes Event fehlen
    assert res["event_drops"] == {"leerer Slot": 1, "beendet": 1}
    assert streams[3]["epg"] == "ev.3" and streams[3]["raw"].startswith("DE: DAZN PPV 3")  # neu: EPG aus dem Namen
    assert streams[4]["epg"] == "ev4.de"  # unveraendert seit dem Lauf: dessen EPG
    assert streams[5]["epg"] == "zdf.de" and "raw" not in streams[5]
    # umbenannt seit dem Lauf -> EPG aus dem neuen Namen
    res = _live(now=NOW, run_names={"4": "DE: DAZN PPV 2"})
    assert {s["src"][0]: s["epg"] for s in res["streams"]}[4] == "ev.4"
    # ohne Zeit (Tests, alte Aufrufer) und mit ausgeschaltetem Filter: alles bleibt
    assert len(_live()["streams"]) == 5
    assert len(_live(now=NOW, cfg={"event_filter": False})["streams"]) == 5


def test_playlist_epg_with_generated_programmes(tmp_path):
    src = tmp_path / "big.xml"
    src.write_text('<?xml version="1.0"?><tv><channel id="zdf.de"/>'
                   '<programme start="20261222120000 +0000" stop="20261222130000 +0000" channel="zdf.de">'
                   '<title>heute</title></programme></tv>', encoding="utf-8")
    items = name_programmes("DE: DAZN PPV 3: FC Bayern - BVB @ Dec 22 20:30 CET", NOW, "Europe/Berlin", "Fußball")
    dst = str(tmp_path / "pl.xml")
    index = lineup_epg.write(str(src), dst, [("zdf.de", "ZDF", ""), ("ev.3", "FC Bayern - BVB", "")],
                             {"ev.3": items})
    assert set(index) == {"zdf.de", "ev.3"} and len(index["ev.3"]) == 8
    root = ET.parse(dst).getroot()
    titles = [p.findtext("title") for p in root.iter("programme") if p.get("channel") == "ev.3"]
    assert titles == ["Demnächst: FC Bayern - BVB", "Fußball: FC Bayern - BVB"]
    assert gzip.open(dst + ".gz").read() == open(dst, "rb").read()
    rows = lineup_epg.listings(dst, index["ev.3"], now=NOW.timestamp(), limit=None, epg_id="ev.3", stream_id=3,
                               archive_days=0, tz=timezone.utc)
    assert len(rows) == 2


# ---------- Automatische Quellen ----------
def _gap(key, missing, urls, label=None):
    return {"key": key, "label": label or key, "missing": missing, "total": missing * 3,
            "urls": [{"url": u, "configured": c} for u, c in urls]}


def _ids():
    n = iter(range(100))
    return lambda: f"id{next(n)}"


def test_autosources_trial_keep_and_remove():
    sources = [{"id": "provider", "enabled": True}]
    stats = {"sources": [], "missing_sources": [
        _gap("us", 900, [("https://a/us.xml.gz", True), ("https://b/plex-us.xml.gz", False)]),
        _gap("de", 150, [("https://c/zattoo_de_epg.xml.gz", False), ("https://d/de.xml.gz", False)]),
        _gap("es", 120, [("https://e/es.xml.gz", True)]),
    ]}
    state, sources, changed = A.step(None, sources, stats, NOW, 30, _ids(), prefer={"de"})
    assert changed
    urls = [s.get("url") for s in sources]
    assert urls == [None, "https://c/zattoo_de_epg.xml.gz", "https://b/plex-us.xml.gz"]  # DE zuerst
    assert all(s["auto"] for s in sources[1:]) and set(state["trials"]) == set(urls[1:])
    assert [e["action"] for e in state["log"]] == ["Test", "Test"]

    # naechster Lauf: Zattoo bringt 40 eigene Sender, Plex nur 2
    later = NOW + timedelta(hours=12)
    stats = {"sources": [{"id": "id0", "status": "ok", "exclusive": 40},
                         {"id": "id1", "status": "ok", "exclusive": 2}], "missing_sources": []}
    state, sources, changed = A.step(state, sources, stats, later, 30, _ids())
    assert changed and [s.get("url") for s in sources] == [None, "https://c/zattoo_de_epg.xml.gz"]
    assert state["trials"] == {} and "https://b/plex-us.xml.gz" in state["blocked"]
    assert [e["action"] for e in state["log"][-2:]] == ["behalten", "entfernt"]

    # gesperrte Quelle wird nicht erneut getestet, der naechste Vorschlag schon
    stats = {"sources": [{"id": "id0", "status": "ok", "exclusive": 40}], "missing_sources": [
        _gap("us", 900, [("https://b/plex-us.xml.gz", False), ("https://f/us2.xml.gz", False)])]}
    state, sources, _ = A.step(state, sources, stats, later, 30, _ids())
    assert sources[-1]["url"] == "https://f/us2.xml.gz"


def test_autosources_failures_user_and_idle():
    src = {"id": "x", "url": "https://x/a.xml.gz", "enabled": True, "auto": True}
    state = {**A.empty_state(), "trials": {src["url"]: {"since": "", "gap": "g", "fails": 0}}}
    failed = {"sources": [{"id": "x", "status": "failed", "error": "HTTP 404"}]}
    state, sources, changed = A.step(state, [src], failed, NOW, 30, _ids())
    assert not changed and sources == [src]  # erster Fehlschlag: noch eine Chance
    state, sources, changed = A.step(state, sources, failed, NOW, 30, _ids())
    assert changed and sources == [] and "HTTP 404" in state["log"][-1]["why"]

    # vom Benutzer deaktiviert: bleibt, aber nicht mehr automatisch
    off = {**src, "enabled": False}
    state = {**A.empty_state(), "trials": {src["url"]: {"since": "", "gap": "g", "fails": 0}}}
    state, sources, _ = A.step(state, [off], {"sources": []}, NOW, 30, _ids())
    assert sources == [{"id": "x", "url": src["url"], "enabled": False}] and state["trials"] == {}

    # vom Benutzer geloescht: nie wieder vorschlagen
    state = {**A.empty_state(), "trials": {src["url"]: {"since": "", "gap": "g", "fails": 0}}}
    gap = {"missing_sources": [_gap("de", 100, [(src["url"], False)])]}
    state, sources, _ = A.step(state, [], {"sources": [], **gap}, NOW, 30, _ids())
    assert sources == [] and src["url"] in state["blocked"]

    # behaltene Quelle ohne eigenen Beitrag faellt nach IDLE_RUNS Laeufen weg
    state, sources = A.empty_state(), [src]
    idle = {"sources": [{"id": "x", "status": "ok", "exclusive": 0}]}
    for _ in range(A.IDLE_RUNS):
        state, sources, _ = A.step(state, sources, idle, NOW, 30, _ids())
    assert sources == []


def test_autosources_limits():
    gaps = [_gap(f"c{i}", 100 - i, [(f"https://s/{i}.xml.gz", False)]) for i in range(20)]
    state, sources, _ = A.step(None, [], {"missing_sources": gaps}, NOW, 30, _ids())
    assert len(sources) == A.TRIALS_PER_RUN
    state, sources, _ = A.step(None, [{"id": "p"}] * 29, {"missing_sources": gaps}, NOW, 30, _ids())
    assert len(sources) == 30  # nie mehr als MAX_SOURCES
    http = [_gap("de", 100, [("http://unsicher/de.xml", False)])]
    assert A.step(None, [], {"missing_sources": http}, NOW, 30, _ids())[1] == []  # nur https


# ---------- FAST-Sender: auslaendisches EPG bei exaktem Treffer ----------
def test_fast_channel_accepts_foreign_exact_match(tmp_path):
    us = xmltv({"PlutoTVKrimi.us": "Pluto TV Krimi"}, {"PlutoTVKrimi.us": COOKING})
    _, rep = run(tmp_path, [us], [chan(1, "DE: PLUTO TV KRIMI")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["PlutoTVKrimi.us"]


def test_non_fast_channel_still_rejects_foreign(tmp_path):
    uk = xmltv({"SkySportsNFL.uk": "Sky Sports NFL"}, {"SkySportsNFL.uk": COOKING})
    _, rep = run(tmp_path, [uk], [chan(1, "DE: SKY SPORT NFL HD")])
    assert rep["epg"][rep["channels"][0]["out"]]["c"] == "foreign"


def test_fixed_ppv_with_epg_kept():
    chans = [
        {"id": 10, "name": "DE: MAGENTA SPORT PPV 3 ᴴᴰ", "cat": "461"},
        {"id": 11, "name": "DE: MAGENTA SPORT PPV 9 ᴴᴰ", "cat": "461"},  # ohne EPG: leerer Slot
        {"id": 12, "name": "DE: MS SPORT ᴿᴬᵂ", "cat": "70"},
    ]
    cats = [("461", "DE| MAGENTA PPV ᴴᴰ ᴳᴼᴸᴰ"), ("70", "DE| SPORT HD/4K")]
    res = L.build_live(chans, cats, rows={"10": "Sport3-myTeamTV.de", "12": "MSSport.de"},
                       epg_has={"Sport3-myTeamTV.de", "MSSport.de"}, quality={},
                       cfg={"countries": ["de"], "top_count": 34}, ids={}, cat_ids={}, now=NOW)
    streams = {s["src"][0]: s for s in res["streams"]}
    assert set(streams) == {10, 12}
    assert res["event_drops"] == {"leerer Slot": 1}
    assert streams[10]["epg"] == "Sport3-myTeamTV.de"  # echtes EPG, nicht aus dem Namen
    cats_out = {str(c["category_id"]): c["category_name"] for c in res["categories"]}
    assert cats_out[str(streams[10]["cat"])] == "DE | Events: Magenta"
    assert cats_out[str(streams[12]["cat"])] == "DE | Sport"  # MS Sport ist kein Magenta-PPV


def test_event_slots_consistent():
    """Echte Anbieter-Namen (23.12.2026): Datum Tag zuerst, Status "End", leere Kategorien, Dplus-Kurzform und ein
    Slot, dessen EPG vom letzten Lauf nur aus dem damaligen Namen erzeugt war."""
    now = datetime(2026, 12, 23, 9, 20, tzinfo=timezone.utc)
    darts = ("Next | World Darts Championship | Day 13 (Session 1) | all | 23-12-2026 | 13:24 (GMT) | 8K EXCLUSIVE | "
             "DE: SOCCER PPV 34")
    items = name_programmes(darts, now)
    assert datetime(2026, 12, 23, 13, 24, tzinfo=timezone.utc) in [i[0] for i in items]  # Vorlauf, dann Beginn
    assert "all" not in items[0][2].lower().split()
    assert drop_reason("End | Nuggets vs. Clippers | all | 22-12-2026 | 00:00 (GMT) | 8K EXCLUSIVE | DE: SOCCER PPV 1",
                       now) == "beendet"
    chans = [
        {"id": 1, "name": darts, "cat": "1672"},
        {"id": 2, "name": "- NO EVENT STREAMING - | 8K EXCLUSIVE | DE: SOCCER PPV 35", "cat": "1672"},
        *({"id": 100 + n, "name": f"- NO EVENT STREAMING - | 8K EXCLUSIVE | DE: SPORT EUROPE PPV {n}", "cat": "2457"}
          for n in (3, 1, 2)),
        {"id": 20, "name": "- NO EVENT STREAMING - | 8K EXCLUSIVE | DE: DISNEY+ PPV 1", "cat": "2262"},
        {"id": 30, "name": "NEXT | LOENHOUT | FRAUEN ELITE | Wed 23 Dec 13:42 CET (DE) | 8K EXCLUSIVE | DE: DPLUS PPV 1",
         "cat": "980"},
        # zwei Anbieter-Kategorien, eine Gruppe: die leere bekommt keinen zusaetzlichen Platzhalter-Slot
        {"id": 40, "name": "NEXT | TV EMSDETTEN - HSC 2000 COBURG | Wed 23 Dec 18:40 CET (DE) | 8K EXCLUSIVE | DE: DYN PPV 14",
         "cat": "901"},
        {"id": 41, "name": "DE: DYN PPV 1 4K", "cat": "1215"},
    ]
    cats = [("1672", "DE| SOCCER PPV"), ("2457", "DE| SPORT EUROPE PPV"), ("2262", "DE| DISNEY+ PPV"),
            ("980", "DE| DISCOVERY+ PPV"), ("901", "DE| DYN PPV"), ("1215", "DE| DYN PPV EXCLUSIVE")]
    # Disney+ PPV 1: der Lauf hatte nur Bloecke aus dem alten Namen (g) - kein echtes EPG
    res = L.build_live(chans, cats, rows={"20": "xtream.20", "1": "xtream.1"}, epg_has={"xtream.20", "xtream.1"},
                       epg_real=set(), quality={}, cfg={"countries": ["de"], "top_count": 34}, ids={}, cat_ids={},
                       now=now, run_names={"1": darts})
    cat_name = {str(c["category_id"]): c["category_name"] for c in res["categories"]}
    by_group: dict[str, list[str]] = {}
    for s in res["streams"]:
        by_group.setdefault(cat_name[str(s["cat"])], []).append(s["name"])
        assert s["epg"].startswith("ev."), s  # immer frisch aus dem aktuellen Namen
    assert by_group == {"DE | Events: Soccer": ["Soccer PPV 34"],
                        "DE | Events: Sport Europe": ["Sport Europe PPV 1"],  # leer: nur der erste Slot
                        "DE | Events: Disney+": ["Disney+ PPV 1"],
                        "DE | Events: Discovery+": ["Discovery+ PPV 1"],
                        "DE | Events: DYN": ["DYN PPV 14"]}
    from xtream_epg.events import idle_programmes
    assert name_programmes("- NO EVENT STREAMING - | 8K EXCLUSIVE | DE: SPORT EUROPE PPV 1", now) == []
    idle = idle_programmes(now)  # Playlist-EPG: Hinweis statt leer (lineup_manager._event_items)
    assert idle[0][2] == "Derzeit kein Event" and idle[0][0] <= now < idle[0][1] and idle[-1][1] - now > timedelta(days=1)
