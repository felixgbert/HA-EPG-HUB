"""Tests fuer Kandidatensuche, Mehrheitsentscheid und den kompletten Build."""
import gzip
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import pytest

from xtream_epg.consensus import agree, titles_match
from xtream_epg.engine import run_build
from xtream_epg.matcher import name_keys, normalize
from xtream_epg.util import redact_url

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def ts(hours: float) -> str:
    return (NOW + timedelta(hours=hours)).strftime("%Y%m%d%H%M%S +0000")


def xmltv(channels: dict[str, str], programmes: dict[str, list[str]], gz: bool = False) -> bytes:
    """channels: id -> display-name; programmes: id -> Titel ab jetzt, je 1 h."""
    parts = ['<?xml version="1.0" encoding="UTF-8"?><tv>']
    for cid, name in channels.items():
        parts.append(f'<channel id="{cid}"><display-name>{name}</display-name></channel>')
    for cid, titles in programmes.items():
        for i, t in enumerate(titles):
            parts.append(f'<programme channel="{cid}" start="{ts(i)}" stop="{ts(i + 1)}"><title>{t}</title></programme>')
    parts.append("</tv>")
    data = "".join(parts).encode()
    return gzip.compress(data) if gz else data


SPORT = ["Fussball Live", "Tennis", "Golf", "Formel 1"]
COOKING = ["Kochen mit Max", "Backen", "Grillen", "Kochen 2"]


def build(tmp_path, sources: list[bytes], channels: list[dict], overrides=None):
    srcs = []
    for i, data in enumerate(sources):
        p = tmp_path / f"s{i}.xml"
        p.write_bytes(data)
        srcs.append({"name": f"s{i}", "path": str(p), "order": i})
    stats = run_build(
        channels=channels, sources=srcs, overrides=overrides or {}, opts={},
        out_path=str(tmp_path / "out.xml"), gz_path=str(tmp_path / "out.gz"),
        report_path=str(tmp_path / "report.json"), categories=[["1", "Test"]], now=NOW,
    )
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    return stats, report


def chan(i, name, epg="", cat="1"):
    return {"id": i, "name": name, "epg": epg, "cat": cat}


# ---------- Normalisierung / Vergleich ----------
def test_normalize_and_keys():
    assert normalize("DE: Das Erste HD") == normalize("|DE| Das Erste FHD") == "daserste"
    assert normalize("ZDF ᴴᴰ") == "zdf"
    assert normalize("RTL 1080p") == "rtl"
    assert name_keys("RTL Germany") == ["rtlgermany", "rtl"]


def test_title_and_agreement():
    assert titles_match("Tagesschau", "Tagesschau 20 Uhr")
    assert not titles_match("Tagesschau", "Kochen")
    a = [(0, "Fussball"), (3600, "Tennis"), (7200, "Golf")]
    assert agree(a, [(60, "Fussball"), (3600, "Tennis"), (7200, "Golf")])
    assert not agree(a, [(0, "Kochen"), (3600, "Backen"), (7200, "Grillen")])  # nur gleiche Zeiten reicht nicht
    assert not agree(a, [])


