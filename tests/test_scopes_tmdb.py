"""Zugang je Land, "Nur Sport", Serien per TMDB nach Streaming-Dienst."""
import asyncio
import time

import aiohttp
from aiohttp import web

from xtream_epg import lineup as L
from xtream_epg import tmdb


# ---------- Zugang je Land ----------
def test_build_live_reports_category_country():
    chans = [{"id": 1, "name": "DE: ZDF HD", "cat": "3", "epg": ""}, {"id": 2, "name": "UK: BBC ONE HD", "cat": "4", "epg": ""}]
    res = L.build_live(chans, [["3", "DE| VOLLPROGRAMM"], ["4", "UK| ENTERTAINMENT"]], rows={}, epg_has=set(),
                       quality={}, cfg={"countries": ["de", "uk"], "top_count": 34}, ids={}, cat_ids={})
    assert set(res["cat_cc"].values()) == {"de", "uk"}
    assert {res["cat_cc"][c["category_id"]] for c in res["categories"]} == {"de", "uk"}


# ---------- Nur Sport ----------
def test_sport_only_country_has_no_top_group():
    chans = [{"id": 1, "name": "UK: BBC ONE HD", "cat": "4", "epg": ""},
             {"id": 2, "name": "UK: SKY SPORTS MAIN EVENT HD", "cat": "4", "epg": ""}]
    cats = [["4", "UK| ENTERTAINMENT"]]
    base = {"countries": ["uk"], "full": [], "top_count": 34}
    top = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg=base, ids={}, cat_ids={})
    sport = L.build_live(chans, cats, rows={}, epg_has=set(), quality={}, cfg={**base, "sport_only": ["uk"]},
                         ids={}, cat_ids={})
    names = lambda res: {c["category_name"]: [s["name"] for s in res["streams"] if s["cat"] == int(c["category_id"])]
                         for c in res["categories"]}
    assert any("Top" in g for g in names(top)) and "BBC One" in sum(names(top).values(), [])
    assert not any("Top" in g for g in names(sport)) and "BBC One" not in sum(names(sport).values(), [])
    assert any("Sky Sports" in n for n in sum(names(sport).values(), []))


# ---------- TMDB ----------
def test_tmdb_helpers():
    assert tmdb.auth("abc123")[1] == {"api_key": "abc123"}
    assert tmdb.auth("eyJhbGciOi.x.y")[0]["Authorization"].startswith("Bearer ")
    now = time.time()
    assert tmdb.fresh({"s": "Netflix", "t": now - 100 * 86400}, now)
    assert not tmdb.fresh({"s": "", "t": now - 40 * 86400}, now)  # ohne Treffer: nach 30 Tagen erneut
    assert not tmdb.fresh(None, now)
    provs = [{"provider_name": "Joyn Plus", "display_priority": 9}, {"provider_name": "Apple TV Plus", "display_priority": 2},
             {"provider_name": "Netflix", "display_priority": 5}]
    assert tmdb.pick_service(provs, L._vod_brand) == "Apple TV+"
    assert tmdb.pick_service([{"provider_name": "Unbekannt TV"}], L._vod_brand) == ""


SERIES_CATS = [{"category_id": "1", "category_name": "DE| 4K"}, {"category_id": "2", "category_name": "DE| NETFLIX SERIEN"}]
SERIES = [{"series_id": 1, "name": "Severance (2022)", "category_id": "1"},
          {"series_id": 2, "name": "Unbekannt (2020)", "category_id": "1"},
          {"series_id": 3, "name": "Dark (2017)", "category_id": "2"}]


def _series(services=None):
    return L.build_vod(SERIES, SERIES_CATS, id_field="series_id", langs=["DE"], hidden_groups=set(), cat_ids={},
                       prefix="s:", services=services, min_group=1)


def test_build_vod_resolves_collection_groups():
    res = _series()
    assert sorted(t for _, t, _, _, _ in res["unresolved"]) == ["Severance", "Unbekannt"]  # Netflix-Serie nicht
    assert ("DE|severance 2022", "Severance", "2022", "DE", "tv") in res["unresolved"]
    assert [c["category_name"] for c in res["categories"]] == ["DE | Netflix", "DE | Serien"]  # keine 4K-Gruppe
    res = _series({"DE|severance 2022": "Apple TV+", "DE|unbekannt 2020": ""})
    groups = {c["category_name"]: [i["name"] for i in res["items"] if i["category_id"] == c["category_id"]]
              for c in res["categories"]}
    assert groups["DE | Apple TV+"] == ["Severance (2022)"]
    assert groups["DE | Serien"] == ["Unbekannt (2020)"]  # bekannt ohne Dienst: "Serien", keine erneute Abfrage
    assert res["unresolved"] == []


def test_tmdb_resolve_against_fake_api():
    async def main():
        calls = []

        async def search(request):
            calls.append(("search", request.query.get("query"), request.query.get("api_key")))
            q = request.query["query"]
            return web.json_response({"results": [{"id": 7}] if q == "Severance" else []})

        async def providers(request):
            return web.json_response({"results": {"DE": {"flatrate": [{"provider_name": "Apple TV Plus",
                                                                       "display_priority": 1}]}}})

        app = web.Application()
        app.router.add_get("/3/search/tv", search)
        app.router.add_get("/3/tv/7/watch/providers", providers)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        old, tmdb.API = tmdb.API, f"http://127.0.0.1:{port}/3"
        try:
            cache = {}
            async with aiohttp.ClientSession() as session:
                done, found, error = await tmdb.resolve(
                    session, "key1", [("a", "Severance", "2022", "DE"), ("b", "Unbekannt", "2020", "DE")],
                    cache, L._vod_brand)
            assert (done, found, error) == (2, 1, None)
            assert cache["a"]["s"] == "Apple TV+" and cache["b"]["s"] == ""
            assert ("search", "Severance", "key1") in calls
            assert sum(c[1] == "Unbekannt" for c in calls) == 2  # mit Jahr, dann ohne Jahr
        finally:
            tmdb.API = old
            await runner.cleanup()

    asyncio.run(main())


