"""Kuratierte Playlist: Namen, Laender, Doppelte, Gruppen, Filme."""
from xtream_epg import lineup as L

CATS = [["1", "DE| WOW ENTERTAINMENT"], ["2", "DE| SKY GO CINEMA"], ["3", "DE| VOLLPROGRAMM"],
        ["4", "UK| ENTERTAINMENT"], ["5", "FR| GENERAL"], ["6", "DE| DOKU ᴴᴰ"], ["7", "DE| PPV"], ["8", "US| LOCALS"]]


def ch(i, name, cat, **kw):
    return {"id": i, "name": name, "cat": cat, "epg": kw.pop("epg", ""), **kw}


CHANNELS = [
    ch(1, "DE: SKY CINEMA PREMIEREN 4K", "1"),
    ch(2, "DE: Sky Cinema Premieren FHD", "2"),
    ch(3, "DE: Sky Cinema Premieren (MOBILE)", "2"),
    ch(4, "DE: ZDF HD", "3", epg="zdf.de"),
    ch(5, "DE: DAS ERSTE ᴴᴰ", "3"),
    ch(6, "UK: BBC ONE HD", "4"),
    ch(7, "FR: TF1 HD", "5"),
    ch(8, "DE: SPIEGEL GESCHICHTE", "6"),
    ch(9, "DE: SOMETHING NEW", "6"),
    ch(10, "##### DOKU #####", "6"),
    ch(11, "LIVE | Bayern - Dortmund | 8K EXCLUSIVE | DE: PPV 1", "7"),
    ch(12, "DE: RTL HD", "3"),
    ch(13, "DE: DAZN 1 (WEB)", "3"),
    ch(14, "DE: DAZN 2", "3"),
]


def build(**cfg):
    ids, cat_ids = {}, {}
    res = L.build_live(CHANNELS, CATS, rows={"4": "zdf.de"}, epg_has={"zdf.de"},
                       quality=cfg.pop("quality", {}), cfg={"countries": ["de", "uk"], "top_count": 34, **cfg}, ids=ids, cat_ids=cat_ids)
    return res, ids, cat_ids


def test_tidy():
    assert L.tidy("DE: SKY CINEMA PREMIEREN 4K") == "Sky Cinema Premieren"
    assert L.tidy("DE: DAZN 1 (WEB)") == "DAZN 1"
    assert L.tidy("|DE| ProSieben MAXX ᴿᴬᵂ") == "ProSieben MAXX"
    assert L.tidy("DE: SAT.1 GOLD HD") == "Sat.1 Gold"
    assert L.tidy("UK: BBC ONE HD") == "BBC One"
    assert L.tidy("DE: UHD 1") == "UHD 1"
    assert L.tidy("US: WWE RAW") == "WWE"  # Tag am Ende - bewusst in Kauf genommen
    assert L.tidy("DE: KIKA HD") == "KiKA"


def test_tidy_title():
    assert L.tidy_title("DE - THE BATMAN - 2022 [4K]") == "The Batman (2022)"
    assert L.tidy_title("|EN| Charlotte's Web (2006)") == "Charlotte's Web (2006)"
    assert L.tidy_title("DE: Oppenheimer", "2023-07-20") == "Oppenheimer (2023)"


