"""Platzhalterbild des Anbieters erkennen und auf die naechste Quelle ausweichen."""
import asyncio

from aiohttp import web
from test_stream_proxy import _through_proxy

from xtream_epg import stream_proxy as P
from xtream_epg.ts_check import ENOUGH, is_placeholder


def packet(pid: int, payload: bytes = b"", pcr: float | None = None, start: bool = False) -> bytes:
    field = b""
    if pcr is not None:
        field = b"\x10" + ((int(pcr * 90_000) & (1 << 33) - 1) << 15 | 0x7E00).to_bytes(6, "big")
    room = 184 - len(payload)
    if room or field:
        field = field or (b"\x00" if room > 1 else b"")
        adapt = bytes([room - 1]) + field.ljust(room - 1, b"\xff")
    else:
        adapt = b""
    ctrl = (0x20 if adapt else 0) | (0x10 if payload else 0)
    return bytes([0x47, (0x40 if start else 0) | pid >> 8, pid & 255, ctrl]) + adapt + payload


def ts(seconds: float, rate: int, kind: int = 0x1B, begin: float = 100.0) -> bytes:
    """Sender mit `rate` Bit/s, alle 0,1 s eine Uhrzeit."""
    pat = bytes([0, 0, 0xB0, 13, 0, 1, 0xC1, 0, 0, 0, 1, 0xF0, 0x00]) + bytes(4)
    es = bytes([kind, 0xE1, 0x00, 0xF0, 0])
    pmt = bytes([0, 2, 0xB0, 13 + len(es), 0, 1, 0xC1, 0, 0, 0xE1, 0, 0xF0, 0]) + es + bytes(4)
    out = []
    fill = max(0, round(rate / 8 / 10 / 188) - 1)
    for i in range(int(seconds * 10)):
        if i % 10 == 0:
            out += [packet(0, pat, start=True), packet(0x1000, pmt, start=True)]
        out.append(packet(0x100, bytes(100), pcr=begin + i / 10))
        out += [packet(0x100, bytes(184))] * fill
    return b"".join(out)


STILL = ts(120, 190_000)
REAL = ts(8, 3_000_000)


def test_still_picture_is_recognised():
    assert len(STILL) > ENOUGH and is_placeholder(STILL) is True
    assert is_placeholder(STILL[:20_000]) is None  # noch zu wenig Daten
    assert is_placeholder(STILL[50:]) is True  # Anfang mitten im Paket


def test_real_channels_are_not():
    assert is_placeholder(REAL) is False
    assert is_placeholder(ts(60, 800_000)) is False  # SD
    assert is_placeholder(ts(120, 128_000, kind=0x0F)) is False  # Radio
    assert is_placeholder(b"<html>" * 100) is False and is_placeholder(b"") is None
    assert is_placeholder(ts(20, 2_000_000, begin=2 ** 33 / 90_000 - 3)) is False  # Uhr laeuft ueber
    for n in range(0, 2000, 7):  # abgeschnittene und kaputte Daten: nie eine Ausnahme
        is_placeholder(STILL[:n])
        is_placeholder(STILL[:n] + b"\x47" + b"\xff" * 400)


def _play(sources, check):
    """sources: Pfad -> Daten oder HTTP-Status; gespielt wird der erste, die uebrigen sind Ersatz."""
    asked, still = [], []

    def handler(path, what):
        async def get(request):
            asked.append(path)
            if isinstance(what, int):
                return web.Response(status=what)
            out = web.StreamResponse(headers={"Content-Type": "video/mp2t"})
            await out.prepare(request)
            await out.write(what)
            await asyncio.sleep(5)
            return out
        return get

    real = P.relay

    async def relay(request, session, url, *a, **kw):
        base = url.rsplit("/", 1)[0]
        return await real(request, session, url, *a, alternatives=[base + p for p in list(sources)[1:]],
                          on_placeholder=lambda u: still.append("/" + u.rsplit("/", 1)[1]), **kw)
    P.relay = relay
    try:
        async def run(client, base, log):
            async with client.get(base + next(iter(sources))) as resp:
                await check(resp, log)
        _through_proxy({p: handler(p, w) for p, w in sources.items()}, run, live=True)
    finally:
        P.relay = real
    return asked, still


def test_next_source_replaces_still_picture():
    async def check(resp, log):
        assert resp.status == 200 and await resp.content.readexactly(len(REAL)) == REAL  # nichts verloren, nichts davor
        assert "Ersatzquelle 2" in log.entries[-1].text() and log.entries[-1].verdict() == "ok"
    asked, still = _play({"/a": STILL, "/b": 404, "/c": REAL}, check)
    assert asked == ["/a", "/b", "/c"] and still == ["/a"]


def test_real_first_source_is_used_directly():
    async def check(resp, log):
        assert await resp.content.readexactly(len(REAL)) == REAL
    assert _play({"/a": REAL, "/b": REAL}, check) == (["/a"], [])


def test_all_sources_still_plays_last_and_says_why():
    async def check(resp, log):
        assert resp.status == 200 and await resp.content.readexactly(len(STILL)) == STILL
        assert "Standbild" in log.entries[-1].verdict()
    assert _play({"/a": STILL, "/b": STILL}, check) == (["/a", "/b"], ["/a", "/b"])


def test_rejected_account_does_not_try_every_source():
    async def check(resp, log):
        assert resp.status == 403
    assert _play({"/a": 403, "/b": REAL}, check)[0] == ["/a"]
