"""Streams ueber Home Assistant durchreichen: Signaturen, HLS-Umschreiben, Weitergabe mit echtem HTTP."""
import asyncio

import aiohttp
from aiohttp import web

from xtream_epg import stream_proxy as P
from xtream_epg.stream_log import StreamLog

KEY = P.link_key("geheim")


def test_link_roundtrip_and_tamper():
    link = P.make_link("http://ha:8123", KEY, "http://cdn/seg1.ts?token=a", now=1000)
    exp, sig, enc = link.split(P.HLS_PATH + "/", 1)[1].split("/")
    assert P.open_link([P.link_key("x"), KEY], exp, sig, enc, now=1000) == (1, "http://cdn/seg1.ts?token=a")
    assert P.open_link([KEY], exp, sig, enc, now=1000 + P.LINK_TTL + 1) is None  # abgelaufen
    assert P.open_link([KEY], exp, "0" * 32, enc, now=1000) is None  # falsche Signatur
    assert P.open_link([P.link_key("anders")], exp, sig, enc, now=1000) is None  # anderes Passwort
    other = P.make_link("http://ha", KEY, "http://evil/x", now=1000).rsplit("/", 1)[1]
    assert P.open_link([KEY], exp, sig, other, now=1000) is None  # Ziel ausgetauscht
    bad = P.make_link("http://ha", KEY, "file:///etc/passwd", now=1000).split(P.HLS_PATH + "/", 1)[1].split("/")
    assert P.open_link([KEY], *bad, now=1000) is None  # nur http(s)


def test_rewrite_playlist():
    text = ("#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n#EXTINF:10,\nseg1.ts\n"
            "#EXTINF:10,\nhttp://other/seg2.ts\n")
    out = P.rewrite_playlist(text, "http://cdn/live/u/p/1.m3u8", "http://ha", KEY, now=1000).splitlines()
    assert out[0] == "#EXTM3U" and out[2] == "#EXTINF:10,"
    targets = []
    for line in (out[1], out[3], out[5]):
        enc = line.split(P.HLS_PATH + "/", 1)[1].rstrip('"').split("/")
        targets.append(P.open_link([KEY], *enc, now=1000)[1])
    assert targets == ["http://cdn/live/u/p/key.bin", "http://cdn/live/u/p/seg1.ts", "http://other/seg2.ts"]


async def _serve(app):
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, site._server.sockets[0].getsockname()[1]


def _through_proxy(routes, check, **kw):
    """Anbieter (routes) <- relay <- Player (check(client, base, log))."""
    async def main():
        log = StreamLog()
        up = web.Application()
        for path, handler in routes.items():
            up.router.add_get(path, handler)
        up_runner, up_port = await _serve(up)
        async with aiohttp.ClientSession() as session:
            async def proxy(request):
                return await P.relay(request, session, f"http://127.0.0.1:{up_port}{request.path}", "http://ha", KEY,
                                     log, "Sender", **kw)
            px = web.Application()
            px.router.add_get("/{tail:.*}", proxy)
            px_runner, port = await _serve(px)
            async with aiohttp.ClientSession() as client:
                await check(client, f"http://127.0.0.1:{port}", log)
            await px_runner.cleanup()
        await up_runner.cleanup()
    asyncio.run(asyncio.wait_for(main(), 30))