def test_live_merges_packages_and_picks_best_source():
    res, ids, _ = build()
    labels = [g["label"] for g in res["groups"]]
    assert labels[:3] == ["DE | Top-Sender", "DE | Sport", "DE | Unterhaltung"]  # nach Inhalt
    sky = next(g for g in res["groups"] if g["label"] == "DE | Unterhaltung")
    assert len(sky["channels"]) == 1  # WOW + SKY GO + MOBILE = ein Sender
    c = sky["channels"][0]
    assert c["name"] == "Sky Cinema Premieren" and c["src"] == [1, 2, 3]  # laut Name 4K zuerst
    assert "UK | Top-Sender" in labels and not any(lab.startswith("FR") for lab in labels)
    assert res["countries"]["fr"] == 1
    doku = next(g for g in res["groups"] if g["label"] == "DE | Dokus & Wissen")
    # eigene Regel ("Spiegel Geschichte", einheitlich geschrieben) und Kategorie des Anbieters ("DOKU") fuer Unbekannte
    assert [c["name"] for c in doku["channels"]] == ["SPIEGEL Geschichte", "Something New"]
    ppv = next(g for g in res["groups"] if g["label"] == "DE | Events & PPV")  # Events nach ihrem Paket
    assert [c["name"] for c in ppv["channels"]] == ["PPV 1"] and res["groups"][-2] is ppv
    top = next(g for g in res["groups"] if g["label"] == "DE | Top-Sender")
    assert [x["name"] for x in top["channels"]] == ["Das Erste", "ZDF", "RTL"]
    assert top["channels"][1]["epg"] == "zdf.de" and top["channels"][1]["has_epg"]
    sport = next(g for g in res["groups"] if g["label"] == "DE | Sport")
    assert [x["name"] for x in sport["channels"]] == ["DAZN 1", "DAZN 2"]


def test_measured_quality_beats_name():
    res, _, _ = build(quality={"1": {"q": "FHD"}, "2": {"err": "HTTP 404"}, "3": {"q": "HD"}})
    sky = next(g for g in res["groups"] if g["label"] == "DE | Unterhaltung")["channels"][0]
    assert sky["src"] == [1, 3, 2]


def test_ids_stable_and_overrides():
    res, ids, cat_ids = build()
    first = {s["name"]: s["id"] for s in res["streams"]}
    key = "de|skycinemapremieren"
    res2 = L.build_live(CHANNELS[::-1], CATS, rows={}, epg_has=set(), quality={}, ids=ids, cat_ids=cat_ids, cfg={
        "countries": ["de"], "renames": {key: "Sky Premieren"}, "moves": {key: "DE | Unterhaltung"},
        "hidden": ["de|rtl"], "group_names": {"DE | Sport": "DE | Sport Live"}, "group_order": ["DE | Unterhaltung"]})
    names = {s["name"]: s["id"] for s in res2["streams"]}
    assert names["Sky Premieren"] == first["Sky Cinema Premieren"]
    assert "RTL" not in names and res2["categories"][0]["category_name"] == "DE | Unterhaltung"
    assert any(c["category_name"] == "DE | Sport Live" for c in res2["categories"])


def test_country_categories():
    assert L.country_categories(CHANNELS, CATS, {"uk"}) == {"4"}


def test_vod():
    cats = [{"category_id": "10", "category_name": "DE| NETFLIX FILME"}, {"category_id": "11", "category_name": "DE| 4K FILME"},
            {"category_id": "12", "category_name": "FR| FILMS"}, {"category_id": "13", "category_name": "EN| ACTION"}]
    items = [
        {"stream_id": 1, "name": "DE - THE BATMAN (2022)", "category_id": "10"},
        {"stream_id": 2, "name": "DE: The Batman 2022 4K", "category_id": "11"},
        {"stream_id": 3, "name": "FR: Le Film", "category_id": "12"},
        {"stream_id": 4, "name": "EN: Heat", "category_id": "13", "year": "1995"},
    ]
    res = L.build_vod(items, cats, id_field="stream_id", langs=["DE", "EN"], hidden_groups=set(), cat_ids={}, prefix="m:", min_group=1)
    assert [c["category_name"] for c in res["categories"]] == ["DE | Netflix", "EN | Action"]
    batman = next(i for i in res["items"] if i["name"] == "The Batman (2022)")
    assert batman["stream_id"] == 2 and batman["category_id"] == res["categories"][0]["category_id"]
    assert res["ids"] == {"2", "4"}
    assert res["available"] == {"DE": 2, "FR": 1, "EN": 1}  # alle Sprachen des Anbieters, fuer die Auswahl
    fr = L.build_vod(items, cats, id_field="stream_id", langs=["fr"], hidden_groups=set(), cat_ids={}, prefix="m:", min_group=1)
    assert [c["category_name"] for c in fr["categories"]] == ["FR | Films"]


