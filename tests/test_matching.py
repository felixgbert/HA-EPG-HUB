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


def build(tmp_path, sources: list[bytes], channels: list[dict], overrides=None, provider: int | None = None):
    """provider: Index der Quelle, die als Anbieter-EPG gilt."""
    srcs = []
    for i, data in enumerate(sources):
        p = tmp_path / f"s{i}.xml"
        p.write_bytes(data)
        srcs.append({"name": f"s{i}", "path": str(p), "order": i, **({"kind": "provider"} if i == provider else {})})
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


def test_only_top_five_sources_vote(tmp_path):
    """7 Quellen finden den Kanal: abgestimmt wird nur von den 5 mit hoechster Prioritaet (3:2 statt 3:4)."""
    srcs = [xmltv({f"s{i}.x": "Sport Eins"}, {f"s{i}.x": SPORT if i < 3 else COOKING}) for i in range(7)]
    _, rep = build(tmp_path, srcs, [chan(1, "DE: Sport Eins")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["s0.x", "s1.x", "s2.x"]
    assert e["c"] == "consensus" and e["v"] == [3, 5]
    assert {r[1] for r in e["r"] if r[5] == "disagree"} == {"s3.x", "s4.x", "s5.x", "s6.x"}


def test_empty_source_is_skipped(tmp_path):
    s0 = xmltv({"ard.de": "Das Erste"}, {})  # Kanal vorhanden, Programm leer
    s1 = xmltv({"daserste.x": "Das Erste"}, {"daserste.x": ["Tagesschau", "Wetter", "Krimi"]})
    stats, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Das Erste HD", "ard.de")])
    e = rep["epg"]["ard.de"]
    assert [m[1] for m in e["m"]] == ["daserste.x"]
    assert e["r"][0][1] == "ard.de" and e["r"][0][5] == "empty"
    assert stats["with_epg"] == 1 and stats["sources"][0]["empty_hits"] == 1


def test_same_source_alternatives_resolved_by_other_source(tmp_path):
    """Name passt in Quelle 0 auf zwei IDs. Das Land des Senders entscheidet, auch wenn eine Quelle ohne Landesangabe die
    .at-Variante bestaetigt (bis 2.9 gewann die Mehrheit und der deutsche Sender bekam das oesterreichische Programm).
    Ohne eigenes Land in den Quellen entscheidet weiter die Mehrheit."""
    s0 = xmltv({"sky1.de": "Sky Sport 1", "sky1.at": "Sky Sport 1"}, {"sky1.de": COOKING, "sky1.at": SPORT})
    s1 = xmltv({"skysport1.x": "Sky Sport 1"}, {"skysport1.x": SPORT})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Sky Sport 1")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["sky1.de"] and e["c"] == "conflict"  # im Panel sichtbar
    s0 = xmltv({"sky1.ch": "Sky Sport 1", "sky1.at": "Sky Sport 1"}, {"sky1.ch": COOKING, "sky1.at": SPORT})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Sky Sport 1")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["sky1.at", "skysport1.x"]
    assert e["c"] == "consensus"


def test_conflict_tie_uses_method_rank(tmp_path):
    s0 = xmltv({"x.tv": "Kanal X"}, {"x.tv": COOKING})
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
    _, rep = build(tmp_path, [s0], [chan(1, "DE: RTL Crime XL")])  # 0.89 < Fuzzy-Schwelle 0.90
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["c"] == "none" and "rtlcrimexl" in e["q"]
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


# ---------- v0.6: Kuerzel, Tags, Muell-IDs, Platzhalter, Kopien, Spiegel ----------
@pytest.mark.parametrize("name,expected", [
    ("JOYN: ZDF ᴿᴬᵂ", "zdf"),
    ("AT&T: 123 GO! ᴿᴬᵂ", "123go"),            # AT&T ist kein Oesterreich-Praefix
    ("PL VIP: TVP 1 ᴿᴬᵂ", "tvp1"),
    ("PLAY+: CANAL+ ACTION ᴿᴬᵂ", "canalplusaction"),
    ("TV: WCBS NEW YORK ᶜᶦᵗʸ ᴿᴬᵂ", "wcbsnewyork"),  # hochgestellte Tags komplett weg
    ("GOLD: TRT 3 SPOR ʜᴅ", "trt3spor"),        # Kapitaelchen-HD
    ("NM: beIN SP⚽RTS NEWS ᴴᴰ", "beinsportsnews"),
    ("RTL: Live", "rtllive"),                   # nur Allerweltswort uebrig -> Kuerzel bleibt
    ("Akte: X", "aktex"),                       # Kleinbuchstaben -> kein Kuerzel
])
def test_provider_tags_stripped(name, expected):
    assert name_keys(name)[0] == expected


def test_extra_key_variants():
    assert "48hours" in name_keys("PLUTO - 48 Hours")
    assert name_keys("PK: GEO TV (NA)") == ["geotvna", "geotv", "geo"]  # "geo": schwache Variante (Fuellwort)


def test_category_country_hint_and_tag(tmp_path):
    """'PRIME: 3SAT' ohne Land im Namen: Kategorie 'DE| PRIME' liefert den Hinweis -> .de vor .at."""
    s0 = xmltv({"3sat.at": "3sat", "3sat.de": "3sat"}, {"3sat.at": SPORT, "3sat.de": SPORT})
    p = tmp_path / "s0.xml"
    p.write_bytes(s0)
    run_build(channels=[{"id": 1, "name": "PRIME: 3SAT ᴿᴬᵂ", "epg": "", "cat": "7"}],
              sources=[{"name": "s0", "path": str(p)}], overrides={}, opts={},
              out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"),
              report_path=str(tmp_path / "r.json"), categories=[["7", "DE| PRIME ᴿᴬᵂ ⁶⁰ᶠᵖˢ"]], now=NOW)
    rep = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["m"][0][1] == "3sat.de"


def test_shared_provider_id_is_ignored(tmp_path):
    """Anbieter vergibt 'TS' fuer voellig verschiedene Sender -> nicht zu einem Kanal verschmelzen."""
    names = ["CNN International", "Al Jazeera", "ONE", "France 24", "History"]
    s0 = xmltv({"TS": "TimeShift", "cnn.x": "CNN International", "one.x": "ONE"},
               {"TS": ["TimeShift 12", "TimeShift 13"], "cnn.x": SPORT, "one.x": COOKING})
    _, rep = build(tmp_path, [s0], [chan(i, f"WOW: {n}", "TS") for i, n in enumerate(names)])
    outs = {r["out"] for r in rep["channels"]}
    assert len(outs) == 5 and "TS" not in outs
    assert rep["epg"]["cnn.x"]["m"][0][1] == "cnn.x"


def test_placeholder_programme_counts_as_empty(tmp_path):
    s0 = xmltv({"classica.a": "Classica"}, {"classica.a": ["No Data", "No Data", "No Data"]})
    s1 = xmltv({"classica.b": "Classica"}, {"classica.b": ["Verdi", "Mahler", "Bach"]})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "DE: Classica")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["classica.b"]
    assert [(r[1], r[5]) for r in e["r"]] == [("classica.a", "placeholder")]


def test_copied_programme_in_source_is_rejected(tmp_path):
    """Eine Quelle liefert fuer 3 verschiedene Sender dasselbe Programm -> Fuellmaterial, zaehlt nicht."""
    filler = ["Mañaneros 360", "Telediario 1", "Deportes 1"]
    s0 = xmltv({"rt.es": "RT France", "euro3.es": "Eurosport 3", "classica.es": "Classica"},
               {"rt.es": filler, "euro3.es": filler, "classica.es": filler})
    s1 = xmltv({"classica.x": "Classica"}, {"classica.x": ["Verdi", "Mahler", "Bach"]})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "ES: RT France"), chan(2, "ES: Eurosport 3"),
                                        chan(3, "ES: Classica")])
    by_name = {r["name"]: rep["epg"][r["out"]] for r in rep["channels"]}
    assert [m[1] for m in by_name["ES: Classica"]["m"]] == ["classica.x"]
    assert by_name["ES: RT France"]["m"] == []  # nur Kopie vorhanden -> lieber kein als falsches EPG
    out = (tmp_path / "out.xml").read_text(encoding="utf-8")
    assert "Telediario" not in out


def test_mirrored_sources_count_once(tmp_path):
    """Zwei Spiegel derselben Datei (gleiche ID, gleiche Daten) duerfen eine unabhaengige Quelle nicht ueberstimmen."""
    mirror = xmltv({"classica.tv": "Classica"}, {"classica.tv": COOKING})
    other = xmltv({"classica.es": "Classica"}, {"classica.es": SPORT})
    _, rep = build(tmp_path, [mirror, mirror, other], [chan(1, "Classica", "classica.es")])
    e = rep["epg"]["classica.es"]
    assert e["v"] == [1, 2] and e["c"] == "conflict"
    assert e["m"][0][1] == "classica.es"  # Gleichstand -> EPG-ID des Anbieters (Methode 'id') gewinnt


def test_extra_entries_do_not_break_agreement():
    a = [(0, "Bob Esponja"), (1500, "Bob Esponja"), (1740, "Bob Esponja"), (3300, "Una casa de locos"),
         (5100, "Una casa de locos"), (6900, "Peppa")]
    b = [(1500, "Bob Esponja T13 E15"), (3300, "Una casa de locos T5"), (5100, "Una casa de locos T4")]
    assert agree(a, b) and agree(b, a)


# ---------- v0.6 Runde 2: Regionalfenster, Sendepause, PPV ----------
def test_family_and_variants():
    from xtream_epg.matcher import family
    assert family("WDR Bonn") == family("DE - WDR Dortmund") == "wdr"
    assert family("PLUTO - NBC News Now") == "nbc"
    assert family("US: CBS (WCBS) NEW YORK") == "cbs"
    assert "swrbw" in name_keys("JOYN: SWR BADEN-WÜRTTEMBERG ᴿᴬᵂ")
    assert "magentasport1" in name_keys("DE: MAGENTA SPORT PPV 1")


def test_regional_variants_are_not_copies(tmp_path):
    """WDR-Regionalfenster senden meist dasselbe - das ist kein Fuellmaterial."""
    same = ["Watzmann ermittelt", "WDR aktuell", "Lokalzeit"]
    s0 = xmltv({"wdrbonn.de": "WDR Bonn", "wdrdo.de": "WDR Dortmund", "wdrdu.de": "WDR Duisburg"},
               {"wdrbonn.de": same, "wdrdo.de": same, "wdrdu.de": same})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: WDR Bonn"), chan(2, "DE: WDR Dortmund"), chan(3, "DE: WDR Duisburg")])
    assert all(rep["epg"][r["out"]]["m"] for r in rep["channels"])


def test_sendepause_does_not_merge_channels():
    from xtream_epg.consensus import agree
    a = [(0, "Sendepause"), (14400, "Sendepause"), (28800, "Sendepause")]
    assert not agree(a, list(a))  # nur Sendepausen sind kein Beleg fuer denselben Sender


