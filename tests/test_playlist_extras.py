"""Playlist: Gruppen weglassen, Sortierung nach Lieblings-Wettbewerben, Playlist-EPG, Logos."""
import gzip
import io
from datetime import datetime, timedelta, timezone

import pytest

from xtream_epg import lineup as L
from xtream_epg import lineup_epg, logos, rights

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def ch(i, name, cat, **kw):
    return {"id": i, "name": name, "cat": cat, "epg": kw.pop("epg", ""), **kw}


def ts(dt):
    return dt.strftime("%Y%m%d%H%M%S +0000")


def prog(channel, start, minutes, title, extra=""):
    return (f'<programme start="{ts(start)}" stop="{ts(start + timedelta(minutes=minutes))}" channel="{channel}">'
            f"<title>{title}</title>{extra}</programme>\n")


def write_epg(path, progs):
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n' + "".join(progs) + "</tv>\n", encoding="utf-8")


def test_drop_genres_removes_groups_but_keeps_moved_channels():
    cats = [["1", "DE| GENERAL"]]
    chans = [ch(1, "DE: QVC", "1"), ch(2, "DE: HSE", "1"), ch(3, "DE: MTV", "1"), ch(4, "DE: BIBEL TV", "1"),
             ch(5, "DE: KABEL EINS DOKU", "1")]
    cfg = {"countries": ["de"], "drop_genres": ["Shopping", "Musik", "Religion"], "moves": {"de|hse": "DE | Eigene"}}
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg=cfg, ids={}, cat_ids={})
    groups = {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}
    assert groups == {"DE | Top-Sender": ["kabel eins Doku"], "DE | Eigene": ["HSE"]}


def test_entertainment_is_one_group_and_top_channels_grew():
    cats = [["1", "DE| GENERAL"], ["2", "DE| SKY CINEMA"]]
    chans = [ch(1, "DE: SKY CINEMA ACTION HD", "2"), ch(2, "DE: SKY ONE HD", "1"), ch(3, "DE: SAT.1 GOLD HD", "1"),
             ch(4, "DE: DMAX HD", "1"), ch(5, "DE: COMEDY TV", "1"), ch(6, "DE: TOP FILME", "1"),
             ch(7, "DE: KIKA HD", "1"), ch(8, "DE: DAS ERSTE HD", "1")]
    rows = {"1": "cin", "2": "one", "5": "com"}
    res = L.build_live(chans, cats, rows=rows, epg_has={"cin", "one", "com"}, quality={},
                       cfg={"countries": ["de"], "top_count": 34}, ids={}, cat_ids={})
    groups = {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}
    assert groups["DE | Top-Sender"] == ["Das Erste", "KiKA", "Sat.1 Gold", "DMAX"]
    # Pay-TV-Marken zuerst, Sender ohne EPG ("Top Filme") ans Ende
    assert groups["DE | Unterhaltung"] == ["Sky One", "Sky Cinema Action", "Comedy TV", "Top Filme"]
    assert not any(label.endswith(("Filme", "Serien")) for label in groups)


def test_top_count_and_own_top_channels():
    cats = [["1", "DE| GENERAL"]]
    chans = [ch(1, "DE: DAS ERSTE HD", "1"), ch(2, "DE: SKY ONE HD", "1"), ch(3, "DE: SKY CINEMA PREMIERE", "1"),
             ch(4, "DE: COMEDY TV", "1"), ch(5, "DE: ZDF HD", "1")]

    def groups(**cfg):
        res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg={"countries": ["de"], **cfg},
                           ids={}, cat_ids={})
        return {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}

    # Standard 100: Sky One und Sky Cinema Premieren (ueber den einheitlichen Namen) sind Top-Sender
    assert groups()["DE | Top-Sender"] == ["Das Erste", "ZDF", "Sky One", "Sky Cinema Premieren"]
    small = groups(top_count=5)
    assert small["DE | Top-Sender"] == ["Das Erste", "ZDF"]
    assert small["DE | Unterhaltung"] == ["Sky One", "Sky Cinema Premieren", "Comedy TV"]
    own = groups(top_count=5, top_add=["de|comedytv"], top_del=["de|zdf"])
    assert own["DE | Top-Sender"] == ["Das Erste", "Comedy TV"] and "ZDF" in own["DE | Unterhaltung"] + own.get(
        "DE | Nachrichten", []) + own.get("DE | Weitere", [])