def test_vod_language():
    assert [L.vod_language(n) for n in ("DE| NETFLIX", "GERMANY SERIE", "ESPAÑA NETFLIX", "ENGLISH KIDS",
                                        "NETFLIX SERIES ⁴ᴷ", "TURKISH NETFLIX", "PT/BR SERIE", "LATINO SERIE")] == \
        ["DE", "DE", "ES", "EN", "EN", "TR", "PT", "LATAM"]
    assert [L.vod_language(n) for n in ("أفلام مصرية", "BN - Bengali", "DANSKE FILM", "ACTION")] == ["XX", "BN", "DK", "EN"]
    assert L.category_label("GERMANY NETFLIX") == "Netflix"


def test_limited_country_keeps_sport_and_top_channels():
    chans = [
        ch(1, "UK: BBC ONE HD", "4"), ch(2, "UK: BBC 1 FHD", "4"), ch(3, "UK: BBC ONE EAST", "4"),
        ch(4, "UK: SKY SPORTS PREMIER LEAGUE 4K", "4"), ch(5, "UK: ALIBI", "4"), ch(6, "UK: TNT SPORTS 1", "4"),
        ch(7, "UK: Arsenal vs Chelsea 20:00", "9"), ch(8, "UK: Friends", "10"), ch(9, "DE: VOX HD", "3"),
    ]
    cats = CATS + [["9", "UK| LIVE FOOTBALL PPV"], ["10", "UK| 24/7 COMEDY"]]
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={},
                       cfg={"countries": ["de", "uk"], "full": ["de"], "quality_tag": True}, ids={}, cat_ids={})
    names = [s["name"] for s in res["streams"]]
    assert "VOX" in names  # Deutschland komplett
    assert names.count("BBC One") == 1  # "BBC One"/"BBC 1": ein Sender
    assert "Sky Sports Premier League" in names and "TNT Sports 1" in names
    assert "Alibi" not in names and "BBC One East" not in names and "Friends" not in names
    assert any("Arsenal" in n for n in names)


def test_quality_tag_only_when_measured():
    assert L.with_quality("ZDF", "HD", True) == "ZDF HD"
    assert L.with_quality("ZDF", "4K", False) == "ZDF"  # Angabe des Anbieters zaehlt nicht
    assert L.with_quality("ZDF HD", "FHD", True) == "ZDF HD"  # eigener Name mit Angabe bleibt
    assert L.with_quality("ZDF", None, True) == "ZDF"
    res, _, _ = build(quality_tag=True, quality={"1": {"q": "FHD"}})
    names = {s["name"] for s in res["streams"]}
    assert "Sky Cinema Premieren FHD" in names  # gemessen: FHD, obwohl "4K" im Namen stand
    assert "ZDF" in names  # "ZDF HD" beim Anbieter, aber nicht gemessen


def test_limited_country_groups_and_loops():
    chans = [ch(1, "UK: BBC ONE HD", "4"), ch(2, "UK: SKY SPORTS F1", "4"), ch(3, "UK: EUROSPORT 1", "4"),
             ch(4, "UK: Arsenal vs Chelsea", "9"), ch(5, "DE: 24/7 Simpsons", "3"), ch(6, "DE: VOX", "3"),
             ch(7, "DE: Tatort", "11"), ch(8, "IT: RAI 1 HD", "12"), ch(9, "IT: SKY SPORT CALCIO", "12"),
             ch(10, "IT: CANALE 5", "12"), ch(11, "IT: REAL TIME", "12")]
    cats = CATS + [["9", "UK| LIVE FOOTBALL PPV"], ["11", "DE| 24/7 KRIMI"], ["12", "IT| GENERALE"]]
    cfg = {"countries": ["de", "uk", "it"], "full": ["de"], "no_247": True}
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg=cfg, ids={}, cat_ids={})
    groups = {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}
    assert groups["UK | Top-Sender"] == ["BBC One"]
    assert groups["UK | Sport"] == ["Sky Sports F1", "Eurosport 1"]  # Anbieter-Reihenfolge: Sky vor Sport
    assert groups["IT | Top-Sender"] == ["Rai 1", "Canale 5"] and groups["IT | Sport"] == ["Sky Sport Calcio"]
    names = [s["name"] for s in res["streams"]]
    assert "VOX" in names and "24/7 Simpsons" not in names and "Tatort" not in names and "Real Time" not in names
    labels = [g["label"] for g in res["groups"]]
    assert labels.index("UK | Top-Sender") < labels.index("UK | Sport") < labels.index("UK | Events: Football")
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg={**cfg, "no_247": False}, ids={},
                       cat_ids={})
    assert "Tatort" in [s["name"] for s in res["streams"]]


