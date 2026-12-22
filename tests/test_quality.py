"""Bildqualitaet: Namensvergleich, Vorschlaege und Messung."""
import asyncio
import shutil
import subprocess

import aiohttp
import pytest
from aiohttp import web

from xtream_epg import quality as q


@pytest.mark.parametrize("w,h,expected", [
    (720, 576, "SD"), (1024, 576, "SD"), (1280, 720, "HD"), (960, 720, "HD"), (1920, 1080, "FHD"),
    (1440, 1080, "FHD"), (1920, 800, "FHD"), (3840, 2160, "4K"), (3840, 1600, "4K"), (7680, 4320, "8K"),
])
def test_tier(w, h, expected):
    assert q.tier(w, h) == expected


@pytest.mark.parametrize("name,expected", [
    ("DAZN 1 4K", "4K"), ("DE: Sky ᵁᴴᴰ 3840P", "4K"), ("DAZN 1 FHD", "FHD"), ("DAZN 1 Full HD", "FHD"),
    ("Das Erste HD", "HD"), ("Das Erste", None), ("DAZN 1 (WEB)", None), ("RTL HD+", None),
    ("4K | DE | DAZN 1 FHD", "4K"), ("ProSieben SD", "SD"), ("SDF 1", None),
])
def test_claimed(name, expected):
    assert q.claimed(name) == expected


@pytest.mark.parametrize("name,actual,expected", [
    ("Dazn 1 4K", "FHD", "Dazn 1 FHD"),
    ("Dazn 1 (WEB)", "HD", "Dazn 1 (HD)"),
    ("DE: DAZN 2 (MOBILE)", "SD", "DE: DAZN 2 (SD)"),
    ("Dazn 1 WEB", "HD", "Dazn 1 HD"),
    ("Web TV", "HD", "Web TV HD"),
    ("Das Erste", "HD", "Das Erste HD"),
    ("Das Erste HD", "HD", "Das Erste HD"),
    ("DE: Sky ᵁᴴᴰ 3840P", "FHD", "DE: Sky FHD"),
    ("DE: UHD 1", "FHD", "DE: UHD 1"),
    ("DE: Sky Sport 1 ᵁᴴᴰ ᴿᴬᵂ", "HD", "DE: Sky Sport 1 HD ᴿᴬᵂ"),
])
def test_suggest(name, actual, expected):
    assert q.suggest(name, actual) == expected


def test_verdict():
    assert q.compare("DAZN 1 4K", "FHD")["verdict"] == "lower"
    assert q.compare("DAZN 1 HD", "FHD")["verdict"] == "higher"
    assert q.compare("DAZN 1 HD", "HD")["verdict"] == "match"
    assert q.compare("DAZN 1 (WEB)", "HD")["verdict"] == "untagged"


def test_stream_url_escapes_credentials():
    assert q.stream_url("http://h:1", "a/b", "p?w", 5) == "http://h:1/live/a%2Fb/p%3Fw/5.ts"


def _measure(handler):
    async def run():
        app = web.Application()
        app.router.add_get("/{tail:.*}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            async with aiohttp.ClientSession() as session:
                url = q.stream_url(f"http://127.0.0.1:{port}", "user", "geheim", 1)
                return await q.measure(session, url, shutil.which("ffprobe") or "ffprobe")
        finally:
            await runner.cleanup()
    return asyncio.run(run())


def test_measure_http_error_is_blocked():
    async def handler(_):
        return web.Response(status=403)
    with pytest.raises(q.QualityError) as err:
        _measure(handler)
    assert err.value.blocked and str(err.value) == "HTTP 403"


def test_measure_error_hides_credentials():
    async def handler(_):
        return web.Response(status=302, headers={"Location": "ftp://x/geheim"})
    with pytest.raises(q.QualityError) as err:
        _measure(handler)
    assert "geheim" not in str(err.value)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg fehlt")
@pytest.mark.parametrize("size,codec,expected", [
    ("1920x1080", "libx264", "FHD"), ("1280x720", "libx264", "HD"), ("720x576", "mpeg2video", "SD"),
    ("3840x2160", "libx265", "4K"),
])
def test_measure_real_stream(size, codec, expected, tmp_path):
    ts = tmp_path / "s.ts"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25", "-t", "1",
                    "-c:v", codec, "-pix_fmt", "yuv420p", "-f", "mpegts", str(ts)], check=True)

    async def handler(request):
        if request.path.startswith("/live/"):  # wie beim Anbieter: Umleitung auf einen Token-Pfad
            return web.Response(status=302, headers={"Location": "/tok/1.ts"})
        return web.Response(body=ts.read_bytes())
    result = _measure(handler)
    assert result["q"] == expected and f"{result['w']}x{result['h']}" == size and result["fps"] == 25


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="ffmpeg fehlt")
def test_measure_garbage():
    async def handler(_):
        return web.Response(body=b"<html>offline</html>")
    with pytest.raises(q.QualityError, match="Kein Bild"):
        _measure(handler)