def test_playlist_arriving_in_pieces_is_complete():
    async def hls(request):
        out = web.StreamResponse(headers={"Content-Type": "application/vnd.apple.mpegurl"})
        await out.prepare(request)
        await out.write(b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nseg5.ts\n#EXTINF:10,\nse")
        await asyncio.sleep(0.1)
        await out.write(b"g6.ts\n#EXTINF:10,\nseg7.ts\n")
        return out

    async def check(client, base, log):
        async with client.get(f"{base}/1.m3u8") as r:
            links = [x for x in (await r.text()).splitlines() if x.startswith("http")]
        names = [P.open_link([KEY], *x.split("/")[-3:])[1].rsplit("/", 1)[1] for x in links]
        assert names == ["seg5.ts", "seg6.ts", "seg7.ts"]
        assert len(log.entries) == 1 and log.entries[0].kind == "HLS" and log.entries[0].target == 10
        assert log.playing()
    _through_proxy({"/1.m3u8": hls}, check)


def test_hls_refreshes_do_not_push_out_older_streams():
    """Die Liste wird alle paar Sekunden abgerufen - das darf die Messwerte frueherer Streams nicht verdraengen."""
    async def hls(request):
        return web.Response(text="#EXTM3U\n#EXTINF:10,\ns.ts\n", content_type="application/vnd.apple.mpegurl")

    async def check(client, base, log):
        for i in range(29):
            log.finish(log.start(f"alt {i}", "TS"))
        for _ in range(40):
            async with client.get(f"{base}/1.m3u8") as r:
                await r.read()
        assert len(log.entries) == 30 and log.entries[0].label == "alt 0"
        # zweites Geraet schaut parallel: ein Eintrag je Sender, nicht je Abruf
        a, b = log.hls("A"), log.hls("B")
        assert log.hls("A") is a and log.hls("B") is b
    _through_proxy({"/1.m3u8": hls}, check)


def test_segment_address_is_stable_between_playlist_refreshes():
    a, b = (P.make_link("http://ha", KEY, "http://cdn/seg1.ts", now=t) for t in (7200, 7260))
    assert a == b


def test_live_reconnects_after_disconnect_and_stall(monkeypatch):
    monkeypatch.setattr(P, "RECONNECT", (0.01, 0.01))
    monkeypatch.setattr(P, "LIVE_STALL", 0.2)
    calls = []
    packet = b"\x47" + b"x" * 187

    async def live(request):
        calls.append(1)
        out = web.StreamResponse(headers={"Content-Type": "video/mp2t"})
        await out.prepare(request)
        if len(calls) == 1:
            await out.write(packet + packet[:100])  # Trennung mitten im Paket
        elif len(calls) == 2:
            await out.write(packet)
            await asyncio.sleep(1)  # haengt
        else:
            await out.write(packet)
        return out

    async def check(client, base, log):
        async with client.get(f"{base}/1.ts") as r:
            body = await r.read()
        assert len(calls) == 3  # danach gibt HA auf: nie laenger als MIN_HEALTHY gelaufen
        assert len(body) == 4 * 188 and all(body[i * 188] == 0x47 for i in range(4))
        assert log.entries[0].reconnects == 2 and "Abgebrochen" in log.entries[0].text()
        assert not log.playing()
    _through_proxy({"/1.ts": live}, check, live=True)


def test_bursty_provider_is_not_reconnected(monkeypatch):
    """Segment alle ~10 s (hier 0,2 s), einzelne kommen spaeter als LIVE_STALL: abwarten statt neu verbinden."""
    from xtream_epg import stream_log
    monkeypatch.setattr(P, "LIVE_STALL", 0.3)
    monkeypatch.setattr(P, "LIVE_STALL_BURSTY", 1.0)
    monkeypatch.setattr(P, "SNIFF_PAUSE", 0.05)
    monkeypatch.setattr(P, "RECONNECT", (0.01,))
    monkeypatch.setattr(P, "SLOW_GAP", 0.1)
    monkeypatch.setattr(stream_log, "SLOW_GAP", 0.1)
    calls = []

    async def live(request):
        calls.append(1)
        out = web.StreamResponse(headers={"Content-Type": "video/mp2t"})
        await out.prepare(request)
        for pause in (0.2, 0.2, 0.45, 0.2, 0.45, 0.2, 5):
            await out.write(b"\x47" * 188)
            await asyncio.sleep(pause)
        return out

    async def check(client, base, log):
        r = await client.get(f"{base}/1.ts")
        got = 0
        while got < 7 * 188:
            got += len(await r.content.readany())
        assert len(calls) == 1 and log.entries[0].reconnects == 0
        assert "Schüben" in log.entries[0].verdict() and "typisch" in log.entries[0].text()
        r.close()
        await asyncio.sleep(1.2)
    _through_proxy({"/1.ts": live}, check, live=True)


def test_hang_until_player_leaves_is_recorded(monkeypatch):
    """Nimmt der Player nichts mehr ab und bricht dann ab, muss der Haenger im Protokoll stehen (nicht "ok")."""
    from xtream_epg import stream_log
    monkeypatch.setattr(stream_log, "SLOW_GAP", 0.5)

    async def live(request):
        out = web.StreamResponse(headers={"Content-Type": "video/mp2t"})
        await out.prepare(request)
        try:
            while True:
                await out.write(b"\x47" * 65536)
        except (OSError, aiohttp.ClientError):
            return out

    async def check(client, base, log):
        r = await client.get(f"{base}/1.ts")
        await asyncio.sleep(1.5)
        r.close()
        await asyncio.sleep(0.3)
        e = log.entries[0]
        assert e.end is not None and e.blocked > 0.7 and "abgenommen" in e.verdict()
    _through_proxy({"/1.ts": live}, check, live=True)


def test_connection_is_freed_when_player_leaves_stalled_stream():
    freed = asyncio.Event()

    async def live(request):
        out = web.StreamResponse(headers={"Content-Type": "video/mp2t"})
        await out.prepare(request)
        await out.write(b"\x47" * 188)
        for _ in range(100):
            await asyncio.sleep(0.05)
            if request.transport is None or request.transport.is_closing():
                freed.set()
                break
        return out

    async def check(client, base, log):
        r = await client.get(f"{base}/1.ts")
        await r.content.readany()
        assert log.playing()
        r.close()
        await asyncio.wait_for(freed.wait(), 3)
        await asyncio.sleep(0.1)
        assert not log.playing()
    _through_proxy({"/1.ts": live}, check, live=True)


def test_relay_end_to_end():
    async def main():
        seen = {}

        async def live(request):
            seen["ua"] = request.headers.get("User-Agent")
            raise web.HTTPFound("/edge/1.ts")  # Anbieter leitet zum Edge-Server weiter

        async def edge(request):
            return web.Response(body=b"x" * 200000, content_type="video/mp2t")

        async def hls(request):
            return web.Response(text="#EXTM3U\n#EXTINF:10,\nseg.ts\n", content_type="application/vnd.apple.mpegurl")

        async def forbidden(request):
            return web.Response(status=403)

        up = web.Application()
        up.router.add_get("/live/1.ts", live)
        up.router.add_get("/edge/1.ts", edge)
        up.router.add_get("/live/1.m3u8", hls)
        up.router.add_get("/live/2.ts", forbidden)
        up_runner = web.AppRunner(up)
        await up_runner.setup()
        site = web.TCPSite(up_runner, "127.0.0.1", 0)
        await site.start()
        up_port = site._server.sockets[0].getsockname()[1]

        async with aiohttp.ClientSession() as session:
            async def proxy(request):
                return await P.relay(request, session, f"http://127.0.0.1:{up_port}{request.path}", "http://ha", KEY)

            px = web.Application()
            px.router.add_get("/{tail:.*}", proxy)
            px_runner = web.AppRunner(px)
            await px_runner.setup()
            psite = web.TCPSite(px_runner, "127.0.0.1", 0)
            await psite.start()
            p_port = psite._server.sockets[0].getsockname()[1]
            base = f"http://127.0.0.1:{p_port}"
            async with aiohttp.ClientSession() as client:
                async with client.get(f"{base}/live/1.ts", headers={"User-Agent": "IPTV-Player"}) as r:
                    body = await r.read()
                    assert r.status == 200 and len(body) == 200000 and r.headers["Content-Type"] == "video/mp2t"
                    assert r.headers["Access-Control-Allow-Origin"] == "*"
                assert seen["ua"] == "IPTV-Player"  # Player-Kennung geht an den Anbieter
                async with client.get(f"{base}/live/1.m3u8") as r:
                    text = await r.text()
                    assert "mpegurl" in r.headers["Content-Type"] and "http://ha/xtream_epg_hls/" in text
                async with client.get(f"{base}/live/2.ts") as r:
                    assert r.status == 403
            await px_runner.cleanup()
        await up_runner.cleanup()

    asyncio.run(main())


def test_proxy_url_validation():
    from xtream_epg.util import is_proxy_url
    assert is_proxy_url("http://192.168.1.10:8888")
    assert is_proxy_url("http://user:pw@gluetun:8888/")
    assert not is_proxy_url("https://192.168.1.10:8888")  # aiohttp: nur HTTP-Proxys
    assert not is_proxy_url("socks5://host:1080")
    assert not is_proxy_url("http://host")  # Port fehlt
    assert not is_proxy_url("http://host:8888/pfad")
    assert not is_proxy_url("192.168.1.10:8888")


def test_relay_retries_busy_provider(monkeypatch):
    """Konto mit einer Verbindung: direkt nach dem Senderwechsel meldet der Anbieter kurz 460 - HA versucht es
    erneut statt dem Player einen Fehler zu geben; bleibt es belegt, kommt der Status durch."""
    monkeypatch.setattr(P, "BUSY_RETRY", (0.01, 0.01, 0.01))

    async def main():
        calls = {"n": 0}

        async def busy_then_ok(request):
            calls["n"] += 1
            if calls["n"] <= 2:
                return web.Response(status=460)
            return web.Response(body=b"y" * 5000, content_type="video/mp2t")

        async def always_busy(request):
            return web.Response(status=460)

        up = web.Application()
        up.router.add_get("/live/1.ts", busy_then_ok)
        up.router.add_get("/live/2.ts", always_busy)
        up_runner = web.AppRunner(up)
        await up_runner.setup()
        site = web.TCPSite(up_runner, "127.0.0.1", 0)
        await site.start()
        up_port = site._server.sockets[0].getsockname()[1]
        async with aiohttp.ClientSession() as session:
            async def proxy(request):
                return await P.relay(request, session, f"http://127.0.0.1:{up_port}{request.path}", "http://ha", KEY)

            px = web.Application()
            px.router.add_get("/{tail:.*}", proxy)
            px_runner = web.AppRunner(px)
            await px_runner.setup()
            psite = web.TCPSite(px_runner, "127.0.0.1", 0)
            await psite.start()
            base = f"http://127.0.0.1:{psite._server.sockets[0].getsockname()[1]}"
            async with aiohttp.ClientSession() as client:
                async with client.get(f"{base}/live/1.ts") as r:
                    assert r.status == 200 and len(await r.read()) == 5000
                assert calls["n"] == 3
                async with client.get(f"{base}/live/2.ts") as r:
                    assert r.status == 460
            await px_runner.cleanup()
        await up_runner.cleanup()

    asyncio.run(main())


def test_hls_targets_in_home_network_are_blocked():
    from xtream_epg.stream_proxy import allowed_target
    assert allowed_target("http://cdn.example.com/seg1.ts", "http://provider.example:8080")
    assert not allowed_target("http://192.168.1.1/admin", "http://provider.example:8080")
    assert not allowed_target("http://localhost:8123/api/states", "http://provider.example:8080")
    assert allowed_target("http://192.168.1.20/seg.ts", "http://192.168.1.20:8080")  # Anbieter im Heimnetz


def test_relay_blocks_provider_redirect_into_home_network(monkeypatch):
    from xtream_epg import net
    # Testserver laufen lokal: 127.0.0.1 gilt hier als "Internet", localhost als Heimnetz
    monkeypatch.setattr(net, "is_internal_host", lambda h: h == "localhost")

    async def main():
        async def live(request):
            raise web.HTTPFound(f"http://localhost:{request.url.port}/secret")

        async def secret(request):
            return web.Response(text="intern")

        up = web.Application()
        up.router.add_get("/live/1.ts", live)
        up.router.add_get("/secret", secret)
        runner = web.AppRunner(up)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        async with aiohttp.ClientSession() as session:
            async def proxy(request):
                return await P.relay(request, session, f"http://127.0.0.1:{port}/live/1.ts", "http://ha", KEY)
            px = web.Application()
            px.router.add_get("/{tail:.*}", proxy)
            pr = web.AppRunner(px)
            await pr.setup()
            ps = web.TCPSite(pr, "127.0.0.1", 0)
            await ps.start()
            pport = ps._server.sockets[0].getsockname()[1]
            async with aiohttp.ClientSession() as client:
                async with client.get(f"http://127.0.0.1:{pport}/x") as r:
                    assert r.status == 502 and "intern" not in await r.text()
            await pr.cleanup()
        await runner.cleanup()

    asyncio.run(main())


# --- Filme und Serien: nach einem Abriss an derselben Stelle weiter ---

FILM = bytes(range(256)) * 4096  # 1 MB, jede Stelle pruefbar


def _film(script, seen, body=FILM, total=None, ranges=True):
    """Anbieter mit Spul-Unterstuetzung. script: je Abruf (Bytes bis zum Abriss | None = alles, danach "cut"/"hang")."""
    async def handler(request):
        rng = request.headers.get("Range")
        seen.append(rng)
        step = script[min(len(seen), len(script)) - 1]
        if isinstance(step, int) and step >= 400:
            return web.Response(status=step)
        limit, how = step
        start, end = 0, len(body) - 1
        if rng and ranges:
            a, b = rng.removeprefix("bytes=").split("-")
            start, end = int(a), int(b) if b else end
        size = total[min(len(seen), len(total)) - 1] if total else len(body)
        headers = {"Content-Type": "video/mp4", "Content-Length": str(end - start + 1)}
        if rng and ranges:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        out = web.StreamResponse(status=206 if rng and ranges else 200, headers=headers)
        await out.prepare(request)
        part = body[start:end + 1]
        await out.write(part if limit is None else part[:limit])
        if how == "hang":
            await asyncio.sleep(3)
        elif how == "cut":
            await asyncio.sleep(0.05)
            request.transport.close()
        return out
    return handler


def _fast(monkeypatch):
    monkeypatch.setattr(P, "FILE_RETRY", (0.01, 0.01, 0.01), raising=False)
    monkeypatch.setattr(P, "FILE_STALL", 0.3, raising=False)


def test_film_continues_after_disconnects_and_stall(monkeypatch):
    _fast(monkeypatch)
    seen = []

    async def check(client, base, log):
        async with client.get(f"{base}/1.mp4") as r:
            body = await asyncio.wait_for(r.read(), 5)
        assert r.status == 200 and body == FILM
        assert seen == [None, "bytes=300001-", "bytes=500002-"]
        assert log.entries[0].reconnects == 2 and "fortgesetzt" in log.entries[0].verdict()
    _through_proxy({"/1.mp4": _film([(300001, "cut"), (200001, "hang"), (None, "")], seen)}, check)


def test_film_continues_within_requested_range(monkeypatch):
    """Nach dem Spulen verlangt der Player einen Ausschnitt - fortgesetzt wird relativ dazu und nie darueber hinaus."""
    _fast(monkeypatch)
    for rng, start, end, again in (("bytes=1000-", 1000, len(FILM), "bytes=6000-"),
                                   ("bytes=1000-20000", 1000, 20001, "bytes=6000-20000")):
        seen = []

        async def check(client, base, log):
            async with client.get(f"{base}/1.mp4", headers={"Range": rng}) as r:
                body = await asyncio.wait_for(r.read(), 5)
            assert r.status == 206 and body == FILM[start:end] and seen == [rng, again]
        _through_proxy({"/1.mp4": _film([(5000, "cut"), (None, "")], seen)}, check)


def _broken_off(script, calls, **kw):
    """Fortsetzen unmoeglich: der Player muss den Abbruch sofort merken, statt auf fehlende Daten zu warten."""
    seen = []

    async def check(client, base, log):
        r = await client.get(f"{base}/1.mp4")
        try:
            await asyncio.wait_for(r.read(), 4)
        except aiohttp.ClientPayloadError:
            pass
        else:
            raise AssertionError("Abbruch nicht gemeldet")
        assert len(seen) == calls and "Abgebrochen" in log.entries[0].text()
    _through_proxy({"/1.mp4": _film(script, seen, **kw)}, check)


def test_film_without_range_support_ends_cleanly(monkeypatch):
    _fast(monkeypatch)
    _broken_off([(5000, "cut"), (None, "")], 2, ranges=False)


def test_film_is_not_spliced_with_another_file(monkeypatch):
    _fast(monkeypatch)
    _broken_off([(5000, "cut"), (None, "")], 2, total=[len(FILM), len(FILM) + 1])


def test_film_gives_up_when_provider_stays_down(monkeypatch):
    _fast(monkeypatch)
    _broken_off([(5000, "cut"), 502], 4)


def test_hls_segment_cut_off_is_reported_to_player():
    async def check(client, base, log):
        r = await client.get(f"{base}/1.ts")
        try:
            await asyncio.wait_for(r.read(), 4)
        except aiohttp.ClientPayloadError:
            return
        raise AssertionError("Abbruch nicht gemeldet")
    _through_proxy({"/1.ts": _film([(5000, "cut")], [])}, check, segment=True)


def test_film_start_is_retried(monkeypatch):
    _fast(monkeypatch)
    seen = []

    async def check(client, base, log):
        async with client.get(f"{base}/1.mp4") as r:
            assert r.status == 200 and await r.read() == FILM
        assert len(seen) == 3
    _through_proxy({"/1.mp4": _film([503, 502, (None, "")], seen)}, check)
    gone = []

    async def check404(client, base, log):
        async with client.get(f"{base}/1.mp4") as r:
            assert r.status == 404
        assert len(gone) == 1  # gibt es nicht: nicht wiederholen
    _through_proxy({"/1.mp4": _film([404], gone)}, check404)


def test_film_continues_after_long_pause(monkeypatch):
    """Waehrend der Player pausiert, trennt der Anbieter: danach geht es ohne Luecke weiter."""
    _fast(monkeypatch)
    seen, big = [], FILM * 40

    async def check(client, base, log):
        async with client.get(f"{base}/1.mp4") as r:
            body = await r.content.readexactly(1000)
            await asyncio.sleep(0.5)
            body += await asyncio.wait_for(r.read(), 15)
        assert body == big and len(seen) == 2 and seen[1].startswith("bytes=")
    _through_proxy({"/1.mp4": _film([(30_000_000, "cut"), (None, "")], seen, body=big)}, check)