def test_top_channel_found_in_any_source():
    chans = [ch(1, "ES: LA1", "13"), ch(2, "ES: LA 1 HD", "13"), ch(3, "ES: LA 2", "13")]
    res = L.build_live(chans, CATS + [["13", "ES| TDT"]], rows={}, epg_has=set(), quality={},
                       cfg={"countries": ["es"]}, ids={}, cat_ids={})
    groups = {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}
    assert groups == {"ES | Top-Sender": ["La 1", "La 2"]}


def test_genres_aliases_and_event_packages():
    """Deutschland nach Inhalt: eigene Regeln, Woerter im Namen, Kategorie; Doppelte unter anderem Namen zusammen;
    Event-Pakete ohne Zusatz ("Exclusive", "Sky Go") in einer Gruppe; die Schweiz nutzt die deutschen Regeln."""
    cats = [["1", "DE| GENERAL HD/4K"], ["2", "DE| JOYN ᴿᴬᵂ"], ["3", "DE| KIDS HD/4K"], ["4", "DE| DAZN PPV"],
            ["5", "DE| DAZN PPV SKY GO"], ["6", "DE| DISCOVERY+ PPV"], ["7", "CH| GENERAL"]]
    chans = [ch(1, "DE: NITRO HD", "1"), ch(2, "DE: RTL NITRO", "2"), ch(3, "DE: HR HD", "1"),
             ch(4, "JOYN: HESSISCHER RUNDFUNK", "2"), ch(5, "DE: SKY ATLANTIC HD", "1"), ch(6, "DE: KINO HITS", "2"),
             ch(7, "DE: UNKNOWN KIDS STUFF", "1"), ch(8, "DE: MAUS TV", "3"), ch(9, "DE: QVC", "1"),
             ch(10, "DE: Bayern vs Dortmund | DE: DAZN PPV 1", "4"), ch(11, "DE: DAZN PPV 2", "5"),
             ch(12, "DE: DISCOVERY+ PPV 1", "6"), ch(13, "CH: DISNEY CHANNEL", "7"), ch(14, "DE: WAS GANZ NEUES", "1")]
    res = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg={"countries": ["de", "ch"], "top_count": 34}, ids={},
                       cat_ids={})
    groups = {g["label"]: [c["name"] for c in g["channels"]] for g in res["groups"]}
    assert groups["DE | Top-Sender"] == ["RTL NITRO"]  # Nitro = RTL Nitro, ein Sender
    assert groups["DE | Regional"] == ["hr-fernsehen"]  # HR = Hessischer Rundfunk
    # Filme, Serien und Shows: eine Gruppe, bekannte Marken zuerst, Unbekanntes alphabetisch
    assert groups["DE | Unterhaltung"] == ["Sky Atlantic", "Kino Hits", "Was Ganz Neues"]
    assert groups["DE | Kinder"] == ["Maus TV", "Unknown Kids Stuff"]  # Wort im Namen, Kategorie "KIDS"
    assert groups["DE | Shopping"] == ["QVC"] and groups["CH | Kinder"] == ["Disney Channel"]
    assert sorted(groups["DE | Events: DAZN"]) == ["DAZN PPV 1", "DAZN PPV 2"]
    assert groups["DE | Events: Discovery+"] == ["Discovery+ PPV 1"]
    labels = list(groups)
    assert labels.index("DE | Unterhaltung") < labels.index("DE | Kinder") \
        < labels.index("DE | Regional") < labels.index("DE | Events: DAZN")