def test_tmdb_bad_key_stops():
    async def main():
        async def deny(request):
            return web.Response(status=401)

        app = web.Application()
        app.router.add_get("/3/search/tv", deny)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        old, tmdb.API = tmdb.API, f"http://127.0.0.1:{port}/3"
        try:
            cache = {}
            async with aiohttp.ClientSession() as session:
                done, found, error = await tmdb.resolve(session, "bad", [(str(i), f"T{i}", "", "DE") for i in range(20)],
                                                        cache, L._vod_brand)
            assert done == 0 and error == "TMDB-Schlüssel ungültig" and cache == {}
        finally:
            tmdb.API = old
            await runner.cleanup()

    asyncio.run(main())


def test_vod_groups_cleanup_and_movie_lookup():
    cats = [{"category_id": "1", "category_name": "DE| BLURAY FILME"}, {"category_id": "2", "category_name": "DE| FILME 1940/2024"},
            {"category_id": "3", "category_name": "DE| FILME 2025/2026"}, {"category_id": "4", "category_name": "DE| HBO MAX"},
            {"category_id": "5", "category_name": "DE| WESTERN"}, {"category_id": "6", "category_name": "DE| SHOWTIME"},
            {"category_id": "7", "category_name": "DE| KINDER 4K"}]
    items = [{"stream_id": 1, "name": "Dune (2021)", "category_id": "1"},
             {"stream_id": 2, "name": "Heat (1995)", "category_id": "2"},
             {"stream_id": 3, "name": "Neu (2026)", "category_id": "3"},
             {"stream_id": 4, "name": "Dune (2021)", "category_id": "4"},  # gleicher Titel: Dienst gewinnt
             {"stream_id": 5, "name": "Rio Bravo (1959)", "category_id": "5"},
             {"stream_id": 6, "name": "Rio Bravo (1959)", "category_id": "1"},  # Bluray verdraengt Genre nicht
             {"stream_id": 7, "name": "Dexter (2006)", "category_id": "6"},
             {"stream_id": 8, "name": "Bambi (1942)", "category_id": "7"},
             {"stream_id": 9, "name": "Alien (1979)", "category_id": "2"}]
    res = L.build_vod(items, cats, id_field="stream_id", langs=["DE"], hidden_groups=set(), cat_ids={}, prefix="m:",
                      services={"m|DE|heat 1995": "Netflix"}, year=2026, min_group=1)
    groups = {c["category_name"]: [i["name"] for i in res["items"] if i["category_id"] == c["category_id"]]
              for c in res["categories"]}
    assert groups == {"DE | Netflix": ["Heat (1995)"], "DE | Paramount+": ["Dexter (2006)"],
                      "DE | HBO Max": ["Dune (2021)"], "DE | Kinder": ["Bambi (1942)"],
                      "DE | Western": ["Rio Bravo (1959)"],
                      "DE | Filme": ["Alien (1979)", "Neu (2026)"]}  # Jahrgang ist keine Gruppe
    assert sorted(res["unresolved"]) == [("m|DE|alien 1979", "Alien", "1979", "DE", "movie"),
                                         ("m|DE|neu 2026", "Neu", "2026", "DE", "movie")]
    assert L.generic_group("2020 & Old", 2026) and L.generic_group("Serie", 2026)
    assert L.generic_group("Películas 2026", 2026) and L.generic_group("New Release")
    assert not L.generic_group("Series (TR)", 2026) and not L.generic_group("Studio Ghibli")


def test_tmdb_best_result_needs_matching_title():
    res = [{"id": 1, "name": "Dark Matter"}, {"id": 2, "name": "Dark", "original_name": "Dark"}]
    assert tmdb.best_result(res, "Dark", False)["id"] == 2
    assert tmdb.best_result([{"id": 1, "name": "Dark Matter"}], "Dark", False) is None  # kein Raten ohne Jahr
    assert tmdb.best_result([{"id": 1, "name": "Dark Matter"}], "Dark", True)["id"] == 1  # Jahr schon geprueft
    assert tmdb.best_result([{"id": 3, "title": "Die fabelhafte Welt der Amélie"}],
                            "Die fabelhafte Welt der Amelie", False)["id"] == 3
    assert tmdb.cache_stats({"a": {"s": "Netflix", "t": 100}, "b": {"s": "", "t": 100}}, now=200) == \
        {"cached": 2, "cached_found": 1}


def test_tmdb_busy_is_not_cached_as_miss():
    """429/5xx: Titel nicht 30 Tage als "ohne Treffer" merken, sondern spaeter erneut fragen."""
    async def main():
        async def busy(request):
            return web.Response(status=503)

        app = web.Application()
        app.router.add_get("/3/search/tv", busy)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        old, tmdb.API = tmdb.API, f"http://127.0.0.1:{port}/3"
        try:
            cache = {}
            async with aiohttp.ClientSession() as session:
                done, found, error = await tmdb.resolve(session, "k", [("a", "Severance", "", "DE")], cache,
                                                        L._vod_brand)
            assert done == 0 and cache == {} and "ausgelastet" in error
        finally:
            tmdb.API = old
            await runner.cleanup()

    asyncio.run(main())