def test_replays_and_regions():
    cats = [["1", "DE| GENERAL"], ["2", "DE| BUNDESLIGA REPLAY"], ["3", "DE| REGIONAL"]]
    chans = [ch(1, "DE: BUNDESLIGA REPLAY 1", "2"), ch(2, "DE: LALIGA REPLAY", "1"), ch(3, "DE: BR FERNSEHEN SUED", "3"),
             ch(4, "DE: ALLGAEU.TV", "3"), ch(5, "DE: NDR HAMBURG", "3"), ch(6, "DE: WDR KOELN", "3"),
             ch(7, "DE: DAZN 1", "1"), ch(8, "DE: DAZN 1 (WEB 1080)", "1")]

    def groups(**cfg):
        res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg={"countries": ["de"], **cfg},
                           ids={}, cat_ids={})
        return {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}, res["regions"]

    every, counts = groups(no_replay=True)
    assert not any("Replay" in n for names in every.values() for n in names)
    assert every["DE | Sport"] == ["DAZN 1"]  # "(Web 1080)" ist dieselbe Quelle in anderer Qualitaet
    assert counts == {"by": 2, "nord": 1, "nrw": 1}
    bayern, _ = groups(no_replay=True, regions=["by"])
    assert sorted(bayern["DE | Regional"]) == ["ALLGAEU.TV", "BR Fernsehen Sued"]  # Allgaeu gehoert zu Bayern
    assert not L.is_replay("Sky Replay", "DE| SKY ENTERTAINMENT")  # normaler Sky-Sender, keine Wiederholung
    assert L.tidy("DE: KANAL 720") == "Kanal 720"  # Aufloesung ohne "p" nur in Klammern ein Tag
    with_replays, _ = groups(no_replay=False)
    assert any("Replay" in n for names in with_replays.values() for n in names)


def test_old_genre_settings_move_to_entertainment():
    from xtream_epg.lineup import merge_old_genres as _merge_old_genres
    cfg = {"moves": {"de|x": "DE | Filme"}, "group_names": {"DE | Serien": "Meine Serien"},
           "group_order": ["DE | Filme", "DE | Serien", "DE | Sport"], "hidden_groups": ["DE | Filme", "DE | Musik"],
           "drop_genres": ["Filme", "Musik"]}
    _merge_old_genres(cfg)
    assert cfg == {"moves": {"de|x": "DE | Unterhaltung"}, "group_names": {"DE | Unterhaltung": "Meine Serien"},
                   "group_order": ["DE | Unterhaltung", "DE | Sport"], "hidden_groups": ["DE | Musik"],
                   "drop_genres": ["Musik"]}


def test_competition_detection():
    assert rights.competition("LaLiga: FC Barcelona - Real Madrid") == "soccer/esp.1"
    assert rights.competition("2. Bundesliga: HSV - Schalke") == "soccer/ger.2"
    assert rights.competition("Bundesliga Highlights") is None  # Magazin, keine Uebertragung
    assert rights.competition("Formel 1: Großer Preis von Brasilien") == "x/f1"
    assert rights.competition("Handball-Bundesliga: THW Kiel - SG Flensburg") == "x/handball"
    assert rights.family("dazn 2") == "DAZN" and rights.family("sky sport bundesliga 1") == "Sky"
    assert rights.family("sport 1 plus") == "SPORT1" and rights.family("unbekannt tv") == "Unbekannt"
    assert rights.family("skygo sport 1") == "Sky" and rights.family("ms sport") == "MagentaSport"
    assert rights.family("m lcampeones 2") == "Movistar" and rights.family("eurosport360 3") == "Eurosport / TNT Sports"
    assert rights.family("one championship tv") != "ARD/ZDF" and rights.family("one") == "ARD/ZDF"
    assert rights.family("gt msg zone1") == "MSG"
    # "DEL" mitten in spanischen Titeln in Grossbuchstaben ist keine Eishockey-Liga
    assert rights.competition("EL REGRESO DEL GATO") is None
    assert rights.competition("LA BANDA DEL ANTRAX") is None
    assert rights.competition("Eishockey: DEL - Adler Mannheim - Kölner Haie") == "ol/del"
    assert rights.competition("PENNY DEL - Konferenz") == "ol/del"


