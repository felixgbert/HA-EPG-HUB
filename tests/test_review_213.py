"""Fehler aus dem Review zu 2.13: fehlende Endzeiten, Zeitzonen, zeitversetzte Sender, neu vergebene Stream-IDs."""
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import pytest
from test_matching import COOKING, NOW, SPORT, build, chan, ts, xmltv

from xtream_epg import engine, lineup_epg
from xtream_epg.lineup import _out_finder, build_live
from xtream_epg.matcher import timeshift
from xtream_epg.xmltv import parse_time


def _prog(cid, start, stop, title):
    end = f' stop="{stop}"' if stop else ""
    return f'<programme start="{start}"{end} channel="{cid}"><title>{title}</title></programme>'


def _src(progs, cid="e4.uk", name="E4"):
    return (f'<tv><channel id="{cid}"><display-name>{name}</display-name></channel>' + "".join(progs) + "</tv>").encode()


def _out(tmp_path, cid=None):
    return [(p.get("start"), p.get("stop"), p.findtext("title")) for p in
            ET.parse(tmp_path / "out.xml").getroot().iter("programme") if cid in (None, p.get("channel"))]


@pytest.mark.parametrize("stop", [None, "start"])
def test_programmes_without_stop_end_at_the_next_one(tmp_path, stop):
    first = _src([_prog("e4.uk", ts(h), ts(h) if stop else None, f"Show {h}") for h in range(4)])
    second = _src([_prog("e4.uk", ts(h / 2), ts(h / 2 + .5), f"Show {h // 2}") for h in range(8)])
    build(tmp_path, [first, second], [chan(1, "UK: E4", "e4.uk")])
    out = _out(tmp_path)
    assert [t for _, _, t in out[:4]] == ["Show 0", "Show 1", "Show 2", "Show 3"]
    assert [(a, b) for a, b, _ in out[:3]] == [(ts(h), ts(h + 1)) for h in range(3)]
    assert out[3][1] == ts(3.5)  # danach folgt nichts mehr
    assert all(a[1] <= b[0] for a, b in zip(out, out[1:]))  # die zweite Quelle mischt sich nicht dazwischen


def test_missing_stop_does_not_bridge_a_long_gap(tmp_path):
    build(tmp_path, [_src([_prog("e4.uk", ts(0), None, "A"), _prog("e4.uk", ts(20), None, "B")])], [chan(1, "UK: E4", "e4.uk")])
    assert [(a, b) for a, b, _ in _out(tmp_path)] == [(ts(0), ts(.5)), (ts(20), ts(20.5))]


def test_time_zone_with_colon():
    utc = datetime(2027, 1, 2, 17, 0, tzinfo=timezone.utc)
    for text in ("20270102180000 +01:00", "20270102180000 +0100", "20270102170000Z", "20270102170000", "20270102113000 -05:30"):
        assert parse_time(text) == utc, text


def test_colon_zone_is_written_in_the_usual_form(tmp_path):
    build(tmp_path, [_src([_prog("e4.uk", "20261218140000 +01:00", "20261218150000 +01:00", "A")])], [chan(1, "UK: E4", "e4.uk")])
    assert _out(tmp_path) == [("20261218130000 +0000", "20261218140000 +0000", "A")]


