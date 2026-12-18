"""Tests fuer Kandidatensuche, Mehrheitsentscheid und den kompletten Build."""
import gzip
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import pytest

from xtream_epg.consensus import agree, titles_match
from xtream_epg.engine import run_build
from xtream_epg.matcher import classify, name_keys, normalize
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


# ---------- Reale Namensformate grosser Anbieter ----------
@pytest.mark.parametrize("name", [
    "DE: RTL HD", "|DE| RTL", "[DE] RTL", "DE ▎ RTL", "┃DE┃ RTL ᴴᴰ", "DE ★ RTL", "DE ➤ RTL",
    "4K | DE | RTL", "VIP DE: RTL", "VIP|DE| RTL HEVC", "𝐃𝐄: RTL", "DE - RTL", "DE• RTL", "RTL (DE)",
    "RTL [Backup]", "RTL FHD 1080p", "RTL Germany",
])
def test_prefix_formats(name):
    assert "rtl" in name_keys(name)


@pytest.mark.parametrize("name,expected", [
    ("BR Fernsehen", "brfernsehen"),  # BR ohne Trennzeichen ist kein Laender-Praefix
    ("UHD 1", "uhd1"),                # Qualitaetswort ist hier der Sendername
    ("EX-YU: HRT 1", "hrt1"),
    ("RTL: Live", "rtllive"),
])
def test_prefix_not_overstripped(name, expected):
    assert name_keys(name)[0] == expected


@pytest.mark.parametrize("name,kind", [
    ("##### SPORTS #####", "header"), ("★★★ DEUTSCHLAND ★★★", "header"), ("-- RTL GROUP --", "header"),
    ("DE ▎ ", "header"), ("DE: DAZN EVENT 12", "event"), ("PPV 05: UFC", "event"), ("24/7 Simpsons", "event"),
    ("DE: Sky Sport 1", "channel"), ("Eventim TV", "channel"),
])
def test_classify(name, kind):
    assert classify(name) == kind


def test_junk_epg_ids_do_not_merge_channels(tmp_path):
    s0 = xmltv({"rtl.de": "RTL", "zdf.de": "ZDF"}, {"rtl.de": ["A"], "zdf.de": ["B"]})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: RTL", "null"), chan(2, "DE: ZDF", "null")])
    assert [c["out"] for c in rep["channels"]] == ["rtl.de", "zdf.de"]


def test_headers_and_excluded_categories(tmp_path):
    s0 = xmltv({"rtl.de": "RTL"}, {"rtl.de": ["A"]})
    srcs = [{"name": "s0", "path": str(tmp_path / "s0.xml"), "order": 0}]
    (tmp_path / "s0.xml").write_bytes(s0)
    channels = [chan(1, "##### DE #####"), chan(2, "DE: RTL"), chan(3, "AR: Al Jazeera", cat="9"),
                chan(4, "DE: DAZN EVENT 3")]
    stats = run_build(channels=channels, sources=srcs, overrides={}, opts={}, out_path=str(tmp_path / "o.xml"),
                      gz_path=str(tmp_path / "o.gz"), report_path=str(tmp_path / "r.json"),
                      categories=[["1", "DE"], ["9", "Arabic"]], excluded_categories={"9"}, now=NOW)
    rep = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert [c["k"] for c in rep["channels"]] == ["header", "channel", "excluded", "event"]
    assert stats["excluded_channels"] == 1 and stats["header_channels"] == 1
    assert stats["relevant_channels"] == 1 and stats["coverage"] == 100.0  # Event zaehlt nicht mit
    out = (tmp_path / "o.xml").read_text(encoding="utf-8")
    assert "#####" not in out and "Al Jazeera" not in out


def test_timezone_shifted_source_still_agrees():
    a = [(0, "Fussball"), (3600, "Tennis"), (7200, "Golf")]
    b = [(t - 3600, title) for t, title in a]  # Quelle mit falscher Zeitzone
    assert agree(a, b)
    assert not agree(a, [(t - 3600, x) for (t, _), x in zip(a, ["Kochen", "Backen", "Grillen"])])


def test_suggestions_for_unmatched(tmp_path):
    s0 = xmltv({"RTL.Crime.de": "RTL Crime", "rtl.de": "RTL", "kochen.de": "Koch TV"}, {"rtl.de": ["A"]})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: RTL Crime TV")])  # 0.89 < Fuzzy-Schwelle 0.90
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["c"] == "none" and "rtlcrimetv" in e["q"]
    assert e["s"][0][1] == "RTL.Crime.de" and e["s"][0][3] >= 0.85
    assert all(s[1] != "kochen.de" for s in e["s"])


def test_duplicate_programme_entries_do_not_break_agreement(tmp_path):
    dup = xmltv({"a.de": "Sender"}, {"a.de": SPORT}).replace(b"<tv>", b"<tv>" + (
        f'<programme channel="a.de" start="{ts(0)}" stop="{ts(1)}"><title>Fussball Live</title></programme>').encode(), 1)
    s1 = xmltv({"b.de": "Sender"}, {"b.de": SPORT})
    _, rep = build(tmp_path, [dup, s1], [chan(1, "Sender")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["c"] == "consensus" and len(e["m"]) == 2


def test_debug_report(tmp_path):
    s0 = xmltv({"wrong.a": "Sport Eins", "rtl.de": "RTL"}, {"wrong.a": COOKING, "rtl.de": ["A", "B", "C"]})
    s1 = xmltv({"sport1.b": "Sport Eins", "rtl.x": "RTL"}, {"sport1.b": SPORT, "rtl.x": ["X", "Y", "Z"]})
    srcs = []
    for i, d in enumerate([s0, s1]):
        (tmp_path / f"s{i}.xml").write_bytes(d)
        srcs.append({"name": f"s{i}", "path": str(tmp_path / f"s{i}.xml"), "order": i,
                     "kind": "provider" if i == 0 else "url",
                     "source": "http://secret-host:8080/xmltv.php?***" if i == 0 else "https://epg.example/de.xml"})
    chs = [chan(1, "DE ▎ Sport Eins"), chan(2, "DE: RTL"), chan(3, "XY ⟫ Gibtsnicht"), chan(4, "##### X #####")]
    run_build(channels=chs, sources=srcs, overrides={}, opts={"fuzzy": True}, out_path=str(tmp_path / "o.xml"),
              gz_path=str(tmp_path / "o.gz"), report_path=str(tmp_path / "r.json"), categories=[["1", "DE"]],
              now=NOW, debug_path=str(tmp_path / "debug.md"), meta={"version": "9.9"})
    text = (tmp_path / "debug.md").read_text(encoding="utf-8")
    for section in ("## Zusammenfassung", "## Quellen", "## Kategorien", "Musteranalyse", "## Stichprobe ohne Treffer",
                    "## Konflikte", "## Leere Treffer"):
        assert section in text
    assert "Gibtsnicht" in text and "AA ⟫ AAAA" in text  # unbekanntes Praefix-Format sichtbar
    assert "Version 9.9" in text and "Phasen (s): index=" in text
    assert "secret-host" not in text  # Anbieter-URL wird nicht ausgegeben
    assert "https://epg.example/de.xml" in text  # oeffentliche Quellen schon
