"""Tonspuren: Sprachen aus dem Dateikopf, Auswahl der naechsten Titel, Aufnahme in die Playlist."""
import asyncio
import shutil
import struct
import subprocess

import pytest

from xtream_epg import audio
from xtream_epg.lineup import build_vod
from xtream_epg.quality import QualityError


def run(data: bytes, chunk: int = audio.CHUNK):
    """-> (Sprachen, gelesene Stellen)"""
    asked = []

    async def fetch(pos, size):
        asked.append((pos, size))
        return data[pos:pos + size]
    old, audio.CHUNK = audio.CHUNK, chunk
    try:
        return asyncio.run(audio.tracks(fetch)), asked
    finally:
        audio.CHUNK = old


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", len(body) + 8, kind) + body


def mp4_track(handler: bytes, code: str, name: str = "") -> bytes:
    packed = sum((ord(c) - 0x60) << s for c, s in zip(code, (10, 5, 0)))
    mdhd = box(b"mdhd", bytes(20) + struct.pack(">HH", packed, 0))
    hdlr = box(b"hdlr", bytes(8) + handler + bytes(12) + name.encode() + b"\0")
    return box(b"trak", box(b"tkhd", bytes(84)) + box(b"mdia", mdhd + hdlr + box(b"minf", bytes(500))))


MOOV = box(b"moov", box(b"mvhd", bytes(100)) + mp4_track(b"vide", "und") + mp4_track(b"soun", "kor")
           + mp4_track(b"soun", "ger") + mp4_track(b"sbtl", "eng"))


def test_mp4_index_at_start_and_at_end():
    ftyp, mdat = box(b"ftyp", b"isom" + bytes(12)), box(b"mdat", bytes(3_000_000))
    assert run(ftyp + MOOV + mdat)[0] == ["KR", "DE"]
    langs, asked = run(ftyp + mdat + MOOV, chunk=4096)
    assert langs == ["KR", "DE"]
    assert sum(n for _, n in asked) < 20_000  # der Film selbst wird uebersprungen, nicht geladen


def el(ident: int, body: bytes) -> bytes:
    n = (ident.bit_length() + 7) // 8
    return ident.to_bytes(n, "big") + (len(body) | 1 << 56).to_bytes(8, "big") + body


def mkv(tracks_at_end: bool = False) -> bytes:
    def track(kind, code="", name=""):
        return el(0xAE, el(0x83, bytes([kind])) + (el(0x22B59C, code.encode()) if code else b"")
                  + (el(0x536E, name.encode()) if name else b""))
    tracks = el(0x1654AE6B, track(1) + track(2, "jpn") + track(2, "eng", "Deutsch 5.1") + track(17, "ger"))
    cluster = el(0x1F43B675, bytes(500_000))
    if not tracks_at_end:
        body = el(0x1549A966, bytes(50)) + tracks + cluster
    else:
        def seek(at):
            return el(0x114D9B74, el(0x4DBB, el(0x53AB, b"\x16\x54\xae\x6b") + el(0x53AC, at.to_bytes(8, "big"))))
        body = seek(len(seek(0)) + len(cluster)) + cluster + tracks
    return el(0x1A45DFA3, bytes(20)) + el(0x18538067, body)


@pytest.mark.parametrize("at_end", [False, True])
def test_mkv(at_end):
    assert run(mkv(at_end), chunk=4096)[0] == ["JP", "DE"]  # Untertitel zaehlen nicht, der Spurname schlaegt den Code


@pytest.mark.parametrize("data", [b"", b"<html>Fehler</html>", b"\x1a\x45\xdf\xa3" + b"\xff" * 40, box(b"ftyp", b"isom" * 4),
                                  box(b"ftyp", b"isom" * 4) + struct.pack(">I4s", 0xFFFFFFF0, b"moov") + bytes(50),
                                  mkv()[:80], (box(b"ftyp", b"isom") + MOOV)[:-700], b"\x1a\x45\xdf\xa3" + bytes(40),
                                  box(b"free", b"") * 200])
def test_broken_files_are_errors_not_crashes(data):
    with pytest.raises(QualityError):
        run(data)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")
@pytest.mark.parametrize("name,extra", [("a.mp4", []), ("b.mp4", ["-movflags", "+faststart"]), ("c.mkv", [])])
def test_real_files(tmp_path, name, extra):
    path = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=2", "-f", "lavfi", "-i", "sine=d=2",
                    "-f", "lavfi", "-i", "sine=d=2", "-map", "0", "-map", "1", "-map", "2",
                    "-metadata:s:a:0", "language=kor", "-metadata:s:a:1", "language=ger", *extra, str(path)], check=True)
    assert run(path.read_bytes(), chunk=1024)[0] == ["KR", "DE"]


def test_language_names():
    assert audio.language("eng", "German") == "DE" and audio.language("eng", "English (German subs)") == "EN"
    assert audio.language("und") == audio.language("") == "?" and audio.language("de-AT") == "DE"
    assert audio.language("tha") == "THA"


def test_first_episode():
    assert audio.first_episode({"episodes": {"1": [{"id": 7, "container_extension": "mkv"}, {"id": 8}]}}) == ("7", "mkv")
    assert audio.first_episode({"episodes": [[{"id": "9"}]]}) == ("9", "")
    assert audio.first_episode({"episodes": []}) is None and audio.first_episode([]) is None


