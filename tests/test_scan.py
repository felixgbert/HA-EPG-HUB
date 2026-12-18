"""Tests fuer den Byte-Scanner (scan.py): muss dieselben Sendungen liefern wie ein XML-Parser - in jeder
Dateiform (nach Kanal oder nach Zeit sortiert, Bloecke ueber Puffergrenzen, andere Zeichensaetze)."""
import io
import random
import xml.etree.ElementTree as ET

import pytest

from xtream_epg import scan
from xtream_epg.scan import (BlockChecker, ChannelFilter, Utf8Reader, clean_block, scan_channels, scan_programmes,
                             set_attrs, tag_times, title_of)


def _prog(cid: str, i: int, extra: str = "") -> str:
    return (f'<programme start="2026121{i % 10}120000 +0000" stop="2026121{i % 10}130000 +0000" channel="{cid}"{extra}>'
            f'\n    <title lang="de">Titel {i} &amp; mehr</title>\n    <desc>Text {"x" * (i % 50)}</desc>\n</programme>\n')


def _doc(progs: list[str], channels: list[str] = ()) -> bytes:
    head = '<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n'
    chans = "".join(f'<channel id="{c}"><display-name>{c}</display-name></channel>\n' for c in channels)
    return (head + chans + "".join(progs) + "</tv>\n").encode()


def _reference(data: bytes, wanted: set[str]) -> list[tuple[str, str]]:
    """Was ein XML-Parser liefert: (Kanal, Titel) der gesuchten Sendungen in Datei-Reihenfolge."""
    root = ET.fromstring(data)
    return [(p.get("channel").lower(), p.findtext("title")) for p in root.iter("programme")
            if p.get("channel").lower() in wanted]


def _scanned(data: bytes, wanted: set[str]) -> list[tuple[str, str]]:
    return [(cid, title_of(block)) for cid, _tag, block in scan_programmes(Utf8Reader(io.BytesIO(data)),
                                                                         ChannelFilter(wanted))]


@pytest.fixture
def small_chunks(monkeypatch):
    """Winzige Lesebloecke: jeder Eintrag liegt irgendwann ueber einer Puffergrenze."""
    monkeypatch.setattr(scan, "CHUNK", 97)


@pytest.mark.parametrize("order", ["by_channel", "by_time"])
def test_scanner_matches_parser(order, small_chunks):
    rnd = random.Random(7)
    chans = [f"K{i}.de" for i in range(40)]
    progs = [(c, i) for c in chans for i in range(30)]
    if order == "by_time":
        progs.sort(key=lambda p: (p[1], p[0]))
    data = _doc([_prog(c, i) for c, i in progs], chans)
    for _ in range(5):
        wanted = {c.lower() for c in rnd.sample(chans, 7)}
        assert _scanned(data, wanted) == _reference(data, wanted)


def test_scanner_counts_every_programme_also_when_jumping():
    chans = [f"K{i}.de" for i in range(30)]
    data = _doc([_prog(c, i) for c in chans for i in range(50)])
    seen = []
    list(scan_programmes(Utf8Reader(io.BytesIO(data)), ChannelFilter({"k3.de"}), seen.append))
    assert seen[-1] == 30 * 50


def test_jump_never_skips_a_wanted_programme_inside_a_foreign_run():
    """Ein gesuchter Kanal mitten im Block eines fremden Kanals darf nicht uebersprungen werden."""
    progs = [_prog("A.de", i) for i in range(20)]
    progs.insert(10, _prog("B.de", 99))
    data = _doc(progs)
    assert _scanned(data, {"b.de"}) == [("b.de", "Titel 99 & mehr")]