def test_scan_epg_counts_live_broadcasts(tmp_path):
    p = tmp_path / "epg.xml"
    write_epg(p, [
        prog("dazn1.de", NOW + timedelta(hours=2), 120, "LaLiga: Girona - Sevilla"),
        prog("dazn1.de", NOW + timedelta(days=1), 120, "LaLiga: Betis - Valencia"),
        prog("dazn1.de", NOW + timedelta(days=2), 120, "LaLiga: Betis - Valencia", "<previously-shown/>"),
        prog("dazn1.de", NOW + timedelta(days=2), 20, "LaLiga News"),  # zu kurz (und Magazin)
        prog("dazn1.de", NOW + timedelta(days=30), 120, "LaLiga: spaeter"),  # ausserhalb des Fensters
        prog("Sky.BL", NOW + timedelta(hours=3), 150, "Bundesliga: Bayern - Dortmund"),
    ])
    counts = rights.scan_epg(str(p), NOW)
    assert counts == {"dazn1.de": {"soccer/esp.1": 2}, "sky.bl": {"soccer/ger.1": 1}}


def _sport_setup():
    cats = [["1", "DE| SPORT"], ["2", "DE| DAZN PPV"], ["3", "DE| SKY PPV"]]
    chans = [ch(1, "DE: SKY SPORT BUNDESLIGA 1", "1"), ch(2, "DE: SKY SPORT NEWS", "1"), ch(3, "DE: DAZN 1", "1"),
             ch(4, "DE: DAZN 2", "1"), ch(5, "DE: EUROSPORT 1", "1"), ch(6, "DE: DAZN PPV 1", "2"),
             ch(7, "DE: SKY PPV 1", "3")]
    rows = {"1": "sky.bl", "2": "sky.news", "3": "dazn1.de", "4": "dazn2.de", "5": "es1.de"}
    return cats, chans, rows


def test_favorites_order_sport_channels_by_provider():
    cats, chans, rows = _sport_setup()
    counts = {"dazn1.de": {"soccer/esp.1": 6}, "dazn2.de": {"soccer/esp.1": 3, "soccer/ger.1": 1},
              "sky.bl": {"soccer/ger.1": 5}}
    base = {"countries": ["de"]}
    plain = L.build_live(chans, cats, rows=rows, epg_has=set(), quality={}, cfg=base, ids={}, cat_ids={})
    sport = next(g for g in plain["groups"] if g["label"] == "DE | Sport")
    assert [c["name"] for c in sport["channels"]][:2] == ["Sky Sport News", "Sky Sport Bundesliga 1"]

    cfg = {**base, "favorites": ["soccer/esp.1", "soccer/ger.1"]}
    res = L.build_live(chans, cats, rows=rows, epg_has=set(), quality={}, cfg=cfg, ids={}, cat_ids={}, counts=counts)
    sport = next(g for g in res["groups"] if g["label"] == "DE | Sport")
    assert [c["name"] for c in sport["channels"]] == [
        "DAZN 1", "DAZN 2", "Sky Sport Bundesliga 1", "Sky Sport News", "Eurosport 1"]
    report = res["rights"]["de"]
    assert report["soccer/esp.1"][0][:2] == ["DAZN", 9] and report["soccer/ger.1"][0][:2] == ["Sky", 5]
    labels = [g["label"] for g in res["groups"]]
    assert labels.index("DE | Events: DAZN") < labels.index("DE | Events: Sky")
    # Reihenfolge der Favoriten umdrehen: Sky zuerst
    cfg["favorites"] = ["soccer/ger.1", "soccer/esp.1"]
    res = L.build_live(chans, cats, rows=rows, epg_has=set(), quality={}, cfg=cfg, ids={}, cat_ids={}, counts=counts)
    sport = next(g for g in res["groups"] if g["label"] == "DE | Sport")
    assert [c["name"] for c in sport["channels"]][:2] == ["Sky Sport Bundesliga 1", "Sky Sport News"]