def test_real_programme_wins_tie_against_sendepause(tmp_path):
    s0 = xmltv({"bl3.a": "Sky Sport Bundesliga 3"}, {"bl3.a": ["Sendepause", "Sendepause", "Sendepause"]})
    s1 = xmltv({"bl3.b": "Sky Sport Bundesliga 3"}, {"bl3.b": ["Es folgt", "Live 2. BL", "Bundesliga Highlights"]})
    _, rep = build(tmp_path, [s0, s1], [chan(1, "WOW: SKY SPORT BUNDESLIGA 3")])
    assert rep["epg"][rep["channels"][0]["out"]]["m"][0][1] == "bl3.b"


def test_event_gets_suggestions(tmp_path):
    s0 = xmltv({"magenta1.de": "MagentaSport Bundesliga Event"}, {"magenta1.de": SPORT})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: MAGENTA PPV 01 BUNDESLIGA")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert rep["channels"][0]["k"] == "event" and (e["m"] or e["s"])


# ---------- v0.7: Magenta-Alias, Landesvorrang, Quellen-Empfehlung, Sport-Paarungen ----------
def test_magenta_sport_matches_myteamtv(tmp_path):
    from xtream_epg.consensus import is_placeholder
    assert "sport1myteamtv" in name_keys("DE: MAGENTA SPORT 1 HD")
    assert is_placeholder("myTeamTV: Momentan kein Programm") and not is_placeholder("Live: 3. Liga")
    s0 = xmltv({"Sport.1.-.myTeamTV.de": "Sport 1 - myTeamTV"},
               {"Sport.1.-.myTeamTV.de": ["myTeamTV: Momentan kein Programm", "Live: 3. Liga", "Live: 3. Liga"]})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: MAGENTA SPORT 1 HD", cat="9")])
    assert rep["epg"][rep["channels"][0]["out"]]["m"][0][1] == "Sport.1.-.myTeamTV.de"


def test_own_country_beats_foreign_real_programme(tmp_path):
    """Sky Sport 6 DE in der Sendepause darf nicht gegen Sky Sport 6 NZ verlieren."""
    s0 = xmltv({"skysport6.de": "Sky Sport 6", "SkySport6.nz": "Sky Sport 6"},
               {"skysport6.de": ["Sendepause", "Sendepause", "Sendepause"],
                "SkySport6.nz": ["Triathlon", "A-League", "Cricket"]})
    _, rep = build(tmp_path, [s0], [chan(1, "DE: SKY SPORT 6 HD", epg="skysport6.de")])
    assert rep["epg"][rep["channels"][0]["out"]]["m"][0][1] == "skysport6.de"


def test_missing_source_catalog(tmp_path):
    from xtream_epg import catalog
    assert "https://iptv-epg.org/files/epg-mx.xml.gz" in catalog.country_urls("mx")
    assert catalog.country_urls("ir") == []
    assert any("epg-sa" in u for u in catalog.country_urls("ar"))  # "AR|" = arabisch, nicht Argentinien
    s0 = xmltv({"rtl.de": "RTL"}, {"rtl.de": SPORT})
    chans = [chan(i, f"MX: CANAL {i}") for i in range(20)] + [chan(99, "DE: RTL")]
    stats, _ = build(tmp_path, [s0], chans)
    gap = stats["missing_sources"][0]
    assert gap["key"] == "mx" and gap["missing"] == 20 and gap["urls"]
    from xtream_epg.engine import _missing_sources
    from xtream_epg.matcher import ProviderChannel
    chans = [ProviderChannel(i, f"MX: CANAL {i}") for i in range(20)]
    res = _missing_sources(chans, ["channel"] * 20, list(range(20)), [f"x{i}" for i in range(20)], set(),
                           [""] * 20, [], [], ["https://iptv-epg.org/files/epg-mx.xml"])
    mx = {u["url"]: u["configured"] for u in res[0]["urls"]}
    assert mx["https://iptv-epg.org/files/epg-mx.xml.gz"]  # .xml eingetragen = .xml.gz-Vorschlag erledigt
    assert not mx["https://epgtalk.com/Latino_guide.xml.gz"]


def test_catalog_services_by_provider():
    """Anbieter-Kategorien bekommen passende Quellen; arabisches beIN auch bei 'BE:'-Kanalnamen."""
    from xtream_epg import catalog
    from xtream_epg.matcher import country_hint, plain_text, split_prefix

    def service(cat, name):
        cc = country_hint(name, "", split_prefix(cat)[0] or "") or ""
        text = plain_text(f"{cat} {name}")
        return next((k for k, _l, rx, scc, _u in catalog.SERVICES if (scc is None or scc == cc) and rx.search(text)),
                    None)

    assert service("AR| BEIN SPORTS ᴮᴱ ⚽", "BE: BEIN SPORTS 1") == "bein_mena"
    assert service("TR| BEIN SPORTS GOLD", "TR: BEIN SPORTS 1") == "bein"
    assert service("DE| JOYN ᴿᴬᵂ", "DE: Joyn Krimi") == "joyn"
    assert service("ES| DAZN ESPAÑA VIP", "ES: DAZN LALIGA") == "dazn_es"
    assert service("AR| OSN ᴮᴱ ᴴᴰ", "OSN: MOVIES ACTION") == "osn"
    assert service("ASIA| YUPP TV EXCLUSIVE ᴿᴬᵂ", "YP: SAKSHI TV") == "yupptv"
    assert service("DE| GENERAL HD/4K", "DE: Das Erste") is None
    urls = {u for _k, _l, _rx, _cc, us in catalog.SERVICES for u in us}
    assert all(u.startswith("https://") for u in urls)


SCOREBOARD = {"events": [
    {"date": "2026-12-18T14:30Z", "competitions": [{"competitors": [
        {"homeAway": "home", "team": {"displayName": "Barcelona", "shortDisplayName": "Barcelona"}},
        {"homeAway": "away", "team": {"displayName": "Real Madrid", "shortDisplayName": "Real Madrid"}}]}]},
    {"date": "2026-12-18T19:30Z", "competitions": [{"competitors": [
        {"homeAway": "home", "team": {"displayName": "Bayern Munich", "shortDisplayName": "Bayern"}},
        {"homeAway": "away", "team": {"displayName": "Werder Bremen", "shortDisplayName": "Bremen"}}]}]},
]}


def _prog(title, start_h, hours=2.0, sub=None):
    e = ET.Element("programme")
    ET.SubElement(e, "title").text = title
    if sub:
        ET.SubElement(e, "sub-title").text = sub
    return e, NOW + timedelta(hours=start_h), NOW + timedelta(hours=start_h + hours)


def test_sports_enricher():
    from xtream_epg.sports import Enricher, parse_scoreboard
    matches = parse_scoreboard(SCOREBOARD)
    assert matches[1].home == "FC Bayern München"  # deutsche Schreibweise
    en = Enricher({"soccer/esp.1": matches[:1], "soccer/ger.1": matches[1:]})
    e, start, stop = _prog("LaLiga - Spieltag 17", 2.25)  # 14:15, Anstoss 14:30
    assert en(e, start, stop)
    assert e.findtext("title") == "Barcelona vs. Real Madrid – LaLiga"
    assert e.findtext("sub-title") == "LaLiga - Spieltag 17"
    e, start, stop = _prog("Live: BL", 7.25)  # Sky-Kurzform, 19:15 -> Anstoss 19:30
    assert en(e, start, stop) and e.findtext("title").endswith("Werder Bremen – Bundesliga")
    e, start, stop = _prog("Live: Bundesliga", 7.5)  # 19:30
    assert en(e, start, stop) and e.findtext("title") == "Live: FC Bayern München vs. Werder Bremen – Bundesliga"
    # unveraendert: Team steht schon drin, Highlights, zu kurz, kein Spiel zur Zeit, 2. Bundesliga
    for title, h, dur in (("Bundesliga: Bayern - Bremen", 7.5, 2), ("Bundesliga Highlights", 7.5, 2),
                          ("Bundesliga", 7.5, 0.5), ("LaLiga", 20, 2), ("2. Bundesliga", 7.5, 2)):
        e, start, stop = _prog(title, h, dur)
        assert not en(e, start, stop), title
        assert e.findtext("title") == title


def test_sports_conference_lists_matches():
    from xtream_epg.sports import Enricher, Match
    ko = NOW + timedelta(hours=3.5)
    ms = [Match(ko, f"Heim {i}", f"Gast {i}") for i in range(3)]
    en = Enricher({"soccer/ger.1": ms})
    e, start, stop = _prog("Bundesliga Konferenz", 3.25, 2.5)
    assert en(e, start, stop)
    assert e.findtext("title") == "Bundesliga Konferenz"
    assert e.findtext("sub-title") == "Heim 0 vs. Gast 0 · Heim 1 vs. Gast 1 · Heim 2 vs. Gast 2"


def test_build_applies_sports_fixtures(tmp_path):
    from xtream_epg.sports import parse_scoreboard
    s0 = xmltv({"dazn1.de": "DAZN 1"}, {"dazn1.de": ["Vorbericht", "Kochen", "LaLiga Spieltag", "Talk"]})
    p = tmp_path / "s0.xml"
    p.write_bytes(s0)
    # Programme je 1 h: "LaLiga Spieltag" 14:00-15:00 ist zu kurz -> nur mit 2 h Laenge umbenennen
    s0 = s0.replace(f'start="{ts(2)}" stop="{ts(3)}"'.encode(), f'start="{ts(2)}" stop="{ts(4)}"'.encode())
    p.write_bytes(s0)
    stats = run_build(
        channels=[chan(1, "DE: DAZN 1", epg="dazn1.de")], sources=[{"name": "s0", "path": str(p), "order": 0}],
        overrides={}, opts={}, out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"),
        report_path=str(tmp_path / "r.json"), now=NOW, fixtures={"soccer/esp.1": parse_scoreboard(SCOREBOARD)[:1]},
        debug_path=str(tmp_path / "d.md"),
    )
    assert stats["sports_enriched"] == 1
    assert "Barcelona vs. Real Madrid – LaLiga" in (tmp_path / "o.xml").read_text(encoding="utf-8")
    rep = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert rep["epg"]["dazn1.de"]["sp"][0][1] == "Barcelona vs. Real Madrid – LaLiga"  # fuers Panel
    dbg = (tmp_path / "d.md").read_text(encoding="utf-8")
    assert "## Kontrollkanaele" in dbg and "sport: " in dbg and "Laenderfremde" in dbg
    assert "Spiele je Liga: esp.1=1" in dbg


def test_every_progress_stage_is_known():
    """Jede gemeldete Phase braucht einen Eintrag in STAGES (sonst KeyError -> Lauf bricht ab)."""
    import ast
    import pathlib
    import re
    pkg = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "xtream_epg"
    src = (pkg / "coordinator.py").read_text(encoding="utf-8")
    stages = ast.literal_eval(re.search(r"STAGES = (\{.*?\})", src, re.S).group(1))
    used = set()
    for f in ("coordinator.py", "engine.py", "xmltv.py", "consensus.py"):
        used |= set(re.findall(r"(?:_set_progress|prog(?:ress)?)\(\s*\"(\w+)\"", (pkg / f).read_text(encoding="utf-8")))
    assert used and used <= set(stages), used - set(stages)
    js = (pkg / "frontend" / "xtream-epg-panel.js").read_text(encoding="utf-8")
    assert all(f"{s}:" in js for s in stages)  # Panel kennt die Beschriftung