def test_sample_first_then_only_languages_with_hits():
    rows = [(f"m:{i}", "mkv", "KR", f"K{i}") for i in range(300)] + [(f"m:{i}", "mkv", "FR", f"F{i}") for i in range(300, 500)]
    german = {f"m:{i}" for i in range(0, 300, 10)}
    results, order = {}, []
    while batch := audio.next_batch(rows, results, {"DE"}, 0.0):
        order.append((batch[0][2], len(batch)))
        for r in batch:
            assert r[0] not in results  # nichts doppelt
            results[r[0]] = {"a": ["KR", "DE"] if r[0] in german else ["KR"]}
    assert order[:2] == [("KR", 40), ("FR", 40)] and {x for x, _ in order[2:]} == {"KR"}
    state = {s["lang"]: s for s in audio.survey(rows, results, {"DE"}, 0.0)}
    assert (state["KR"]["state"], state["KR"]["found"]) == ("done", 30)
    assert (state["FR"]["state"], state["FR"]["done"]) == ("none", 40)


def test_unreadable_titles_end_and_are_retried_later():
    rows = [(f"m:{i}", "", "KR", "x") for i in range(500)]
    results = {}
    n = 0
    while batch := audio.next_batch(rows, results, {"DE"}, 1000.0):
        n += len(batch)
        results.update({r[0]: {"e": "HTTP 404", "t": 1000} for r in batch})
    assert n == audio.SAMPLE
    assert audio.next_batch(rows, results, {"DE"}, 1000.0 + audio.RETRY_AFTER + 1)


CATS = [{"category_id": "1", "category_name": "DE| NETFLIX"}, {"category_id": "2", "category_name": "KR| MOVIES"},
        {"category_id": "3", "category_name": "FR| FILMS"}]
ITEMS = [{"stream_id": 1, "name": "DE - Parasite (2019)", "category_id": "1", "container_extension": "mkv"},
         {"stream_id": 2, "name": "KR - Parasite (2019) 4K", "category_id": "2"},
         {"stream_id": 3, "name": "KR - Oldboy (2003)", "category_id": "2", "container_extension": "mp4"},
         {"stream_id": 4, "name": "FR - Amelie (2001)", "category_id": "3"},
         {"stream_id": 5, "name": "FR - Oldboy (2003) 4K", "category_id": "3"}]


def vod(**kw):
    return build_vod(ITEMS, CATS, id_field="stream_id", langs=["DE"], hidden_groups=set(), cat_ids={}, prefix="m:", **kw)


def test_found_titles_get_their_own_group():
    off = vod()
    assert off["audio_rows"] == [] and [i["stream_id"] for i in off["items"]] == [1]
    on = vod(audio={}, audio_langs=["DE"])
    assert [r[0] for r in on["audio_rows"]] == ["m:3", "m:4", "m:5"]  # Parasite gibt es schon auf Deutsch
    assert on["audio_rows"][0] == ("m:3", "mp4", "KR", "Oldboy (2003)") and on["items"] == off["items"]
    hit = vod(audio={"m:2": ["DE"], "m:3": ["DE"], "m:5": ["DE"]}, audio_langs=["DE"])
    groups = {c["category_id"]: c["category_name"] for c in hit["categories"]}
    got = {i["stream_id"]: groups[i["category_id"]] for i in hit["items"]}
    # beste Qualitaet nur einmal; der vorhandene deutsche Titel wird nie durch die fremde Fassung ersetzt
    assert got[5] == "DE | Weitere mit deutschem Ton" and set(got) == {1, 5}
    assert len(hit["audio_rows"]) == 3  # bleiben in der Liste, sonst ginge der Stand verloren


def test_language_must_be_selected():
    assert vod(audio={"m:3": ["EN"]}, audio_langs=["EN"])["audio_rows"] == []


def test_over_http_with_redirect_and_ranges(tmp_path):
    """Wie beim Anbieter: Weiterleitung auf einen anderen Pfad, Teilabfragen, Fehler ohne Zugangsdaten."""
    import aiohttp
    from aiohttp import web

    path = tmp_path / "film.bin"
    path.write_bytes(box(b"ftyp", b"isom" + bytes(12)) + box(b"mdat", bytes(2_000_000)) + MOOV)

    async def main():
        async def movie(request):
            name = request.match_info["file"]
            if name == "1.mp4":
                raise web.HTTPFound("/cdn/film")
            if name == "2.mp4":  # Server ohne Teilabfragen
                return web.Response(body=path.read_bytes())
            return web.Response(status=404 if name == "3.mp4" else 403)
        app = web.Application()
        app.router.add_get("/movie/user/secret/{file}", movie)
        app.router.add_get("/cdn/film", lambda _r: web.FileResponse(path))
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        out = []
        try:
            async with aiohttp.ClientSession() as session:
                for i in range(1, 5):
                    try:
                        out.append(await audio.read_languages(session, audio.media_url(base, "user", "secret", "movie", i, "")))
                    except QualityError as err:
                        out.append((str(err), err.blocked))
        finally:
            await runner.cleanup()
        return out
    out = asyncio.run(main())
    assert out == [["KR", "DE"], ("Anbieter erlaubt keine Teilabfragen", False), ("HTTP 404", False), ("HTTP 403", True)]