# ---------- Mehrheitsentscheid ----------
def test_majority_wins_over_priority(tmp_path):
    """Quelle 0 (hoechste Prioritaet) liefert per Name den falschen Sender, Quellen 1+2 sind sich einig."""
    s0 = xmltv({"wrong.a": "Sport Eins"}, {"wrong.a": COOKING})
    s1 = xmltv({"sport1.b": "Sport Eins"}, {"sport1.b": SPORT})
    s2 = xmltv({"sporteins.c": "Sport Eins HD"}, {"sporteins.c": SPORT})
    stats, rep = build(tmp_path, [s0, s1, s2], [chan(1, "DE: Sport Eins")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["sport1.b", "sporteins.c"]
    assert [(r[1], r[5]) for r in e["r"]] == [("wrong.a", "disagree")]
    assert e["c"] == "consensus" and e["v"] == [2, 3]
    out = (tmp_path / "out.xml").read_text(encoding="utf-8")
    assert "Fussball Live" in out and "Kochen" not in out


def test_empty_source_is_skipped(tmp_path):
    s0 = xmltv({"ard.de": "Das Erste"}, {})  # Kanal vorhanden, Programm leer
    s1 = xmltv({"daserste.x": "Das Erste"}, {"daserste.x": ["Tagesschau", "Wetter", "Krimi"]})
    stats, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Das Erste HD", "ard.de")])
    e = rep["epg"]["ard.de"]
    assert [m[1] for m in e["m"]] == ["daserste.x"]
    assert e["r"][0][1] == "ard.de" and e["r"][0][5] == "empty"
    assert stats["with_epg"] == 1 and stats["sources"][0]["empty_hits"] == 1


def test_same_source_alternatives_resolved_by_other_source(tmp_path):
    """Name passt in Quelle 0 auf zwei IDs (Land-Hinweis zeigt auf .de); Quelle 1 bestaetigt die .at-Variante."""
    s0 = xmltv({"sky1.de": "Sky Sport 1", "sky1.at": "Sky Sport 1"}, {"sky1.de": COOKING, "sky1.at": SPORT})
    s1 = xmltv({"skysport1.x": "Sky Sport 1"}, {"skysport1.x": SPORT})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Sky Sport 1")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["sky1.at", "skysport1.x"]
    assert e["c"] == "consensus"


def test_conflict_tie_uses_method_rank(tmp_path):
    s0 = xmltv({"x.de": "Kanal X"}, {"x.de": COOKING})
    s1 = xmltv({"kanalx.uk": "Kanal X"}, {"kanalx.uk": SPORT})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "Kanal X", "kanalx.uk")])
    e = rep["epg"]["kanalx.uk"]
    assert e["c"] == "conflict" and e["m"][0][1] == "kanalx.uk"  # EPG-ID schlaegt Name


def test_override_wins_even_against_majority(tmp_path):
    s0 = xmltv({"a": "Sender"}, {"a": SPORT})
    s1 = xmltv({"b": "Sender"}, {"b": SPORT})
    s2 = xmltv({"c": "Anders"}, {"c": COOKING})
    _, rep = build(tmp_path, [s0, s1, s2], [chan(1, "Sender")], overrides={"sender": "c"})
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["c"] == "override" and e["m"][0][1] == "c"


def test_unmatched_and_grouping(tmp_path):
    s0 = xmltv({"zdf.de": "ZDF"}, {"zdf.de": ["heute"]})
    channels = [chan(1, "DE: ZDF HD"), chan(2, "DE: ZDF FHD"), chan(3, "Gibtsnicht TV")]
    stats, rep = build(tmp_path, [s0], channels)
    outs = [c["out"] for c in rep["channels"]]
    assert outs[0] == outs[1] == "zdf.de"  # gleiche Gruppe
    assert rep["epg"][outs[2]]["c"] == "none"
    assert stats["unique_channels"] == 2 and stats["unmatched_count"] == 1


def test_output_is_valid_xml_with_control_chars(tmp_path):
    s0 = xmltv({"a.de": "Sender A"}, {"a.de": ["Show"]}, gz=True)
    build(tmp_path, [s0], [chan(1, "Sender A\x01 <&>", "a.de")])
    root = ET.parse(tmp_path / "out.xml").getroot()
    assert root.find("channel").get("id") == "a.de"
    assert len(root.findall("programme")) == 1
    with gzip.open(tmp_path / "out.gz") as fh:
        assert ET.parse(fh).getroot().tag == "tv"
    assert not list(tmp_path.glob("*.tmp"))  # keine Temp-Reste


def test_redact_url_hides_credentials():
    assert redact_url("http://u:p@host:8080/xmltv.php?username=u&password=p") == "http://host:8080/xmltv.php?***"


@pytest.mark.parametrize("bad", ["<!DOCTYPE x [<!ENTITY a 'b'>]><tv>&a;</tv>"])
def test_entities_rejected(tmp_path, bad):
    """defusedxml: Entity-Definitionen werden abgelehnt, der Build bricht nicht ab."""
    stats, _ = build(tmp_path, [bad.encode()], [chan(1, "X")])
    assert stats["programmes"] == 0