def test_timeshift_channel_with_id_of_main_channel(tmp_path):
    src = xmltv({"E4.uk": "E4"}, {"E4.uk": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk"), chan(2, "UK: E4 +1", "E4.uk")])
    main, late = (c["out"] for c in rep["channels"])
    assert main == "E4.uk" and late == "E4.uk+1h"
    assert _out(tmp_path, main)[0][0] == ts(0) and _out(tmp_path, late)[0][0] == ts(1)


def test_timeshift_channel_shares_opaque_id(tmp_path):
    src = xmltv({"4711.uk": "Irgendwas"}, {"4711.uk": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "UK: E4", "4711.uk"), chan(2, "UK: E4 +1", "4711.uk")])
    assert _out(tmp_path, rep["channels"][1]["out"])[0][0] == ts(1)


def test_provider_epg_lists_shifted_name_under_main_id(tmp_path):
    src = xmltv({"E4.uk": "UK: E4 +1"}, {"E4.uk": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk"), chan(2, "UK: E4 +1", "E4.uk")], provider=0)
    assert _out(tmp_path, rep["channels"][1]["out"])[0][0] == ts(1)


def test_timeshift_channel_with_own_epg_is_not_shifted(tmp_path):
    src = xmltv({"E4.uk": "E4", "E4plus1.uk": "E4 +1"}, {"E4.uk": COOKING, "E4plus1.uk": SPORT})
    for epg in ("E4plus1.uk", "E4.uk", ""):  # eigene ID, ID des Hauptsenders, keine ID
        _, rep = build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk"), chan(2, "UK: E4 +1", epg)])
        out = rep["channels"][1]["out"]
        assert out == "E4plus1.uk", epg
        assert _out(tmp_path, out)[0] == (ts(0), ts(1), SPORT[0])


def test_unspaced_plus_one_never_gets_the_unshifted_epg(tmp_path):
    src = xmltv({"E4.uk": "E4"}, {"E4.uk": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk"), chan(2, "UK: E4+1", "E4.uk")])
    assert rep["channels"][1]["out"] == "E4.uk+1h"
    assert timeshift("UA: 1+1", "ua")[0] == timeshift("TR: YES 1+1", "tr")[0] == 0  # Teil des Sendernamens


def test_reassigned_stream_id_loses_the_old_epg():
    rows = {"1": "rtl.de", "2": "vox.de", "3": "sport1.de", "4": "sport1.at"}
    names = {"1": "DE: RTL HD", "2": "DE: VOX", "3": "SPORT1", "4": "SPORT1"}
    out = _out_finder(rows, names)
    assert out({"id": 1, "name": "DE: RTL FHD"}) == "rtl.de"  # nur die Qualitaet geaendert
    assert out({"id": 1, "name": "DE: NITRO"}) == ""  # anderer Sender, EPG erst nach dem naechsten Lauf
    assert out({"id": 1, "name": "AT: RTL HD"}) == ""
    assert out({"id": 1, "name": "DE: VOX"}) == "vox.de"
    assert out({"id": 99, "name": "DE: VOX"}) == "vox.de"  # neue Stream-ID, derselbe Sender
    assert out({"id": 99, "name": "SPORT1"}) == ""  # Land unklar: nicht raten


def test_short_epg_never_shows_another_channel(tmp_path):
    src, dst = tmp_path / "a.xml", str(tmp_path / "p.xml")
    src.write_bytes(xmltv({"A.de": "A", "B.de": "B"}, {"A.de": SPORT, "B.de": COOKING}))
    index = lineup_epg.write(str(src), dst, [("A.de", "A", ""), ("B.de", "B", "")])
    args = dict(now=NOW.timestamp(), limit=4, stream_id=1, archive_days=0, tz=None)
    assert len(lineup_epg.listings(dst, index["a.de"], epg_id="A.de", **args)) == 4
    assert lineup_epg.listings(dst, index["b.de"], epg_id="A.de", **args) == []  # Index passt nicht zur Datei


def test_fresh_install_does_not_load_the_old_report_every_run(tmp_path, monkeypatch):
    src = xmltv({"E4.uk": "E4"}, {"E4.uk": COOKING})
    build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk")])
    build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk")])
    loaded = []
    real = engine._load
    monkeypatch.setattr(engine, "_load", lambda p: loaded.append(p) or real(p))
    stats, _ = build(tmp_path, [src], [chan(1, "UK: E4", "E4.uk")])
    assert not any(p.endswith("report.json") for p in loaded) and "corrections" not in stats


def _late(hours, titles=SPORT + COOKING):
    return _src([_prog("e4.uk", ts(h + hours), ts(h + hours + 1), t) for h, t in enumerate(titles)])


def test_source_with_wrong_time_zone_is_outvoted(tmp_path):
    good = _late(0)
    _, rep = build(tmp_path, [_late(1), good, good.replace(b"</tv>", b"<!-- -->" + _prog("e4.uk", ts(8), ts(9), "Neu").encode() + b"</tv>")],
                   [chan(1, "UK: E4", "e4.uk")])
    assert [(a, t) for a, _, t in _out(tmp_path)][:2] == [(ts(0), SPORT[0]), (ts(1), SPORT[1])]
    e = rep["epg"]["e4.uk"]
    assert [r[0] for r in e["m"]] == [1, 2] and [(r[0], r[5]) for r in e["r"]] == [(0, "zone")]


def test_wrong_time_zone_never_fills_gaps(tmp_path):
    _, rep = build(tmp_path, [_late(0), _late(2)], [chan(1, "UK: E4", "e4.uk")])
    out = _out(tmp_path)
    assert len(out) == 8 and out[0][0] == ts(0)  # keine zweite, verschobene Fassung am Ende
    assert rep["epg"]["e4.uk"]["c"] != "conflict"


def test_fixed_event_slot_keeps_its_epg_after_a_rename():
    res = build_live([{"id": 10, "name": "DE: MAGENTA SPORT PPV 3", "cat": "1"}], [["1", "DE| MAGENTA SPORT PPV"]],
                     rows={"10": "sport3.de"}, epg_has={"sport3.de"}, epg_real={"sport3.de"}, quality={},
                     cfg={"countries": ["de"]}, ids={}, cat_ids={}, now=NOW,
                     run_names={"10": "DE: MAGENTA SPORT PPV 3: Bayern - Ulm"})
    assert [s["epg"] for s in res["streams"]] == ["sport3.de"]