def test_foreign_country_does_not_outvote_and_loops_are_filler(tmp_path):
    """DE: DAZN 2 - zwei spanische Quellen mit Endlos-Fuellprogramm duerfen den deutschen Kanal nicht schlagen."""
    from xtream_epg.matcher import is_foreign
    assert is_foreign("de", "DAZN2.es") and not is_foreign("de", "ORF1.at") and not is_foreign("de", "DAZN 2 HD")
    filler = ["Disfruta de DAZN"] * 6
    de = xmltv({"dazn2.de": "DAZN 2"}, {"dazn2.de": ["Darts", "Frauen-Bundesliga", "Darts", "Bundesliga"]})
    es1 = xmltv({"DAZN 2 HD": "DAZN 2"}, {})
    es1 = es1.replace(b"</tv>", b"".join(
        f'<programme channel="DAZN 2 HD" start="{ts(4 * i)}" stop="{ts(4 * i + 4)}"><title>{t}</title></programme>'
        .encode() for i, t in enumerate(filler)) + b"</tv>")
    es2 = xmltv({"DAZN2.es": "DAZN 2"}, {"DAZN2.es": SPORT})
    _, rep = build(tmp_path, [de, es1, es2], [chan(1, "DE: DAZN 2 HD")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["dazn2.de"]
    assert ("placeholder" in [r[5] for r in e["r"]])  # Endlosschleife = Fuellprogramm
    assert e["c"] == "single"  # 1 deutsche Stimme gegen 0 fremde ist keine "Bestaetigung"

    # einzige Quelle ist eine Schleife ("Radio XY" alle 4 h) -> Mindest-EPG bleibt erhalten
    (tmp_path / "solo").mkdir()
    _, rep = build(tmp_path / "solo", [es1], [chan(1, "ES: DAZN 2 HD")])
    assert [m[1] for m in rep["epg"][rep["channels"][0]["out"]]["m"]] == ["DAZN 2 HD"]


def test_sports_skip_reasons():
    from xtream_epg.sports import Enricher, parse_scoreboard
    en = Enricher({"soccer/ger.1": parse_scoreboard(SCOREBOARD)[1:]})
    for title, h, dur in (("Bundesliga 26/27", 1.5, 2), ("Bundesliga Highlights", 7.5, 2), ("Bundesliga", 7.5, 0.5)):
        e, start, stop = _prog(title, h, dur)
        en(e, start, stop)
    assert set(en.skipped) == {"kein Bundesliga-Spiel zur Sendezeit (Wiederholung?)",
                               "Highlights/Magazin/andere Sportart", "kuerzer als 75 min"}


# ---------- Events/PPV: EPG aus dem Kanalnamen ----------
DYN1 = "LIVE | DÄNEMARK - NIEDERLANDE | SPIEL UM PLATZ 5 | Fri 18 Dec 14:50 CET (DE) | 8K EXCLUSIVE | DE: DYN PPV 1"
DISNEY = "NEXT | SAINT JOSEPH'S VS. VILLANOVA | Sun 06 Dec 20:15 CET (DE) | 8K EXCLUSIVE | DE: DISNEY+ PPV 50"


def test_parse_event_names():
    from xtream_epg.events import parse_event
    ev, _ = parse_event(DYN1, NOW)
    assert (ev.title, ev.sub, ev.status, ev.channel) == ("Dänemark - Niederlande", "Spiel um Platz 5", "live", "DE: DYN PPV 1")
    assert ev.start == datetime(2026, 12, 18, 13, 50, tzinfo=timezone.utc)  # 14:50 MEZ
    ev, _ = parse_event(DISNEY, NOW)
    assert ev.title == "Saint Joseph's vs. Villanova" and ev.start.day == 6  # Wochentag "Sun" passt zu 2026
    ev, _ = parse_event("US: NBA 05 | Lakers vs Celtics | Sat Dec 19 7:30PM ET", NOW)
    assert ev.start == datetime(2026, 12, 20, 0, 30, tzinfo=timezone.utc) and ev.title == "Lakers vs Celtics"
    ev, _ = parse_event("DE: DAZN PPV 3: FC Bayern - BVB 19.12. 18:30", NOW)
    assert ev.title == "FC Bayern - BVB" and ev.channel == "DE: DAZN PPV 3"
    ev, _ = parse_event("UFC 310: PANTOJA VS ASAKURA | 2026-12-20 04:00 UTC | UK: SKY PPV", NOW)
    assert ev.title == "UFC 310: Pantoja vs Asakura" and ev.start.hour == 4
    assert parse_event("DE: DYN PPV 4", NOW) == (None, "kein Termin im Namen")
    # Jahreswechsel: im Dezember ist "Sat 02 Jan" im naechsten Jahr
    ev, _ = parse_event("NEXT | A - B | Sat 02 Jan 18:00 CET | DE: PPV 1", NOW)
    assert ev.start.year == 2027


def test_build_generates_event_epg(tmp_path):
    src = xmltv({"zdf.de": "ZDF"}, {"zdf.de": SPORT})
    chans = [chan(1, DYN1, cat="9"), chan(2, DISNEY, cat="9"), chan(3, "DE: DYN PPV 4", cat="9"), chan(4, "DE: ZDF")]
    stats = run_build(
        channels=chans, sources=[{"name": "s0", "path": str(_write(tmp_path, src)), "order": 0}], overrides={}, opts={},
        out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"), report_path=str(tmp_path / "r.json"),
        categories=[["1", "DE| VOLL"], ["9", "DE| DYN PPV"]], now=NOW, debug_path=str(tmp_path / "d.md"),
    )
    assert stats["events_generated"] == 1
    assert stats["events_without"] == {"Termin vorbei": 1, "kein Termin im Namen": 1}
    xml = (tmp_path / "o.xml").read_text(encoding="utf-8")
    assert 'start="20261218135000 +0000" stop="20261218165000 +0000" channel="xtream.1"' in xml
    assert "<title lang=\"de\">Demnächst: Dänemark - Niederlande – Spiel um Platz 5</title>" in xml
    rep = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert rep["epg"]["xtream.1"]["g"][-1][2:] == ["Dänemark - Niederlande – Spiel um Platz 5", "Spiel um Platz 5"]
    assert rep["epg"]["xtream.2"]["x"].startswith("Termin vorbei")
    assert stats["coverage"] == 100.0  # Events zaehlen weiter nicht in die Abdeckung
    assert "## Events/PPV ohne Treffer: 1 mit EPG" in (tmp_path / "d.md").read_text(encoding="utf-8")
    # abschaltbar
    stats = run_build(
        channels=chans, sources=[{"name": "s0", "path": str(_write(tmp_path, src)), "order": 0}], overrides={},
        opts={"event_epg": False}, out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"),
        report_path=str(tmp_path / "r.json"), categories=[["1", "DE| VOLL"], ["9", "DE| DYN PPV"]], now=NOW,
    )
    assert stats["events_generated"] == 0 and "Dänemark" not in (tmp_path / "o.xml").read_text(encoding="utf-8")


def _write(tmp_path, data: bytes):
    p = tmp_path / "src.xml"
    p.write_bytes(data)
    return p


# ---------- OpenLigaDB: DEL, Darts ----------
def _ol(ko_h, home, away, league="DEL 2026/2027"):
    return {"matchDateTimeUTC": (NOW + timedelta(hours=ko_h)).strftime("%Y-%m-%dT%H:%M:%SZ"), "leagueName": league,
            "team1": {"teamName": home, "shortName": home[:3].upper()}, "team2": {"teamName": away, "shortName": away[:3]}}


DEL_DAY = [_ol(7.5, "Straubing Tigers", "Pinguins Bremerhaven"), _ol(7.5, "Eisbären Berlin", "Nürnberg Ice Tigers"),
           _ol(7.5, "Kölner Haie", "Adler Mannheim"), _ol(7.5, "Schwenninger Wild Wings", "Iserlohn Roosters")]


def test_openligadb_del_single_game_channels():
    from xtream_epg.sports import Enricher, parse_openligadb
    en = Enricher({"ol/del": parse_openligadb(DEL_DAY)})
    # Konferenz bleibt Liste
    e, start, stop = _prog("LIVE: PENNY DEL - Konferenz", 7.25, 3.5)
    assert en(e, start, stop) and "Straubing Tigers vs. Pinguins Bremerhaven · Eisbären Berlin" in e.findtext("sub-title")
    # Einzelspiel-Kanal: Spielort in der Beschreibung -> genau dieses Spiel
    for desc, want in (("Aus dem Eisstadion am Pulverturm in Straubing, Deutschland.", "Straubing Tigers vs. Pinguins"),
                       ("Aus der Lanxess Arena in Köln, Deutschland.", "Kölner Haie vs. Adler Mannheim"),
                       ("Aus der Helios Arena in Villingen-Schwenningen.", "Schwenninger Wild Wings vs. Iserlohn"),
                       ("Aus der Uber Arena in Berlin, Deutschland.", "Eisbären Berlin vs. Nürnberg")):
        e, start, stop = _prog("Live: DEL", 7.25, 3.5)
        ET.SubElement(e, "desc").text = desc
        assert en(e, start, stop).startswith(f"Live: {want}") and e.findtext("title").endswith("– DEL")
    # "Eishockey: DEL" ist Eishockey, nicht "andere Sportart"; Spanisch "del" ist keine DEL
    e, start, stop = _prog("Eishockey: PENNY DEL", 7.25, 3.5)
    assert en(e, start, stop)
    e, start, stop = _prog("Resumen del partido", 7.25, 3.5)
    assert en(e, start, stop) is None and not en.skipped.get("kein Spielplan fuer DEL")


def test_openligadb_darts_session_and_merge():
    from xtream_epg.sports import Enricher, Match, merge_fixtures, parse_openligadb, parse_scoreboard
    wm = "PDC Darts WM 2027"
    darts = parse_openligadb([_ol(1, "Peter Wright", "Henry Coates", wm), _ol(2, "Ryan Joyce", "Leon Weber", wm),
                              _ol(9, "Luke Littler", "Adam Sevada", wm)])
    assert darts[0].comp == "PDC Darts WM"
    en = Enricher({"ol/darts": darts})
    e, start, stop = _prog("Darts: WM", 0.75, 3.5)  # Session 12:45-16:15 -> zwei Partien, Abendpartie nicht
    assert en(e, start, stop) and e.findtext("sub-title") == "Peter Wright vs. Henry Coates · Ryan Joyce vs. Leon Weber"
    # Session wird je Partie zerlegt: Paarung im Titel (TV-Apps zeigen oft nur den Titel)
    # 15 min Vorlauf (12:45-13:00) gehoeren zur ersten Partie - sonst stuende dort nur "Darts"
    assert [p.findtext("title") for p in en.pieces] == ["Peter Wright vs. Henry Coates – PDC Darts WM",
                                                        "Ryan Joyce vs. Leon Weber – PDC Darts WM"]
    first, second = en.pieces
    assert first.get("start") == start.strftime("%Y%m%d%H%M%S +0000")
    assert first.get("stop") == second.get("start")
    assert second.get("stop") == stop.strftime("%Y%m%d%H%M%S +0000")
    assert first.findtext("sub-title") == "Darts: WM · Partie 1/2"
    e, start, stop = _prog("Darts Features", 0.75, 2)
    assert en(e, start, stop) is None
    # langer Vorlauf (12:15-13:00): eigene Sendung "Vorbericht" statt nur "Darts"
    e, start, stop = _prog("Live: Darts", 0.25, 4)
    assert en(e, start, stop)
    assert en.pieces[0].findtext("title") == "Live: PDC Darts WM – Vorbericht"
    assert en.pieces[0].get("stop") == (NOW + timedelta(hours=1)).strftime("%Y%m%d%H%M%S +0000")
    assert en.pieces[1].findtext("title") == "Live: Peter Wright vs. Henry Coates – PDC Darts WM"
    # OpenLigaDB vor ESPN; doppelte Spiele (zwei Turnierlisten) nur einmal
    espn = {"soccer/ger.1": parse_scoreboard(SCOREBOARD)[1:], "soccer/esp.1": parse_scoreboard(SCOREBOARD)[:1]}
    olg = {"soccer/ger.1": [Match(NOW, "FC Bayern München", "SV Werder Bremen")] * 2}
    merged = merge_fixtures(espn, olg)
    assert len(merged["soccer/ger.1"]) == 1 and merged["soccer/esp.1"] == espn["soccer/esp.1"]
    assert merge_fixtures(espn, {"soccer/ger.1": []})["soccer/ger.1"] == espn["soccer/ger.1"]  # Ausfall -> ESPN


def test_other_sport_words():
    from xtream_epg.sports import Enricher, parse_scoreboard
    en = Enricher({"soccer/ger.1": parse_scoreboard(SCOREBOARD)[1:]})
    e, start, stop = _prog("Handball-Bundesliga", 7.5, 2)
    assert en(e, start, stop) is None and en.skipped["Highlights/Magazin/andere Sportart"] == 1


def test_sport_of_events_and_rewrites():
    from xtream_epg.events import parse_event, programmes
    from xtream_epg.sports import Enricher, find_fixture, guess_sport, parse_openligadb
    assert guess_sport("BBC COBURG VS. BASKETBALL LÖWEN ERFURT") == "Basketball"
    assert guess_sport("TUG WEIHNACHTSSCHAUTURNEN 2026") == "Turnen"
    assert guess_sport("UFC 300") == "Kampfsport (MMA)" and guess_sport("Kochshow") == ""
    dels = {"ol/del": parse_openligadb(DEL_DAY)}
    fx = find_fixture(dels, "STRAUBING TIGERS - PINGUINS BREMERHAVEN", NOW + timedelta(hours=7))
    assert fx and fx[1] == "DEL" and fx[2] == "Eishockey"
    assert find_fixture(dels, "STRAUBING TIGERS - KÖLNER HAIE", NOW + timedelta(hours=7)) is None  # andere Paarung
    ev, _ = parse_event("LIVE | STRAUBING TIGERS - PINGUINS BREMERHAVEN | Fri 18 Dec 20:30 CET | DE: DYN PPV 1",
                        NOW, "Europe/Berlin")
    items = programmes(ev, NOW - timedelta(days=1), NOW + timedelta(days=7), "Europe/Berlin", fx[2], fx[1])
    assert items[-1][3] == "Eishockey · DEL" and items[-1][5] == "Eishockey"
    # Umschreiben setzt die Sportart als <category>
    en = Enricher(dels)
    e, start, stop = _prog("Eishockey: PENNY DEL", 7.25, 3)
    ET.SubElement(e, "desc").text = "Aus dem Eisstadion am Pulverturm in Straubing"
    assert en(e, start, stop) and e.findtext("category") == "Eishockey"


def test_callsigns_interleaved_sources_and_duplicates(tmp_path):
    from xtream_epg.matcher import ProviderChannel, callsign_keys, display_country, find_candidates, is_foreign
    from xtream_epg.xmltv import index_source
    assert callsign_keys("US: NBC 4 (WNBC) NEW YORK (A)") == ["cs:wnbc"]
    assert callsign_keys("TV: CHICAGO, IL WBBM CBS 2 A3 HD") == ["cs:wbbm"]
    assert callsign_keys("US: NBC 12 (KBMT-DT2) BEAUMONT") == ["cs:kbmt#2"]
    assert callsign_keys("WNBC-DT.us_locals1") == ["cs:wnbc"] and callsign_keys("WKEF-DT2.us_locals1") == ["cs:wkef#2"]
    assert callsign_keys("US: NBC BRAVO (WEST)") == [] and callsign_keys("RK: KIDS TV") == []
    assert display_country("Relax [CZ]") == "cz" and display_country("MX - Azteca 7") == "mx"
    assert is_foreign("ch", "589106", "cz") and not is_foreign("cz", "589106", "cz")
    # Verschachtelte Datei (Kanal, Programme, Kanal, ...) wie bei i.mjh.nz: alle Kanaele finden
    body = "".join(f'<channel id="c{i}"><display-name>Sender {i}</display-name></channel>'
                   f'<programme channel="c{i}" start="20261218120000 +0000" stop="20261218130000 +0000">'
                   f'<title>T</title></programme>' for i in range(3))
    f = tmp_path / "i.xml"
    f.write_text(f'<?xml version="1.0"?><tv>{body}<channel id="WNBC-DT.us_locals1"/></tv>', encoding="utf-8")
    idx = index_source(str(f), 0, "i")
    assert {"c0", "c1", "c2", "wnbc-dt.us_locals1"} <= set(idx.ids)
    groups, assign = find_candidates([ProviderChannel(1, "US: NBC 4 (WNBC) NEW YORK (H)", hint="us")], [idx])
    assert [c.src_id for c in groups[assign[0]].cands.values()] == ["WNBC-DT.us_locals1"]


def test_only_broadcast_breaks_is_no_conflict():
    """Alle Quellen zeigen nur 'Sendepause' (verschobene Zeiten) -> eigene ID gewinnt, aber kein Konflikt."""
    from xtream_epg.consensus import Probe, decide
    from xtream_epg.matcher import Cand, Group
    g = Group(epg_id="skysport6.de")
    ts = int(NOW.timestamp())
    probes = {}
    for si, cid, method, start in ((0, "skysport6.de", "id", 0), (1, "Sky.Sport.6.de", "name", 12 * 3600),
                                   (2, "SkySportBundesliga6.de", "name", 6 * 3600)):
        c = Cand(si, cid, method)
        g.add(c)
        p = probes[c.key] = Probe(count=3, real=3)
        p.heap = [(-(ts + start + i * 4 * 3600), "Sendepause") for i in range(3)]
    d = decide(g, probes)
    assert [c.src_id for c in d.chosen] == ["skysport6.de"]
    assert d.confidence == "single"
    # mit echtem Programm bleibt ein Gleichstand ein Konflikt
    probes[(1, "sky.sport.6.de")].heap = [(-(ts + i * 3600), f"Live {i}") for i in range(3)]
    assert decide(g, probes).confidence == "conflict"


def test_foreign_member_of_winning_cluster_not_written_and_duplicates_skipped():
    from xtream_epg.consensus import Probe, decide
    from xtream_epg.matcher import Cand, Group
    from xtream_epg.xmltv import _is_duplicate, _title_key
    g = Group(epg_id="")
    ts = int(NOW.timestamp())
    probes = {}
    for si, cid, foreign in ((0, "Cartoonito.hu", True), (1, "Cartoonito.de", False)):
        c = Cand(si, cid, "name", foreign=foreign)
        g.add(c)
        p = probes[c.key] = Probe(count=3, real=3)
        p.heap = [(-(ts + i * 1800), f"Folge {i}") for i in range(3)]
    d = decide(g, probes)
    assert [c.src_id for c in d.chosen] == ["Cartoonito.de"]  # gleiches Programm, aber deutsche Quelle schreibt
    assert any(c.src_id == "Cartoonito.hu" and why == "foreign" for c, why in d.rejected)
    seen = {100: _title_key("The Iris Affair")}
    assert _is_duplicate(seen, 100, _title_key("Anything"))  # gleiche Startminute
    assert _is_duplicate(seen, 101, _title_key("The Iris Affair"))  # 14:29 / 14:30 gleicher Titel
    assert not _is_duplicate(seen, 101, _title_key("Nachrichten"))


def test_progress_reports_live_counters(tmp_path):
    """Der Build meldet dem Panel Live-Zaehler (Schritt i/n, Kandidaten, geschriebene Sendungen)."""
    calls = []
    srcs = []
    for i in range(2):
        p = tmp_path / f"s{i}.xml"
        p.write_bytes(xmltv({"sport.de": "Sport"}, {"sport.de": SPORT}))
        srcs.append({"name": f"s{i}", "path": str(p), "order": i})
    run_build(
        channels=[chan(1, "DE: Sport")], sources=srcs, overrides={}, opts={},
        out_path=str(tmp_path / "out.xml"), gz_path=str(tmp_path / "out.gz"),
        report_path=str(tmp_path / "report.json"), categories=[["1", "Test"]], now=NOW,
        progress=lambda *a: calls.append(a),
    )
    infos = [(a[0], a[3]) for a in calls if len(a) > 3 and a[3]]
    run = {}
    for _, info in infos:
        run.update(info.get("run") or {})
    assert run["source_channels"] == 2 and run["included"] == 1
    assert run["groups"] == 1 and run["candidates"] == 2 and run["programmes"] == len(SPORT)
    assert any(st == "index" and i.get("step") == [2, 2] for st, i in infos)
    assert any(st == "build" and "written" in i for st, i in infos)
    assert all(0 <= a[1] <= 1 for a in calls)


def test_undated_events_and_sport_in_description(tmp_path):
    """Events ohne Termin: nur eindeutige Events bekommen Bloecke "Sendezeit unbekannt"; Sportart/Liga stehen
    auch in der Beschreibung (viele Player zeigen keinen Untertitel)."""
    from xtream_epg.events import parse_event, parse_undated, programmes, undated_programmes
    from xtream_epg.sports import guess_sport, parse_openligadb
    name = "Live | Stade Français - Northampton Saints | Investec Champions Cup | 8K EXCLUSIVE | DE: DAZN PPV 1"
    ev = parse_undated(name)
    assert (ev.title, ev.sub, ev.status, ev.channel) == (
        "Stade Français - Northampton Saints", "Investec Champions Cup", "live", "DE: DAZN PPV 1")
    assert guess_sport(name) == "Rugby"
    assert guess_sport("CONCACAF Champions Cup: Club América") == "Fußball"
    assert guess_sport("LIVE | HOCKEY-BUNDESLIGA: UHLENHORST - ROT-WEISS KÖLN") == "Hockey"
    assert guess_sport("LIVE | TCHOUKBALL NATIONS CUP") == "Tchoukball"
    for plain in ("DE: DYN PPV 1", "DE: BUNDESLIGA REPLAY 1 HD", "ENDED | A - B | DE: DYN PPV 2", "US: NFL Game Pass 3",
                  "Saison 2025 - 2026 Rückblick", "(MX) (VIX 11)", "DE: Sky Sport Bundesliga 1 - Konferenz",
                  "UK: SKY SPORTS BOX OFFICE - NO EVENT", "LIVE | DE: PPV 3 - OFFLINE", "NEXT | TBA - TBD | DE: PPV 2"):
        assert parse_undated(plain) is None, plain
    lo, hi = NOW - timedelta(days=1), NOW + timedelta(days=7)
    items = undated_programmes(ev, NOW + timedelta(minutes=20), lo, hi, "Rugby")
    assert len(items) == 8 and items[0][0] == NOW and items[-1][1] == NOW + timedelta(hours=24)
    assert items[0][2] == "Rugby: " + ev.title + " – Investec Champions Cup"  # Sportart und Wettbewerb im Titel
    assert "Sendezeit unbekannt" in items[0][3]
    assert items[0][4].startswith("Rugby · Investec Champions Cup\n") and items[0][5] == "Rugby"
    soon = undated_programmes(parse_undated("NEXT | A-Team - B-Team | DE: PPV 1"), NOW, lo, hi)
    assert soon[0][2] == "Demnächst: A-Team - B-Team"
    dated, _ = parse_event("LIVE | BBC COBURG VS. BASKETBALL LÖWEN ERFURT | Fri 18 Dec 17:45 CET | DE: DYN PPV 1", NOW)
    assert dated.title.startswith("BBC Coburg")
    assert programmes(dated, lo, hi, "Europe/Berlin", "Basketball")[-1][4].startswith("Basketball\nBeginn: ")
    # Ganz durch den Build: Termin aus dem Spielplan, sonst "Sendezeit unbekannt"; reine Kanalnamen bleiben leer
    from xtream_epg.engine import run_build
    src = tmp_path / "s.xml"
    src.write_bytes(xmltv({"x.de": "Irgendwas"}, {"x.de": SPORT}))
    chs = [{"id": 1, "name": "LIVE | STRAUBING TIGERS - PINGUINS BREMERHAVEN | DE: DYN PPV 1", "epg": "", "cat": "9"},
           {"id": 2, "name": name, "epg": "", "cat": "9"},
           {"id": 3, "name": "DE: DYN PPV 4", "epg": "", "cat": "9"}]
    run_build(channels=chs, sources=[{"name": "s", "path": str(src), "order": 0}], overrides={}, opts={},
              out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"), report_path=str(tmp_path / "r.json"),
              categories=[["9", "DE| PPV EVENTS"]], now=NOW, fixtures={"ol/del": parse_openligadb(DEL_DAY)})
    root = ET.parse(tmp_path / "o.xml").getroot()
    by = {}
    for p in root.iter("programme"):
        by.setdefault(p.get("channel"), []).append(p)
    straubing = [p for k, v in by.items() for p in v if "Straubing" in p.findtext("title")]
    assert straubing and "Sendezeit unbekannt" not in straubing[-1].findtext("sub-title")
    assert straubing[-1].findtext("category") == "Eishockey"
    rugby = [p for v in by.values() for p in v
             if p.findtext("title") == "Rugby: Stade Français - Northampton Saints – Champions Cup"]
    assert rugby and rugby[0].findtext("category") == "Rugby"
    assert not by.get("xtream.3")


def test_slim_sources_give_identical_epg(tmp_path):
    """Build aus den verkleinerten Arbeitsdateien == Build aus den Originalquellen (Byte fuer Byte);
    abgebrochene Quellen nehmen das Original; der Arbeitsordner ist danach weg."""
    import os

    from xtream_epg.engine import SLIM_PREFIX, run_build
    many = {f"k{i}.de": f"Kanal {i}" for i in range(60)}
    progs = {cid: [f"{t} {i}" for t in SPORT * 3] for i, cid in enumerate(many)}
    plain = xmltv(many, progs)
    # verschachtelt (Kanal, dessen Programme, naechster Kanal) + Doppel-Eintraege + Sonderzeichen
    inter = ['<?xml version="1.0" encoding="UTF-8"?><tv>']
    for i in range(0, 60, 2):
        inter.append(f'<channel id="K{i}.de"><display-name>Kanal {i}</display-name></channel>')
        for h in range(6):
            inter.append(f'<programme channel="K{i}.de" start="{ts(h)}" stop="{ts(h + 1)}">'
                         f'<title lang="de">Titel &amp; {h} &lt;{i}&gt;</title><desc>Ä ö ü „x“</desc>'
                         f'<category>Sport</category></programme>')
            if h == 2:  # Doppel-Eintrag mit gleicher Startzeit
                inter.append(f'<programme channel="K{i}.de" start="{ts(h)}" stop="{ts(h + 1)}"><title>Dup</title></programme>')
    inter.append("</tv>")
    inter = "".join(inter).encode()
    broken = plain[: len(plain) // 2]  # abgeschnittene Quelle
    srcs = [("a.xml.gz", gzip.compress(plain)), ("b.xml", inter), ("c.xml", broken), ("d.xml", plain)]
    paths = []
    for name, data in srcs:
        p = tmp_path / name
        p.write_bytes(data)
        paths.append(str(p))
    chs = [chan(i, f"DE: Kanal {i} HD") for i in range(0, 60, 3)] + [chan(100, "DE: Spezial", cat="1")]
    outs = []
    for slim in (False, True):
        d = tmp_path / f"out_{slim}"
        d.mkdir()
        stats = run_build(
            channels=chs, sources=[{"name": n, "path": p, "order": i} for i, ((n, _), p) in enumerate(zip(srcs, paths))],
            overrides={"DE: Spezial": "k59.de"}, opts={"slim": slim}, out_path=str(d / "o.xml"),
            gz_path=str(d / "o.gz"), report_path=str(d / "r.json"), categories=[["1", "Test"]], now=NOW,
            work_dir=str(d),
        )
        outs.append((d / "o.xml").read_bytes())
        assert not [n for n in os.listdir(d) if n.startswith(SLIM_PREFIX)]  # Arbeitsordner aufgeraeumt
        if slim:
            used, total = stats["slim_sources"]
            # der Scanner liest auch die abgeschnittene Quelle bis zum letzten vollstaendigen Eintrag
            assert total >= 3 and used == total
    assert outs[0] == outs[1] and b"<programme" in outs[0]


def test_slim_writer_failure_falls_back(tmp_path, monkeypatch):
    """Kann die Arbeitsdatei nicht geschrieben werden, laeuft der Build unveraendert mit den Originalen."""
    from xtream_epg import consensus
    stats0, _ = build(tmp_path, [xmltv({"sport.de": "Sport"}, {"sport.de": SPORT})], [chan(1, "DE: Sport")])

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(consensus, "open", boom, raising=False)  # nur der Schreiber der Arbeitsdatei
    d = tmp_path / "b"
    d.mkdir()
    stats1, _ = build(d, [xmltv({"sport.de": "Sport"}, {"sport.de": SPORT})], [chan(1, "DE: Sport")])
    assert stats1["programmes"] == stats0["programmes"] == len(SPORT)
    assert stats1["slim_sources"] == [0, 1]


def test_undated_event_ignores_past_fixture():
    """Ohne Termin im Namen zaehlt nur ein laufendes/kommendes Spiel - nie das vergangene Hinspiel."""
    from xtream_epg.engine import _nearest_fixture
    from xtream_epg.sports import parse_openligadb
    dels = {"ol/del": parse_openligadb(DEL_DAY)}
    text = "Straubing Tigers - Pinguins Bremerhaven"
    lo, hi = NOW - timedelta(days=1), NOW + timedelta(days=7)
    assert _nearest_fixture(dels, text, NOW, lo, hi)  # Spiel heute Abend
    assert _nearest_fixture(dels, text, NOW + timedelta(days=1), lo, hi + timedelta(days=1)) is None  # schon vorbei
    assert _nearest_fixture({}, text, NOW, lo, hi) is None


def test_hostile_event_names(tmp_path):
    """Riesige Namen bremsen den Lauf nicht aus; Steuerzeichen machen das EPG nicht ungueltig."""
    import time as _time

    from xtream_epg.engine import run_build
    from xtream_epg.events import parse_event, parse_undated
    t = _time.monotonic()
    for n in ("a" * 50000, "Fri 18 Dec " * 5000, "LIVE |" + " " * 50000 + "x"):
        parse_event(n, NOW)
        parse_undated(n)
    assert _time.monotonic() - t < 2
    src = tmp_path / "s.xml"
    src.write_bytes(xmltv({"x.de": "X"}, {"x.de": SPORT}))
    run_build(channels=[{"id": 1, "name": "LIVE | A\x01Team - B\x0bTeam | Fri 18 Dec 18:00 CET | DE: PPV 1", "epg": "",
                         "cat": "9"},
                        {"id": 2, "name": "LIVE | C\x02Team - D\x1fTeam | DE: PPV 2", "epg": "", "cat": "9"}],
              sources=[{"name": "s", "path": str(src), "order": 0}], overrides={}, opts={},
              out_path=str(tmp_path / "o.xml"), gz_path=str(tmp_path / "o.gz"), report_path=str(tmp_path / "r.json"),
              categories=[["9", "DE| PPV EVENTS"]], now=NOW)
    titles = [p.findtext("title") for p in ET.parse(tmp_path / "o.xml").getroot().iter("programme")]  # parsebar
    assert "A Team - B Team" in titles and "C Team - D Team" in titles


# ---------- Falsches EPG vermeiden (v1.5) ----------
def test_foreign_only_candidate_is_not_used(tmp_path):
    """'DE: Sky Sport NFL' kennt nur eine britische Quelle ("Sky Sports NFL" UK) -> lieber kein EPG als ein falsches."""
    uk = xmltv({"SkySportsNFL.uk": "Sky Sports NFL"}, {"SkySportsNFL.uk": SPORT})
    _, rep = build(tmp_path, [uk], [chan(1, "DE: SKY SPORT NFL HD")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert e["m"] == [] and e["c"] == "foreign"
    assert [r[5] for r in e["r"]] == ["foreign_only"]


def test_international_feed_from_two_countries_is_used(tmp_path):
    """CNN International: UK- und US-Quelle zeigen zur selben Zeit dasselbe -> internationaler Sender, darf genutzt werden."""
    uk = xmltv({"CNNInternational.uk": "CNN International"}, {"CNNInternational.uk": COOKING})
    us = xmltv({"CNNInternational.us": "CNN International"}, {"CNNInternational.us": COOKING})
    _, rep = build(tmp_path, [uk, us], [chan(1, "DE: CNN INTERNATIONAL")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["CNNInternational.uk", "CNNInternational.us"]


def test_plus_channels_never_share_epg_with_main_channel(tmp_path):
    """"SPORT1+" und "SPORT1" sind verschiedene Sender - auch wenn einer davon in den Quellen fehlt, bekommt er nicht
    das Programm des anderen (so lief "DAZN FAST+" mit dem Programm von "DAZN FAST"). Nur "HD+" ist dieselbe Sendung."""
    both = xmltv({"SPORT1.de": "SPORT1", "SPORT1+.de": "SPORT1+"}, {"SPORT1.de": SPORT, "SPORT1+.de": COOKING})
    _, rep = build(tmp_path, [both], [chan(1, "DE: SPORT1 HD"), chan(2, "DE: SPORT1+ HD")])
    got = {c["name"]: [m[1] for m in rep["epg"][c["out"]]["m"]] for c in rep["channels"]}
    assert got == {"DE: SPORT1 HD": ["SPORT1.de"], "DE: SPORT1+ HD": ["SPORT1+.de"]}
    only_plus = xmltv({"SPORT1+.de": "SPORT1+"}, {"SPORT1+.de": COOKING})
    got = lambda rep: {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}  # noqa: E731
    _, rep = build(tmp_path, [only_plus], [chan(1, "DE: SPORT1 HD"), chan(2, "DE: SPORT1+ HD")])
    assert got(rep) == {"DE: SPORT1 HD": [], "DE: SPORT1+ HD": ["SPORT1+.de"]}
    fast = xmltv({"DaznFast.de": "DE - Dazn Fast"}, {"DaznFast.de": SPORT})
    _, rep = build(tmp_path, [fast], [chan(1, "DE: DAZN FAST+ ᴴᴰ"), chan(2, "JOYN: DAZN FAST ᴿᴬᵂ")])
    assert got(rep) == {"DE: DAZN FAST+ ᴴᴰ": [], "JOYN: DAZN FAST ᴿᴬᵂ": ["DaznFast.de"]}
    hdplus = xmltv({"RTL.de": "RTL"}, {"RTL.de": SPORT})
    _, rep = build(tmp_path, [hdplus], [chan(1, "DE: RTL HD+")])
    assert [m[1] for m in rep["epg"][rep["channels"][0]["out"]]["m"]] == ["RTL.de"]


def test_titles_match_by_distinctive_words():
    assert titles_match("Fußball: Bundesliga - FC Bayern München - Werder", "Live BL: FC Bayern München - SV Werder Bremen")
    assert not titles_match("Fußball: Bundesliga - Bayer Leverkusen", "Fußball: Bundesliga - Borussia Dortmund")
    assert not titles_match("Law & Order: Special Victims Unit", "Law & Order: Organized Crime")


def test_tie_goes_to_candidate_with_more_programme():
    """Gleichstand (nur 'Sendepause', verschobene Zeiten): die Quelle mit 2 Eintraegen fuer die Woche verliert."""
    from xtream_epg.consensus import Probe, decide
    from xtream_epg.matcher import Cand, Group
    g = Group("")
    poor, rich = Cand(0, "SkySport7.de", "name", hint=True), Cand(1, "Sky.Sport.Bundesliga.7.de", "name", hint=True)
    g.add(poor)
    g.add(rich)
    t0 = int(NOW.timestamp())
    probes = {poor.key: Probe(2, 2, [(-(t0 + 3600 * i), "Sendepause") for i in (1, 30)]),
              rich.key: Probe(28, 28, [(-(t0 + 3600 * i + 1800), "Sendepause") for i in (2, 6, 10)])}
    d = decide(g, probes)
    assert d.chosen == [rich]


def test_timeshift_channel_gets_shifted_epg(tmp_path):
    """'TR: ATV 4K +6H' hat kein eigenes EPG -> Programm von 'ATV', 6 h spaeter, unter eigener Kanal-ID."""
    from xtream_epg.matcher import timeshift
    assert timeshift("TR: ATV 4K +6H") == (6 * 3600, "ATV 4K")
    assert timeshift("FR: TMC +1 HEVC")[0] == 3600 and timeshift("UK: E4 (+1)")[0] == 3600
    assert timeshift("TV: YES 1+1 ᴿᴬᵂ")[0] == 0  # Sendername, keine Verschiebung
    assert timeshift("RU: TNT +7", "ru")[0] == 0  # russische Orbit-Fassungen laufen frueher, nicht spaeter
    src = xmltv({"atv.tr": "ATV"}, {"atv.tr": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "TR: ATV 4K"), chan(2, "TR: ATV 4K +6H")])
    base, shifted = rep["channels"][0]["out"], rep["channels"][1]["out"]
    assert base == "atv.tr" and shifted == "atv.tr+6h"
    root = ET.parse(tmp_path / "out.xml").getroot()
    first = {p.get("channel"): p.get("start") for p in reversed(root.findall("programme"))}
    assert first["atv.tr"] == ts(0) and first["atv.tr+6h"] == ts(6)
    assert rep["timeshifted"] == 1


def test_quality_and_feed_words_are_ignored():
    assert normalize("AR: AL QAHERA NEWS LQ") == "alqaheranews"
    assert normalize("RX: RELAX MOROCCO ᵁᴴᴰ 3840P") == "relaxmorocco"
    assert "geotv" in name_keys("PK: GEO TV HD EU")


# ---------- PPV: Sportart und Wettbewerb (v1.5) ----------
def _espn(date, home, away, **extra):
    return {"date": date, "competitions": [{"competitors": [
        {"homeAway": "home", "team": {"displayName": home, "shortDisplayName": home, **extra}},
        {"homeAway": "away", "team": {"displayName": away, "shortDisplayName": away, **extra}}]}]}


def test_fixture_index_identifies_league_from_team_names():
    """Teams werden als ganze Woerter erkannt, auch bei anderer Schreibweise ("Stade Français" ~ "Stade Francais
    Paris") und auf Deutsch ("Dänemark" ~ "Denmark") - und ueber Wochen hinweg (Name nicht aktualisiert)."""
    from xtream_epg.sports import FixtureIndex, parse_scoreboard
    rugby = parse_scoreboard({"events": [_espn("2026-12-11T20:00Z", "Stade Francais Paris", "Northampton Saints")]})
    wm = parse_scoreboard({"events": [_espn("2026-12-19T17:00Z", "Denmark", "Netherlands")]})
    idx = FixtureIndex({"rugby/271937": rugby, "soccer/fifa.world": wm})
    m, league, sport = idx.find("Stade Français - Northampton Saints")
    assert (league, sport) == ("Champions Cup", "Rugby")
    assert idx.find("Stade Français - Northampton Saints", NOW, timedelta(hours=6)) is None  # Termin passt nicht
    assert idx.find("DÄNEMARK - NIEDERLANDE")[1] == "FIFA WM"
    assert idx.find("Northampton Saints - Leicester Tigers") is None  # nur ein Team
    assert idx.sport_of("Northampton Saints - Leicester Tigers") == "Rugby"
    assert idx.find("Saints - Paris") is None  # Allerweltswoerter reichen nicht


def test_sport_and_league_for_ppv_events():
    from xtream_epg.engine import sport_and_league
    from xtream_epg.sports import FixtureIndex, league_from_text
    empty = FixtureIndex({})
    name = "Live | Stade Français - Northampton Saints | Investec Champions Cup | 8K EXCLUSIVE | DE: DAZN PPV 1"
    assert sport_and_league(empty, "Stade Français - Northampton Saints", name, None) == ("Rugby", "Champions Cup")
    assert league_from_text("LIVE | HOCKEY-BUNDESLIGA: UHLENHORST - ROT-WEISS KÖLN") == ("", "")
    assert league_from_text("CONCACAF Champions Cup: Club América")[0] == "Concacaf Champions Cup"
    assert league_from_text("Saudi Pro League - Al Hilal x Abha")[0] == "Saudi Pro League"
    assert sport_and_league(empty, "BBC Coburg vs. Basketball Löwen Erfurt",
                            "LIVE | BBC COBURG VS. BASKETBALL LÖWEN ERFURT", NOW) == ("Basketball", "")


def test_event_titles_show_sport_and_league():
    from xtream_epg.events import Event, titles
    ev = Event(NOW, "Stade Français - Northampton Saints", "Investec Champions Cup", "live", "", "UTC")
    assert titles(ev, "Rugby", "Champions Cup")[0] == "Rugby: Stade Français - Northampton Saints – Champions Cup"
    ufc = Event(NOW, "UFC 310: Pantoja vs Asakura", "", "", "", "UTC")
    assert titles(ufc, "Kampfsport (MMA)", "")[0] == "UFC 310: Pantoja vs Asakura"  # eigener Vorspann bleibt
    assert titles(Event(NOW, "Basketball: A - B", "", "", "", "UTC"), "Basketball", "")[0] == "Basketball: A - B"


def test_same_name_in_several_country_categories_is_searched_per_country():
    """'PRIME: OUTTV' steht in DE|, UK| und US| PRIME: je Land eine eigene Gruppe, unabhaengig von der Reihenfolge.
    Teilen sich die Kanaele eine EPG-ID, bleibt es eine Gruppe - gesucht wird mit dem Land der Installation."""
    from xtream_epg.matcher import ProviderChannel, SourceIndex, find_candidates
    src = SourceIndex(0, "s", ids={"outtv.nl": "outtv.nl", "outtv.de": "OUTtv.de"},
                      names={"outtv": ["outtv.nl", "OUTtv.de"]})
    chans = [ProviderChannel(i, "PRIME: OUTTV", hint=cc) for i, cc in enumerate(("us", "de", "uk"))]
    for order in (chans, chans[::-1]):
        groups, _ = find_candidates(order, [src], prefer="de")
        flags = {g.hint: {c.src_id: c.foreign for c in g.cands.values()} for g in groups}
        assert flags == {"de": {"outtv.nl": True, "OUTtv.de": False}, "us": {"outtv.nl": True, "OUTtv.de": True},
                         "uk": {"outtv.nl": True, "OUTtv.de": True}}
    same = [ProviderChannel(i, "PRIME: OUTTV", epg_id="outtv.x", hint=cc) for i, cc in enumerate(("us", "de", "uk", "uk"))]
    assert [g.hint for g in find_candidates(same, [src], prefer="de")[0]] == ["de"]
    assert [g.hint for g in find_candidates(same[2:] + same[:1], [src], prefer="de")[0]] == ["uk"]


def test_country_rules_for_feeds_states_and_language_variants():
    from xtream_epg.matcher import (ProviderChannel, SourceIndex, country_hint, find_candidates,
                                    infer_source_countries, key_countries, suffix_country)
    assert suffix_country("CNN.HD.us2") == "us" and suffix_country("WNBC-DT.us_locals1") == "us"
    assert suffix_country("AHL26.art") == "" and suffix_country("x.bein") == ""
    # US-Bundesstaat bzw. Rufzeichen statt Land
    assert country_hint("AZ: PHOENIX: UNIVISION 33 KTVW-DT", "", "us") == "us"
    assert country_hint("UK: LA KATC ABC 3", "", "uk") == "us"
    assert country_hint("UA: 1PLUS1", "", "uk") == "ua"  # "UK| UKRAINE": Name gewinnt
    assert key_countries("AR: FRANCE 24 AR") == {"france24": "ar"}
    src = SourceIndex(0, "s", ids={k.lower(): k for k in ("Starz.(Pacific).us2", "Starz.HD.us2", "France24.fr")},
                      names={"starz": ["Starz.(Pacific).us2", "Starz.HD.us2"], "france24": ["France24.fr"]},
                      display={"Starz.(Pacific).us2": "Starz (Pacific)"})
    groups, _ = find_candidates([ProviderChannel(1, "US: STARZ EAST HD"), ProviderChannel(2, "AR: FRANCE 24 AR")], [src])
    assert [c.src_id for c in groups[0].cands.values()] == ["Starz.HD.us2"]  # kein Pacific-Feed (3 h spaeter)
    assert not groups[1].cands  # franzoesisches France 24 ist nicht die arabische Fassung
    # Quelle ohne Laenderangaben bekommt das Land, das andere Quellen fuer dieselben Sender nennen
    plain = SourceIndex(1, "plain", ids={f"k{i}": f"K{i}" for i in range(30)},
                        names={f"sender{i}": [f"K{i}"] for i in range(30)})
    es = SourceIndex(2, "es", ids={f"s{i}.es": f"S{i}.es" for i in range(30)},
                     names={f"sender{i}": [f"S{i}.es"] for i in range(30)})
    infer_source_countries([plain, es])
    assert plain.default_country == "es" and es.default_country == ""


def test_replay_from_description():
    """Keine Partie zur Sendezeit, aber die Beschreibung nennt ein gespieltes Spiel -> "Wdhl.: Paarung"."""
    from xtream_epg.sports import Enricher, parse_openligadb
    en = Enricher({"ol/del": parse_openligadb(DEL_DAY)})
    e, start, stop = _prog("Eishockey: PENNY DEL", 30, 2.5)
    ET.SubElement(e, "desc").text = "Kölner Haie - Adler Mannheim. Das Spiel vom Wochenende in voller Länge."
    assert en(e, start, stop)
    assert e.findtext("title") == "Wdhl.: Kölner Haie vs. Adler Mannheim – DEL"
    # ohne Paarung in der Beschreibung bleibt es beim Originaltitel
    e, start, stop = _prog("Eishockey: PENNY DEL", 30, 2.5)
    ET.SubElement(e, "desc").text = "Spiele der Deutschen Eishockey Liga."
    assert en(e, start, stop) is None and e.findtext("title") == "Eishockey: PENNY DEL"
    # das Spiel liegt noch in der Zukunft: keine Wiederholung
    e, start, stop = _prog("Eishockey: PENNY DEL", 1, 2.5)
    ET.SubElement(e, "desc").text = "Kölner Haie - Adler Mannheim"
    en(e, start, stop)
    assert not e.findtext("title").startswith("Wdhl.")


def test_detailed_source_first_when_programmes_agree(tmp_path):
    """Zwei Quellen, gleiches Programm: die mit Beschreibungen ("FC Barcelona - Real Sociedad") kommt zuerst,
    auch wenn sie in der Prioritaet hinten steht."""
    plain = xmltv({"DAZN1.de": "DAZN 1"}, {"DAZN1.de": SPORT})
    rich = xmltv({"DAZN1.de": "DAZN 1"}, {"DAZN1.de": SPORT}).replace(
        b"</title></programme>", b"</title><desc>FC Barcelona - Real Sociedad</desc></programme>")
    _, rep = build(tmp_path, [plain, rich], [chan(1, "DE: DAZN 1", epg="DAZN1.de")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[0] for m in e["m"]] == [1] and [(r[0], r[5]) for r in e["r"]] == [(0, "detail")]
    descs = [p.findtext("desc") for p in ET.parse(tmp_path / "out.xml").getroot().iter("programme")]
    assert descs and all(d == "FC Barcelona - Real Sociedad" for d in descs)
    # gleicher Detailgrad: eingestellte Reihenfolge bleibt
    _, rep = build(tmp_path, [plain, plain], [chan(1, "DE: DAZN 1", epg="DAZN1.de")])
    assert [m[0] for m in rep["epg"][rep["channels"][0]["out"]]["m"]] == [0, 1]


def test_reported_event_names():
    """Faelle aus dem Alltag: ISO-Datum mit "|" und "(GMT)", Ski Alpin, Handball, Kommentar-Zusatz."""
    from datetime import datetime, timezone
    from xtream_epg.events import drop_reason, parse_event, parse_undated, titles
    from xtream_epg.sports import guess_sport
    now = datetime(2026, 12, 22, 18, 40, tzinfo=timezone.utc)
    aruba = "Next | Estrella vs. RCA | Division di Honor - Aruba | 2026-12-22 | 00:30 (GMT) | 8K EXCLUSIVE | DE: DAZN PPV 1"
    ev, _ = parse_event(aruba, now)
    assert ev.start == datetime(2026, 12, 22, 0, 30, tzinfo=timezone.utc) and "00:30" not in ev.sub
    assert drop_reason(aruba, now) == "beendet"
    ski = "LIVE | COURCHEVEL | SLALOM | 1. LAUF | Tue 22 Dec 17:30 CET (DE) | 8K EXCLUSIVE | DE: DPLUS PPV 3"
    ev, _ = parse_event(ski, now)
    assert titles(ev, guess_sport(ski), "")[0] == "Ski Alpin: Courchevel – Slalom, 1. Lauf"
    hb = "LIVE | THSV EISENACH - HSG WETZLAR | Tue 22 Dec 18:45 CET (DE) | 8K EXCLUSIVE | DE: DYN PPV 4"
    ev, _ = parse_event(hb, now)
    assert titles(ev, guess_sport(hb), "")[0] == "Handball: THSV Eisenach - HSG Wetzlar"
    darts = "Live | Darts-WM | Tag 11 (Session 2) (Originalkommentar) | Paddy Power World Darts Championship | DE: DAZN PPV 3"
    ev = parse_undated(darts)
    assert titles(ev, "Darts", "")[0] == "Darts-WM – Tag 11 (Session 2)"


def test_numbered_name_beats_brand_only_provider_id():
    from xtream_epg.matcher import ProviderChannel, SourceIndex, find_candidates, less_specific_id
    assert less_specific_id("daznbar1", "DAZN.de") and not less_specific_id("sport1", "Sport1.de")
    assert not less_specific_id("daserste", "DasErste.de")
    src = SourceIndex(0, "s", ids={"dazn.de": "DAZN.de", "dazn1.de": "DAZN1.de"},
                      names={"dazn": ["DAZN.de"], "dazn1": ["DAZN1.de"]})
    groups, _ = find_candidates([ProviderChannel(1, "DE: DAZN BAR 1 HEVC", epg_id="DAZN.de", hint="de")], [src])
    assert [c.src_id for c in groups[0].cands.values()] == ["DAZN1.de"]
    # ohne Namenstreffer bleibt die ID
    src2 = SourceIndex(0, "s", ids={"dazn.de": "DAZN.de"}, names={"dazn": ["DAZN.de"]})
    groups, _ = find_candidates([ProviderChannel(1, "DE: DAZN BAR 1 HEVC", epg_id="DAZN.de", hint="de")], [src2])
    assert [c.src_id for c in groups[0].cands.values()] == ["DAZN.de"]


def test_overlapping_copies_in_one_source(tmp_path):
    """Anbieter-EPG mit zwei versetzten Fassungen desselben Programms -> keine zwei Sendungen gleichzeitig."""
    def p(h1, m1, h2, m2, title):
        return (f'<programme start="20261218{h1:02d}{m1:02d}00 +0000" stop="20261218{h2:02d}{m2:02d}00 +0000" '
                f'channel="pro7.a"><title>{title}</title></programme>')
    data = ('<?xml version="1.0" encoding="UTF-8"?><tv><channel id="pro7.a"><display-name>ProSieben</display-name>'
            '</channel>' + p(12, 0, 13, 0, "Simpsons") + p(13, 0, 14, 0, "Galileo") + p(14, 0, 15, 0, "TV total")
            + p(12, 20, 13, 20, "Simpsons") + p(13, 20, 14, 20, "Galileo") + p(15, 0, 16, 0, "Film")
            + '</tv>').encode()
    _, rep = build(tmp_path, [data], [chan(1, "DE: ProSieben")])
    root = ET.parse(tmp_path / "out.xml").getroot()
    titles = [(e.get("start")[:12], e.findtext("title")) for e in root.iter("programme")]
    assert titles == [("202612181200", "Simpsons"), ("202612181300", "Galileo"), ("202612181400", "TV total"),
                      ("202612181500", "Film")]


def test_sport_word_beats_city_names():
    """"Handball Club Hamburg - TSV Hannover-Burgdorf": Hamburg/Hannover sind auch Fussballstaedte - das Wort
    Handball entscheidet; bei Dyn ohne Sportwort nie "Fußball" raten."""
    from xtream_epg.engine import sport_and_league
    from xtream_epg.sports import FixtureIndex, Match
    m = Match(NOW, "Hamburger SV", "Hannover 96", keys={"hamburg", "hannover"}, home_keys={"hamburg"},
              away_keys={"hannover"})
    idx = FixtureIndex({"soccer/ger.2": [m]})
    name = "LIVE | HANDBALL CLUB HAMBURG - TSV HANNOVER-BURGDORF | Tue 22 Dec 18:45 CET | DE: DYN PPV 5"
    assert sport_and_league(idx, "Handball Club Hamburg - Tsv Hannover-Burgdorf", name, NOW)[0] == "Handball"
    vb = "LIVE | SWD POWERVOLLEYS DÜREN - TV ROTTENBURG | Tue 22 Dec 18:40 CET | DE: DYN PPV 2"
    assert sport_and_league(idx, "Swd Powervolleys Düren - TV Rottenburg", vb, NOW)[0] == "Volleyball"


def test_language_version_needs_same_language_epg(tmp_path):
    """"CH: MY SPORTS 1 HD (FR)" ist die franzoesische Fassung mit eigenem Programm - nicht das EPG von MySports1.ch
    (deutsch). Gibt es die franzoesische Fassung in der Quelle, passt sie; "(DE)" in DE stoert nie."""
    src = xmltv({"MySports1.ch": "MySports 1", "SkySportBundesliga1.de": "Sky Sport Bundesliga 1"},
                {"MySports1.ch": SPORT, "SkySportBundesliga1.de": SPORT})
    _, rep = build(tmp_path, [src], [chan(1, "CH: MY SPORTS 1 HD (FR)"), chan(2, "CH: MY SPORTS 1 HD"),
                                     chan(3, "DE: SKY SPORT BUNDESLIGA 1 HD (DE)")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got == {"CH: MY SPORTS 1 HD (FR)": [], "CH: MY SPORTS 1 HD": ["MySports1.ch"],
                   "DE: SKY SPORT BUNDESLIGA 1 HD (DE)": ["SkySportBundesliga1.de"]}
    fr = xmltv({"MySports1.ch": "MySports 1", "MySports1F.ch": "MySports 1 FR"},
               {"MySports1.ch": SPORT, "MySports1F.ch": COOKING})
    _, rep = build(tmp_path, [fr], [chan(1, "CH: MY SPORTS 1 HD (FR)"), chan(2, "CH: MY SPORTS 1 HD")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got["CH: MY SPORTS 1 HD"] == ["MySports1.ch"] and "MySports1.ch" not in got["CH: MY SPORTS 1 HD (FR)"]
    prov = xmltv({"MySports1.ch": "CH: MY SPORTS 1 HD (FR)"}, {"MySports1.ch": SPORT})  # Anbieter-EPG-Anzeigename
    _, rep = build(tmp_path, [prov], [chan(1, "CH: MY SPORTS 1 HD (FR)"), chan(2, "CH: MY SPORTS 1 ᴿᴬᵂ")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got == {"CH: MY SPORTS 1 HD (FR)": [], "CH: MY SPORTS 1 ᴿᴬᵂ": ["MySports1.ch"]}


def test_uhd_channel_is_its_own_channel(tmp_path):
    """"Sky Sport Bundesliga UHD" ist ein eigener Sender: "SKY SPORT BUNDESLIGA 1 HD" bekommt nicht dessen EPG,
    "SKY SPORT BUNDESLIGA UHD" / "... 4K" schon."""
    src = xmltv({"skysportbundesligauhd.de": "Sky Sport Bundesliga UHD", "SkySportBundesliga.de": "Sky Sport Bundesliga"},
                {"skysportbundesligauhd.de": COOKING, "SkySportBundesliga.de": SPORT})
    _, rep = build(tmp_path, [src], [chan(1, "WOW: SKY SPORT BUNDESLIGA 1 ᴴᴰ ◉"), chan(2, "DE: SKY SPORT BUNDESLIGA UHD")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert "skysportbundesligauhd.de" not in got["WOW: SKY SPORT BUNDESLIGA 1 ᴴᴰ ◉"]
    assert got["DE: SKY SPORT BUNDESLIGA UHD"][:1] == ["skysportbundesligauhd.de"]
    # Anbieter-EPG: Anzeigename mit Streamqualitaet ("UK: ITV 1 4K") - die ID itv1.uk ist der normale Sender
    prov = xmltv({"itv1.uk": "UK: ITV 1 4K ◉", "SkySport4K.it": "Sky Sport 4K"}, {"itv1.uk": SPORT, "SkySport4K.it": SPORT})
    _, rep = build(tmp_path, [prov], [chan(1, "UK: ITV 1 ᴴᴰ"), chan(2, "IT: SKY SPORT ITALIA")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got == {"UK: ITV 1 ᴴᴰ": ["itv1.uk"], "IT: SKY SPORT ITALIA": []}


def test_provider_id_of_other_channel_is_ignored(tmp_path):
    """Echte Anbieterdaten: "SkySport1.de" steht auch bei "DE: SKY SPORT AUSTRIA 1 HEVC" und "DE: SKY SPORT BUNDESLIGA
    1 HEVC". Die freie Quelle fuehrt Sky Sport 1, Sky Sport Austria 1 und Sky Sport Bundesliga 1 als verschiedene
    Kanaele -> die ID gilt dort nicht, der Name entscheidet. Sky Sport 1 behaelt seine ID."""
    src = xmltv({"SkySport1.de": "Sky Sport 1", "SkySportAustria1.de": "Sky Sport Austria 1",
                 "SkySportBundesliga1.de": "Sky Sport Bundesliga 1"},
                {"SkySport1.de": SPORT, "SkySportAustria1.de": COOKING, "SkySportBundesliga1.de": SPORT[::-1]})
    _, rep = build(tmp_path, [src], [chan(1, "DE: SKY SPORT 1 HD", "SkySport1.de"),
                                     chan(2, "DE: SKY SPORT AUSTRIA 1 HEVC", "SkySport1.de"),
                                     chan(3, "DE: SKY SPORT BUNDESLIGA 1 HEVC", "SkySport1.de")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got == {"DE: SKY SPORT 1 HD": ["SkySport1.de"], "DE: SKY SPORT AUSTRIA 1 HEVC": ["SkySportAustria1.de"],
                   "DE: SKY SPORT BUNDESLIGA 1 HEVC": ["SkySportBundesliga1.de"]}


def test_provider_name_under_foreign_id_and_fuzzy_outvoting(tmp_path):
    """Anbieter-EPG listet "DE: SKY SPORT BUNDESLIGA 1 HEVC" unter "SkySport1.de" - der Name von "WOW: SKY SPORT
    BUNDESLIGA 1" (ohne eigene ID) landet dort nicht. Und zwei aehnliche Namen ("Sky Sport F1") ueberstimmen den genauen
    Treffer nicht."""
    prov = xmltv({"SkySport1.de": "DE: SKY SPORT BUNDESLIGA 1 HEVC"}, {"SkySport1.de": COOKING})
    free = xmltv({"SkySport1.de": "Sky Sport 1", "SkySportBundesliga1.de": "Sky Sport Bundesliga 1"},
                 {"SkySport1.de": COOKING, "SkySportBundesliga1.de": SPORT})
    f1a = xmltv({"SkySportF1.de": "Sky Sport F1"}, {"SkySportF1.de": COOKING})
    f1b = xmltv({"SKY.SPORT.F1.at": "Sky Sport F1"}, {"SKY.SPORT.F1.at": COOKING})
    _, rep = build(tmp_path, [prov, free, f1a, f1b], [chan(1, "WOW: SKY SPORT BUNDESLIGA 1 ᴴᴰ ◉")], provider=0)
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["SkySportBundesliga1.de"]


def test_short_name_and_spelling_keep_provider_id(tmp_path):
    """"US: PARAMOUNT HD" mit ID ParamountNetwork.us: "Paramount" ist die Kurzform, kein anderer Sender - die ID bleibt,
    auch wenn die freie Quelle "Paramount" (Paramount Channel) getrennt fuehrt. Ebenso Schreibvarianten."""
    src = xmltv({"ParamountNetwork.us": "Paramount Network", "ParamountChannel.es": "Paramount",
                 "atreseries.es": "Atreseries", "AtresSeries2.es": "A Tres Series"},
                {"ParamountNetwork.us": SPORT, "ParamountChannel.es": COOKING, "atreseries.es": SPORT,
                 "AtresSeries2.es": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "US: PARAMOUNT HD", "ParamountNetwork.us"),
                                     chan(2, "ES: A TRES SERIES ᴴᴰ", "atreseries.es")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got["US: PARAMOUNT HD"][:1] == ["ParamountNetwork.us"]
    assert got["ES: A TRES SERIES ᴴᴰ"][:1] == ["atreseries.es"]


def test_fuzzy_kept_when_exact_hit_is_empty(tmp_path):
    """Unscharfe Treffer fallen nur weg, wenn ein genauer Treffer Programm hat - ist der leer, bleibt der aehnliche."""
    empty = xmltv({"AdultAnimation.x": "Adult Animation"}, {})
    near = xmltv({"AdultAnimation.paramount+": "Adult Animation Channel"}, {"AdultAnimation.paramount+": COOKING})
    _, rep = build(tmp_path, [empty, near], [chan(1, "PRIME: ADULT ANIMATION ᴿᴬᵂ")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["AdultAnimation.paramount+"]


def test_same_channel_spelling_is_narrow():
    """Nur Fuellwort, doppelter Buchstabe oder Umlaut gelten als gleicher Sender - Zusaetze wie West, +1, UHD,
    Regionen oder Ziffern nie (2.7.4 hatte sonst West-, +1- und UHD-Sender wieder dem Hauptsender gegeben)."""
    from xtream_epg.matcher import _same_channel_spelling as same
    assert same("geo", "geotelevision") and same("buzzr", "buzzrtv")
    assert same("paramount", "paramountnetwork")
    assert same("atresseries", "atreseries") and same("mdrthueringen", "mdrthuringen")
    for key, lk in (("syfywest", "syfy"), ("itv2plus1", "itv2"), ("bbconesouthwest", "bbconesoutheast"),
                    ("skysportbundesliga1", "skysportbundesligauhd"), ("skysport1", "skysport2"),
                    ("skysportsnewshq", "skysportnews"), ("sport1", "sport")):
        assert not same(key, lk), (key, lk)


def test_west_feed_keeps_name_over_main_channel_id(tmp_path):
    """"US: SYFY WEST HD" mit Anbieter-ID Syfy.us: freie Quellen fuehren Syfy und Syfy West getrennt -
    der West-Sender bekommt das West-Programm, nicht das der Ostkueste."""
    src = xmltv({"Syfy.us": "Syfy", "SyfyPacific.us": "Syfy West"}, {"Syfy.us": SPORT, "SyfyPacific.us": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "US: SYFY WEST HD", "Syfy.us"), chan(2, "US: SYFY HD", "Syfy.us")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got["US: SYFY WEST HD"][:1] == ["SyfyPacific.us"]


def test_filler_words_and_platform_brackets(tmp_path):
    """"AXS" = "AXS TV", "WWE" = "WWE Network", "SYFYHD" = "Syfy", Plattform-Klammer der Quelle weg - aber nur als
    Variante: ein genauer Name gewinnt, und "West" bleibt erhalten."""
    from xtream_epg.matcher import name_keys_full
    keys, _, weak = name_keys_full("AXS TV (DirecTV US)")
    assert "axs" in keys and "axs" in weak
    assert "unimaswest" in name_keys_full("UniMás (West) (DirecTV US)")[0]
    assert "syfy" in name_keys_full("TV: SYFYHD")[0] and "nbatv" in name_keys_full("PRIME: NBA TV HDTV")[0]
    assert "victorychannel" in name_keys_full("US: THE VICTORY CHANNEL HD")[0]
    src = xmltv({"AXS.TV.us2": "AXS TV (DirecTV US)", "WWE.Network.us2": "WWE Network (DirecTV US)",
                 "Golf.de": "Golf", "Golf.Channel.us2": "Golf Channel (DirecTV US)"},
                {"AXS.TV.us2": SPORT, "WWE.Network.us2": COOKING, "Golf.de": SPORT, "Golf.Channel.us2": COOKING})
    _, rep = build(tmp_path, [src], [chan(1, "AT&T: AXS ᴿᴬᵂ"), chan(2, "US: WWE HD"), chan(3, "US: GOLF CHANNEL HD")])
    got = {c["name"]: [m[1] for m in rep["epg"].get(c["out"], {}).get("m", [])] for c in rep["channels"]}
    assert got["AT&T: AXS ᴿᴬᵂ"] == ["AXS.TV.us2"] and got["US: WWE HD"] == ["WWE.Network.us2"]
    assert got["US: GOLF CHANNEL HD"] == ["Golf.Channel.us2"]  # genauer Name vor Variante "golf"


def test_variant_never_outvotes_exact_name(tmp_path):
    """"Comedy TV": zwei Quellen kennen genau "Comedy TV", eine nur "OSN Comedy" (Variante "comedy") - auch mit mehr
    Stimmen fuer andere Programme gewinnt der genaue Name; Varianten nur ohne genauen Treffer."""
    exact = xmltv({"ComedyTV.us": "Comedy TV"}, {"ComedyTV.us": SPORT})
    var1 = xmltv({"OSNComedy.osn": "Comedy"}, {"OSNComedy.osn": COOKING})
    var2 = xmltv({"Comedy.x": "Comedy Channel"}, {"Comedy.x": COOKING})
    _, rep = build(tmp_path, [exact, var1, var2], [chan(1, "TV: COMEDY TV ᴿᴬᵂ")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["ComedyTV.us"]
    assert {r[1] for r in e["r"] if r[5] == "variant"} == {"OSNComedy.osn", "Comedy.x"}


def test_variant_used_when_exact_name_is_only_foreign(tmp_path):
    """"UK: ARIRANG TV": den genauen Namen kennt nur eine koreanische Quelle (faellt als fremdes Land weg), eine
    britische nur "Arirang" - dann zaehlt die Variante, statt dass der Sender gar kein EPG bekommt."""
    kr = xmltv({"Arirang.kr": "Arirang TV"}, {"Arirang.kr": SPORT})
    uk = xmltv({"Arirang.uk": "Arirang"}, {"Arirang.uk": SPORT})
    _, rep = build(tmp_path, [kr, uk], [chan(1, "UK: ARIRANG TV")])
    e = rep["epg"][rep["channels"][0]["out"]]
    assert [m[1] for m in e["m"]] == ["Arirang.uk"]
