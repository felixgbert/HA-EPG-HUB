"""Tests fuer die abgesicherten HTTP-Helfer: Redirect-Regeln, Groessenlimit, XMLTV-Pruefung, Wiederholungen."""
import asyncio
import gzip

import aiohttp
import pytest
from aiohttp import web

from xtream_epg.net import (
    BlockedRedirect, InvalidDownload, ResponseTooLarge, check_xmltv, get_safe, is_transient, read_limited,
)
from xtream_epg.util import describe_error, redact_text, redact_url, token_matches


# ---------- XMLTV-Pruefung vor dem Ersetzen des Caches ----------
@pytest.mark.parametrize("data", [
    b'<?xml version="1.0"?><tv></tv>',
    b"\xef\xbb\xbf\n  <tv><channel id='a'/></tv>",
    gzip.compress(b'<?xml version="1.0"?><tv></tv>'),
])
def test_check_xmltv_accepts_xml_and_gzip(tmp_path, data):
    p = tmp_path / "f"
    p.write_bytes(data)
    check_xmltv(str(p))


@pytest.mark.parametrize("data", [
    b"",
    b"<!DOCTYPE html><html><body>Just a moment...</body></html>",
    b"<html><head><title>429 Too Many Requests</title></head></html>",
    b'{"error": "unauthorized"}',
    gzip.compress(b"<tv>" + b"x" * 100000)[:200],  # abgebrochener gzip-Download
    b'<?xml version="1.0"?><tv><programme channel="a">',  # abgebrochener XML-Download
])
def test_check_xmltv_rejects_error_pages_and_broken_files(tmp_path, data):
    p = tmp_path / "f"
    p.write_bytes(data)
    with pytest.raises(InvalidDownload):
        check_xmltv(str(p))


def test_transient_errors_are_retried_others_not():
    req = aiohttp.RequestInfo(url=aiohttp.client.URL("http://x"), method="GET", headers={}, real_url=aiohttp.client.URL("http://x"))
    assert is_transient(asyncio.TimeoutError())
    assert is_transient(aiohttp.ClientConnectionError())
    assert is_transient(aiohttp.ClientResponseError(req, (), status=503))
    assert is_transient(aiohttp.ClientResponseError(req, (), status=429))
    assert not is_transient(aiohttp.ClientResponseError(req, (), status=404))
    assert not is_transient(BlockedRedirect("x"))
    assert not is_transient(ResponseTooLarge("x"))
    assert not is_transient(InvalidDownload("x"))


# ---------- Redirect-Regeln (Zugangsdaten duerfen den Host nie verlassen) ----------
async def _serve(routes):
    app = web.Application()
    app.add_routes(routes)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, port


def _run(coro):
    return asyncio.run(coro)


def test_redirects():
    async def main():
        holder = {}

        async def ok(_req):
            return web.Response(text="<tv/>")

        async def same(_req):
            raise web.HTTPFound("/ok")

        async def other_host(_req):  # 127.0.0.1 -> localhost = anderer Host
            raise web.HTTPFound(f"http://localhost:{holder['port']}/ok")

        async def bad_scheme(_req):
            raise web.HTTPFound("file:///etc/passwd")

        async def loop(_req):
            raise web.HTTPFound("/loop")

        async def big(_req):
            return web.Response(body=b"x" * 5000)

        runner, port = await _serve([web.get("/ok", ok), web.get("/same", same), web.get("/other", other_host),
                                     web.get("/scheme", bad_scheme), web.get("/loop", loop), web.get("/big", big)])
        holder["port"] = port
        base = f"http://127.0.0.1:{port}"
        try:
            async with aiohttp.ClientSession() as s:
                r = await get_safe(s, f"{base}/same", same_host_only=True)
                assert r.status == 200 and await r.text() == "<tv/>"
                r.release()
                with pytest.raises(BlockedRedirect, match="anderen Host"):
                    await get_safe(s, f"{base}/other", same_host_only=True)
                r = await get_safe(s, f"{base}/other", same_host_only=False)  # oeffentliche Quelle: erlaubt
                assert r.status == 200
                r.release()
                with pytest.raises(BlockedRedirect, match="Schema"):
                    await get_safe(s, f"{base}/scheme", same_host_only=False)
                with pytest.raises(BlockedRedirect, match="Zu viele"):
                    await get_safe(s, f"{base}/loop", same_host_only=False)
                r = await get_safe(s, f"{base}/big", same_host_only=False)
                with pytest.raises(ResponseTooLarge):
                    await read_limited(r, 1000)
                r.release()
        finally:
            await runner.cleanup()

    _run(main())


# ---------- Keine Geheimnisse in Texten ----------
def test_redaction_and_token_compare():
    url = "http://user:pw@host.example:8080/xmltv.php?username=u&password=geheim"
    assert "geheim" not in redact_url(url) and "pw@" not in redact_url(url)
    assert redact_url(url) == "http://host.example:8080/xmltv.php?***"
    assert "geheim" not in redact_text(f"Fehler bei {url}")
    assert "geheim" not in describe_error(ValueError(f"kaputt: {url}"))
    assert token_matches("abc", "abc") and not token_matches("abc", "abd")
    assert not token_matches("abc", "äöü")  # Nicht-ASCII crasht nicht


def test_redirect_from_internet_into_local_network_is_blocked():
    """SSRF-Schutz: eine Quelle im Internet darf nicht auf Router/NAS/HA umleiten, lokale Quellen schon intern."""
    from xtream_epg.net import is_internal_host

    for h in ("127.0.0.1", "localhost", "192.168.1.10", "10.0.0.1", "172.16.5.5", "169.254.169.254", "::1",
              "[fe80::1]", "homeassistant.local", "nas.lan", "0.0.0.0"):
        assert is_internal_host(h), h
    for h in ("epg.example.org", "8.8.8.8", "2001:4860:4860::8888"):
        assert not is_internal_host(h), h

    class Resp:
        def __init__(self, status, location=None):
            self.status, self.headers = status, ({"Location": location} if location else {})

        def release(self):
            pass

    class Session:
        def __init__(self, routes):
            self.routes = routes

        async def get(self, url, **_kw):
            return self.routes[str(url)]

    async def run():
        public = Session({"https://epg.example.org/a.xml": Resp(302, "https://192.168.1.1/admin")})
        with pytest.raises(BlockedRedirect, match="lokale Netz"):
            await get_safe(public, "https://epg.example.org/a.xml", same_host_only=False)
        meta = Session({"http://epg.example.org/a.xml": Resp(302, "http://169.254.169.254/latest")})
        with pytest.raises(BlockedRedirect, match="lokale Netz"):
            await get_safe(meta, "http://epg.example.org/a.xml", same_host_only=False)
        local = Session({"http://192.168.1.5/epg.xml": Resp(302, "http://192.168.1.6/epg.xml"),
                         "http://192.168.1.6/epg.xml": Resp(200)})
        assert (await get_safe(local, "http://192.168.1.5/epg.xml", same_host_only=False)).status == 200

    asyncio.run(run())


def test_check_xmltv_rejects_gzip_bomb(tmp_path):
    """Die Pruefung vor dem Cache-Ersatz entpackt nur bis zum Limit (sonst Stunden CPU bei einer gz-Bombe)."""
    p = tmp_path / "bomb.xml.gz"
    p.write_bytes(gzip.compress(b"<tv>" + b" " * 3_000_000 + b"</tv>"))
    check_xmltv(str(p))  # unter dem Standard-Limit: in Ordnung
    with pytest.raises(InvalidDownload, match="zu groß"):
        check_xmltv(str(p), max_unpacked=1_000_000)