def test_favorites_fall_back_to_rights_list_without_epg():
    cats, chans, rows = _sport_setup()
    cfg = {"countries": ["de"], "favorites": ["soccer/esp.1"]}
    res = L.build_live(chans, cats, rows=rows, epg_has=set(), quality={}, cfg=cfg, ids={}, cat_ids={}, counts={})
    sport = next(g for g in res["groups"] if g["label"] == "DE | Sport")
    assert [c["name"] for c in sport["channels"]][:2] == ["DAZN 1", "DAZN 2"]
    assert res["rights"]["de"]["soccer/esp.1"] == [["DAZN", 0, "liste"]]


def test_playlist_epg_only_curated_channels(tmp_path):
    src, dst = tmp_path / "epg.xml", tmp_path / "pl.xml"
    write_epg(src, [
        prog("ZDF.de", NOW - timedelta(hours=1), 60, "Vorher"),
        prog("ZDF.de", NOW, 30, "heute &amp; morgen", "<desc>Nachrichten</desc>"),
        prog("ZDF.de", NOW + timedelta(minutes=30), 60, "Danach"),
        prog("other.de", NOW, 60, "Nicht in der Playlist"),
    ])
    index = lineup_epg.write(str(src), str(dst), [("ZDF.de", "ZDF", "http://ha/xtream_epg_logo/x.png"),
                                                  ("leer.de", "Leer", "")])
    xml = dst.read_text(encoding="utf-8")
    assert '<channel id="ZDF.de"><display-name>ZDF</display-name><icon src="http://ha/xtream_epg_logo/x.png"/>' in xml
    assert "Nicht in der Playlist" not in xml and xml.count("<programme") == 3
    assert gzip.decompress((tmp_path / "pl.xml.gz").read_bytes()).decode() == xml
    assert set(index) == {"zdf.de"} and lineup_epg.read_index(str(dst) + ".idx.json") == index
    now = (NOW + timedelta(minutes=10)).timestamp()
    short = lineup_epg.listings(str(dst), index["zdf.de"], now=now, limit=2, epg_id="ZDF.de", stream_id=4,
                                archive_days=7, tz=timezone.utc)
    import base64
    assert [base64.b64decode(x["title"]).decode() for x in short] == ["heute & morgen", "Danach"]
    assert base64.b64decode(short[0]["description"]).decode() == "Nachrichten"
    assert short[0]["start"] == "2026-12-22 12:00:00" and short[0]["start_timestamp"] == str(int(NOW.timestamp()))
    table = lineup_epg.listings(str(dst), index["zdf.de"], now=now, limit=None, epg_id="ZDF.de", stream_id=4,
                                archive_days=7, tz=timezone.utc)
    assert [(x["now_playing"], x["has_archive"]) for x in table] == [(0, 1), (1, 0), (0, 0)]


TREE = {"tree": [{"path": p} for p in (
    "countries/germany/das-erste-de.png", "countries/germany/dazn1-de.png", "countries/germany/dazn-de.png",
    "countries/germany/sky-sport/old/sky-sport-bundesliga-1-de.png",
    "countries/germany/sky-sport/hd/sky-sport-bundesliga-1-hd-de.png", "countries/germany/sky-sport/sky-sport-de.png",
    "countries/germany/sport1-plus-de.png", "countries/austria/magenta-sport-1-at.png",
    "countries/united-kingdom/bbc-one-uk.png", "countries/germany/0_all_logos_mosaic.md")]}