def test_scanner_attribute_edge_cases(small_chunks):
    progs = [
        "<programme channel='Q.de' start='20261218120000 +0000' stop='20261218130000 +0000'><title>Einfach</title></programme>",
        '<programme start="20261218120000 +0000" channel="AT&amp;T.us" note="a > b"><title>Entity</title></programme>',
        '<programme channel="Leer.de" start="20261218120000 +0000"/>',
        '<programmes>kein Programm</programmes>',
        '<programme channel="X.de" start="20261218140000 +0000"><title><![CDATA[A <b> B]]></title></programme>',
    ]
    data = _doc(progs)
    got = [(cid, tag, block) for cid, tag, block in
           scan_programmes(Utf8Reader(io.BytesIO(data)), ChannelFilter({"q.de", "at&t.us", "leer.de", "x.de"}))]
    assert [g[0] for g in got] == ["q.de", "at&t.us", "leer.de", "x.de"]
    assert title_of(got[0][2]) == "Einfach" and title_of(got[1][2]) == "Entity" and title_of(got[3][2]) == "A <b> B"
    assert tag_times(got[0][1]) == (b"20261218120000 +0000", b"20261218130000 +0000")
    assert tag_times(got[2][1]) == (b"20261218120000 +0000", None)


def test_truncated_file_yields_complete_programmes_only():
    data = _doc([_prog("A.de", i) for i in range(10)])
    cut = data[: data.index(b"Titel 7")]
    assert [t for _c, t in _scanned(cut, {"a.de"})] == [f"Titel {i} & mehr" for i in range(7)]


def test_latin1_source_is_transcoded():
    text = ('<?xml version="1.0" encoding="ISO-8859-1"?><tv><programme channel="A.de" start="20261218120000 +0000">'
            '<title>Mädchen für alles</title></programme></tv>')
    got = list(scan_programmes(Utf8Reader(io.BytesIO(text.encode("latin-1"))), ChannelFilter({"a.de"})))
    assert title_of(got[0][2]) == "Mädchen für alles"


def test_clean_and_check_blocks():
    checker = BlockChecker()
    raw = ('<programme channel="A">\n  <title>Bad\x0b &nbsp; Ok &amp; &#228;</title>\n'
           + "".join(f'  <rating system="S{i}">\n    <value>{i}</value>\n  </rating>\n' for i in range(5))
           + '  <icon src="x.jpg"/>\n</programme>').encode()
    out = clean_block(raw, compact=True)
    assert checker.ok(out)
    elem = ET.fromstring(out)
    assert elem.findtext("title") == "Bad &nbsp; Ok & ä"  # undefinierte Entity bleibt als Text sichtbar
    assert len(elem.findall("rating")) == 1 and elem.find("rating").get("system") == "S0"
    assert elem.find("icon").get("src") == "x.jpg" and b"\n" not in out
    assert not checker.ok(b'<programme channel="A"><title>offen</programme>')
    assert checker.ok(b'<programme channel="B"><title>wieder gut</title></programme>')  # Pruefer erholt sich
    assert checker.bad == 1


def test_set_attrs_rewrites_only_given_values():
    tag = b'<programme start="1" stop="2" channel="old" clumpidx="0/1">'
    assert set_attrs(tag, {b"channel": b"new", b"start": b"9"}) == \
        b'<programme start="9" stop="2" channel="new" clumpidx="0/1">'


@pytest.mark.parametrize("interleaved", [False, True])
def test_scan_channels(interleaved, small_chunks):
    chans = [f"K{i}.de" for i in range(5)]
    if interleaved:
        body = "".join(f'<channel id="{c}"><display-name>{c}</display-name></channel>' + _prog(c, 1) for c in chans)
    else:
        body = "".join(f'<channel id="{c}"><display-name>{c}</display-name></channel>' for c in chans)
        body += "".join(_prog("K0.de", i) for i in range(30))
        body += '<channel id="Spaet.de"/>'  # nach vielen Sendungen: gilt als Ende der Kanalliste
    data = ('<?xml version="1.0"?><tv>' + body + "</tv>").encode()
    ids = [ET.fromstring(b).get("id") for b in scan_channels(Utf8Reader(io.BytesIO(data)), stop_after=10)]
    assert ids == chans
    full = [ET.fromstring(b).get("id") for b in scan_channels(Utf8Reader(io.BytesIO(data)))]
    assert full == chans + ([] if interleaved else ["Spaet.de"])
