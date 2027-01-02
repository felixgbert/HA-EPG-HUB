"""Schutz vor Teil-Listen des Anbieters und schlanke Film-/Serienliste."""
from xtream_epg import shrink_guard as G
from xtream_epg.lineup import PLOT_MAX, slim_item

A, B = G.account_key("http://a", "u"), G.account_key("http://b", "u")


def test_partial_list_is_held_back_for_a_day():
    st = {}
    assert not G.keep_old(st, "live", A, 0, 58000, 0)
    assert G.keep_old(st, "live", A, 58000, 1200, 100)
    assert G.keep_old(st, "live", A, 58000, 1300, 100 + G.HOLD - 1)
    assert not G.keep_old(st, "live", A, 58000, 1300, 100 + G.HOLD)  # dauerhaft kleiner: uebernehmen


def test_recovery_restarts_the_clock_and_lists_are_independent():
    st = {}
    assert G.keep_old(st, "vod", A, 1000, 10, 0)
    assert not G.keep_old(st, "series", A, 1000, 990, 0)
    assert not G.keep_old(st, "vod", A, 1000, 1000, 50)
    assert G.keep_old(st, "vod", A, 1000, 10, G.HOLD + 10)


def test_normal_changes_small_lists_and_new_account_pass():
    st = {}
    assert not G.keep_old(st, "live", A, 1000, 500, 0)
    assert not G.keep_old(st, "live", A, 199, 1, 0)
    assert not G.keep_old(st, "live", B, 58000, 3000, 0)  # anderer Anbieter: andere Groesse ist normal
    assert "http" not in str(st)


def test_slim_item_keeps_fields_but_not_the_bulk():
    item = {"series_id": 7, "name": "Dark", "cover": "http://x/1.jpg", "plot": "a" * 900, "cast": "b" * 300,
            "director": "c", "backdrop_path": ["http://x/2.jpg"] * 4, "rating": "8.7", "youtube_trailer": None}
    out = slim_item(item)
    assert out.keys() == item.keys() and len(out["plot"]) == PLOT_MAX
    assert out["cast"] == out["director"] == "" and out["backdrop_path"] == [] and out["youtube_trailer"] is None
    assert (out["series_id"], out["name"], out["cover"], out["rating"]) == (7, "Dark", "http://x/1.jpg", "8.7")
    assert len(item["plot"]) == 900  # Original bleibt fuer die weitere Aufbereitung