CHANNELS_CSV = "id,name,alt_names,network,owners,country,categories,is_nsfw,launched,closed,replaced_by,website\n" \
               "LaUno.es,La 1,TVE 1,,,ES,general,FALSE,,,,\nOld.es,Alt,,,,ES,general,FALSE,,2020-01-01,,\n"
LOGOS_CSV = "channel,feed,in_use,tags,width,height,format,url\n" \
            "LaUno.es,,TRUE,,100,100,PNG,https://img/la1-small.png\n" \
            "LaUno.es,,TRUE,,800,400,PNG,https://img/la1.png\n" \
            "LaUno.es,,TRUE,,800,800,SVG,https://img/la1.svg\n" \
            "Old.es,,TRUE,,800,800,PNG,https://img/old.png\n"


def test_logo_candidates():
    idx = logos.build_index(TREE, CHANNELS_CSV, LOGOS_CSV)
    raw = logos.RAW_URL + "countries/"
    assert logos.candidates(idx, "de", "Das Erste", "", "http://prov/1.png") == [
        raw + "germany/das-erste-de.png", "http://prov/1.png"]
    # HD-Ordner vor veraltetem Logo; Nummer weglassen als Notloesung
    assert logos.candidates(idx, "de", "Sky Sport Bundesliga 1", "", "")[0] == \
        raw + "germany/sky-sport/hd/sky-sport-bundesliga-1-hd-de.png"
    assert logos.candidates(idx, "de", "Sky Sport 15", "", "") == [raw + "germany/sky-sport/sky-sport-de.png"]
    assert logos.candidates(idx, "de", "SPORT1+", "", "") == [raw + "germany/sport1-plus-de.png"]
    assert logos.candidates(idx, "de", "MagentaSport 1", "", "") == [raw + "austria/magenta-sport-1-at.png"]
    assert logos.candidates(idx, "es", "La 1", "", "") == ["https://img/la1.png"]  # iptv-org: groesstes PNG
    assert logos.candidates(idx, "es", "Programa", "launo.es", "") == ["https://img/la1.png"]  # ueber die EPG-ID
    assert logos.candidates(idx, "es", "Alt", "", "") == []  # eingestellter Sender
    assert logos.candidates(idx, "de", "Bayern - Dortmund", "", "", event=True, family="DAZN") == [
        raw + "germany/dazn-de.png"]


def test_logo_render_square():
    pytest.importorskip("PIL")
    from PIL import Image

    wide = Image.new("RGBA", (400, 100), (0, 0, 0, 0))
    wide.paste((20, 40, 200, 255), (50, 20, 350, 80))  # dunkles, freigestelltes Logo (Rahmen) mit freiem Rand
    wide.paste((0, 0, 0, 0), (100, 35, 300, 65))
    buf = io.BytesIO()
    wide.save(buf, "PNG")
    out = Image.open(io.BytesIO(logos.render(buf.getvalue())))
    assert out.size == (logos.SIZE, logos.SIZE) and out.getpixel((128, 110))[:3] == (20, 40, 200)
    assert out.getpixel((128, 128))[:3] == out.getpixel((5, 128))[:3] == (255, 255, 255)  # helle Kachel
    assert out.getpixel((0, 0))[3] == 0  # runde Ecke
    # undurchsichtiges Logo mit eigener Hintergrundfarbe: die Kachel uebernimmt sie
    box = Image.new("RGB", (300, 120), (200, 0, 0))
    box.paste((255, 255, 255), (100, 40, 200, 80))
    buf = io.BytesIO()
    box.save(buf, "PNG")
    out = Image.open(io.BytesIO(logos.render(buf.getvalue())))
    assert out.getpixel((10, 128))[:3] == (200, 0, 0) and out.getpixel((128, 128))[:3] == (255, 255, 255)
    with pytest.raises(ValueError):
        logos.render(b"kein Bild")
    mono = Image.open(io.BytesIO(logos.monogram("Sky Sport Bundesliga 1")))
    assert mono.size == (logos.SIZE, logos.SIZE)
    assert logos.initials("Das Erste") == "DE" and logos.initials("SPORT1") == "SPORT1"
