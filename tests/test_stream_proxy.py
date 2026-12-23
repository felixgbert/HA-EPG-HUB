"""Streams ueber Home Assistant durchreichen: Signaturen, HLS-Umschreiben, Weitergabe mit echtem HTTP."""
import asyncio

import aiohttp
from aiohttp import web

from xtream_epg import stream_proxy as P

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