DAZN = [ch(i, f"DE: DAZN 1 {tag}".strip(), "3", epg="dazn1.de") for i, tag in enumerate(
    ["4K", "UHD", "4K", "FHD", "FHD", "FHD", "HD", "HD", "", "SD", "SD", "LQ"], start=101)]


def _dazn(versions, quality=None, chans=None, ids=None, **cfg):
    return L.build_live(chans or DAZN, CATS, rows={"101": "dazn1.de"}, epg_has={"dazn1.de"}, quality=quality or {},
                        cfg={"countries": ["de"], "quality_tag": True, "versions": versions, **cfg},
                        ids={} if ids is None else ids, cat_ids={})["streams"]


def test_versions_per_quality():
    live = _dazn(2)
    assert [s["name"] for s in live] == ["DAZN 1 4K", "DAZN 1 4K (2)", "DAZN 1 FHD", "DAZN 1 FHD (2)", "DAZN 1 HD",
                                         "DAZN 1 HD (2)", "DAZN 1 SD", "DAZN 1 SD (2)"]
    assert [s["src"][0] for s in live] == [101, 102, 104, 105, 107, 108, 110, 111]
    assert all(s["epg"] == "dazn1.de" and sorted(s["src"]) == list(range(101, 113)) for s in live)
    assert live[2]["src"][:3] == [104, 106, 105]  # Ersatz: gleiche Qualitaet, nicht gezeigte zuerst
    assert len({s["id"] for s in live}) == 8 and [s["num"] for s in live] == list(range(1, 9))
    assert len(_dazn(1)) == 4 and len(_dazn(3)) == 12
    assert len(_dazn(0)) == 1  # wie bis 2.13


def test_versions_use_measurements_and_skip_failures():
    q = {"101": {"q": "FHD"}, "102": {"err": "HTTP 404"}, "104": {"q": "FHD"}}
    live = _dazn(2, q)
    assert [s["src"][0] for s in live][:4] == [103, 101, 104, 107]  # 102 nur noch Ersatz
    assert [s["name"] for s in live][:3] == ["DAZN 1 4K", "DAZN 1 FHD", "DAZN 1 FHD (2)"]
    assert [s["src"][0] for s in live if not s.get("ver")] == [101]  # gemessen und laeuft: behaelt die ID des Senders
    assert all(102 in s["src"] and s["src"][0] != 102 for s in live)
    assert len(_dazn(2, {str(i): {"err": "x"} for i in range(101, 113)})) == 1  # nichts laeuft: ein Eintrag


def test_versions_keep_ids_and_names_distinct():
    ids: dict = {}
    old = _dazn(0, ids=ids)[0]["id"]
    live = _dazn(2, ids=ids)
    assert live[0]["id"] == old  # Favoriten bleiben auf der besten Version
    assert [s["id"] for s in _dazn(2, ids=ids, chans=DAZN[::-1])] == [s["id"] for s in live]
    key = live[0]["key"]
    for name, tag in (("Mein DAZN", True), ("Mein DAZN FHD", True), ("Mein DAZN FHD", False)):
        names = [s["name"] for s in _dazn(2, renames={key: name}, quality_tag=tag)]
        assert len(set(names)) == 8, names
    assert [s["name"] for s in _dazn(2, renames={key: "Mein DAZN FHD"})][:3] == [
        "Mein DAZN 4K", "Mein DAZN 4K (2)", "Mein DAZN FHD"]
    assert _dazn(2, hidden=[key]) == []
    assert [s["name"] for s in _dazn(2, chans=DAZN[:1])] == ["DAZN 1"]  # eine Version: nur Gemessenes im Namen
