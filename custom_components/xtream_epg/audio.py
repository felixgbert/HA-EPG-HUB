"""Tonspuren von Filmen und Serien: Sprachen aus dem Dateikopf lesen (keine HA-Imports).

Anbieter ordnen Titel nach Kategorien ("KR| NETFLIX") - ob ein koreanischer Film auch deutschen Ton hat, steht nur in der
Videodatei. Gelesen wird nur das Inhaltsverzeichnis der Datei (MP4: "moov", MKV: "Tracks"), meist unter 1 MB je Titel; liegt
es bei MP4 am Ende, holt eine Teilabfrage genau dieses Stueck. Ohne ffprobe: weniger Daten, kein eigener Prozess.
"""
from __future__ import annotations

import asyncio
import re
import struct
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Iterator
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import HTTP_HEADERS
from .net import get_safe
from .quality import BLOCKED_STATUS, QualityError, url_in
from .util import describe_error

CHUNK = 256 << 10  # so viel wird je Abfrage mindestens gelesen
MAX_INDEX = 24 << 20  # groesseres Inhaltsverzeichnis = kaputt
MAX_REQUESTS = 6
READ_TIMEOUT = 40  # Sekunden je Titel
SAMPLE = 40  # so viele Titel je Sprache zuerst; ohne Fund wird der Rest dieser Sprache nicht geprueft
BATCH = 100
RETRY_AFTER = 14 * 86400  # nicht lesbare Titel fruehestens dann erneut
UNKNOWN = "?"

# Sprachcode der Datei -> Kuerzel wie in den Film-Kategorien (lineup_rules.VOD_LANG)
_CODES = {
    "de": "DE", "ger": "DE", "deu": "DE", "gsw": "DE", "en": "EN", "eng": "EN", "es": "ES", "spa": "ES", "fr": "FR",
    "fre": "FR", "fra": "FR", "it": "IT", "ita": "IT", "pt": "PT", "por": "PT", "nl": "NL", "dut": "NL", "nld": "NL",
    "tr": "TR", "tur": "TR", "pl": "PL", "pol": "PL", "ru": "RU", "rus": "RU", "ar": "AR", "ara": "AR", "ko": "KR",
    "kor": "KR", "ja": "JP", "jpn": "JP", "zh": "CN", "chi": "CN", "zho": "CN", "hi": "IN", "hin": "IN", "sv": "SE",
    "swe": "SE", "da": "DK", "dan": "DK", "no": "NO", "nor": "NO", "nob": "NO", "fi": "FI", "fin": "FI", "el": "GR",
    "gre": "GR", "ell": "GR", "hu": "HU", "hun": "HU", "cs": "CZ", "cze": "CZ", "ces": "CZ", "ro": "RO", "rum": "RO",
    "ron": "RO",
}
_NONE = {"", "und", "mul", "mis", "zxx", "qaa", "unk"}
# Name der Spur, nur am Anfang ("Deutsch 5.1"): "English (German subs)" ist Englisch
_NAMES = [("DE", re.compile(r"\W*(?:deutsch|german)", re.I)), ("EN", re.compile(r"\W*(?:english|englisch)", re.I)),
          ("ES", re.compile(r"\W*(?:espa[nñ]ol|spanish|spanisch|castellano|latino)", re.I))]


def language(code: str, name: str = "") -> str:
    """Kuerzel einer Tonspur; ihr Name schlaegt den Code (der steht oft falsch auf Englisch)."""
    for lang, pat in _NAMES:
        if pat.match(name):
            return lang
    c = code.strip("\0 ").lower().replace("_", "-").split("-")[0]
    if c in _NONE or not c.isalpha():
        return UNKNOWN
    return _CODES.get(c, c.upper())


# ---------- Dateien lesen ----------
class _Window:
    """Zugriff auf Stellen der Datei; laedt nur nach, was fehlt."""

    def __init__(self, fetch: Callable[[int, int], Awaitable[bytes]]) -> None:
        self._fetch = fetch
        self._start = 0
        self._buf = b""
        self._requests = 0

    async def at(self, pos: int, size: int) -> bytes:
        if size > MAX_INDEX:
            raise QualityError("Inhaltsverzeichnis der Datei zu groß")
        off = pos - self._start
        if off < 0 or off + size > len(self._buf):
            if self._requests >= MAX_REQUESTS:
                raise QualityError("Tonspuren nicht gefunden")
            self._requests += 1
            self._buf, self._start, off = await self._fetch(pos, max(size, CHUNK)), pos, 0
        data = self._buf[off:off + size]
        if len(data) < size:
            raise QualityError("Datei unvollständig")
        return data


async def tracks(fetch: Callable[[int, int], Awaitable[bytes]]) -> list[str]:
    """Sprachen aller Tonspuren, jede einmal; "?" = ohne Angabe. fetch(Position, Anzahl) -> Bytes."""
    win = _Window(fetch)
    head = await win.at(0, 12)
    if head[:4] == b"\x1a\x45\xdf\xa3":
        found = await _mkv(win)
    elif head[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide"):
        found = await _mp4(win)
    else:
        raise QualityError("Dateiformat nennt keine Sprachen")
    return list(dict.fromkeys(found))


def _boxes(data: bytes, pos: int = 0) -> Iterator[tuple[bytes, bytes]]:
    while pos + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        head = 8
        if size == 1 and pos + 16 <= len(data):
            size, head = struct.unpack_from(">Q", data, pos + 8)[0], 16
        elif size == 0:
            size = len(data) - pos
        if size < head:
            return
        yield kind, data[pos + head:pos + size]
        pos += size


async def _mp4(win: _Window) -> list[str]:
    pos = 0
    for _ in range(64):
        size, kind = struct.unpack(">I4s", await win.at(pos, 8))
        head = 8
        if size == 1:
            size, head = struct.unpack(">Q", await win.at(pos + 8, 8))[0], 16
        if kind == b"moov" and size >= head:
            return _moov(await win.at(pos + head, size - head))
        if size < head:  # 0 = bis zum Ende der Datei: danach kommt nichts mehr
            break
        pos += size
    raise QualityError("Tonspuren nicht gefunden")


def _moov(data: bytes) -> list[str]:
    out = []
    for kind, trak in _boxes(data):
        if kind != b"trak":
            continue
        for k, mdia in _boxes(trak):
            if k != b"mdia":
                continue
            code = name = handler = ""
            for box, body in _boxes(mdia):
                if box == b"mdhd" and body:
                    at = 32 if body[0] == 1 else 20
                    if len(body) >= at + 2:
                        packed = struct.unpack_from(">H", body, at)[0]
                        code = code or "".join(chr(((packed >> s) & 31) + 0x60) for s in (10, 5, 0))
                elif box == b"elng":
                    code = body[4:].decode("latin-1").strip("\0") or code
                elif box == b"hdlr" and len(body) >= 12:
                    handler = body[8:12].decode("latin-1")
                    name = body[24:].decode("utf-8", "replace").strip("\0 ")
            if handler == "soun":
                out.append(language(code, name))
    return out


def _vint(data: bytes, pos: int, keep: bool) -> tuple[int, int] | None:
    """EBML-Zahl -> (Wert, Laenge); keep: Laengenbit behalten (Element-IDs). -1 = Groesse unbekannt."""
    if pos >= len(data) or not data[pos]:
        return None
    n = 9 - data[pos].bit_length()
    if pos + n > len(data):
        return None
    value = int.from_bytes(data[pos:pos + n], "big")
    if not keep:
        value &= (1 << 7 * n) - 1
        if value == (1 << 7 * n) - 1:
            value = -1
    return value, n


def _elements(data: bytes) -> Iterator[tuple[int, bytes]]:
    pos = 0
    while (ident := _vint(data, pos, True)) and (size := _vint(data, pos + ident[1], False)):
        start = pos + ident[1] + size[1]
        if size[0] < 0:
            return
        yield ident[0], data[start:start + size[0]]
        pos = start + size[0]


async def _mkv(win: _Window) -> list[str]:
    async def header(at: int) -> tuple[int, int, int]:
        raw = await win.at(at, 12)
        ident = _vint(raw, 0, True)
        size = _vint(raw, ident[1], False) if ident else None
        if not ident or not size:
            raise QualityError("Datei beschädigt")
        return ident[0], at + ident[1] + size[1], size[0]

    _, pos, size = await header(0)
    ident, base, _ = await header(pos + max(size, 0))
    if ident != 0x18538067:
        raise QualityError("Datei beschädigt")
    pos, listed = base, None
    for _ in range(64):
        ident, start, size = await header(pos)
        if ident == 0x1654AE6B and size >= 0:
            return [t for t in (_mkv_track(e) for i, e in _elements(await win.at(start, size)) if i == 0xAE) if t]
        if ident == 0x114D9B74 and size >= 0:  # Verzeichnis: wo stehen die Spuren?
            for _i, seek in _elements(await win.at(start, size)):
                entry = dict(_elements(seek))
                if entry.get(0x53AB) == b"\x16\x54\xae\x6b" and entry.get(0x53AC):
                    listed = base + int.from_bytes(entry[0x53AC], "big")
        if ident == 0x1F43B675 or size < 0:  # ab hier Bild und Ton
            if listed is None or listed <= pos:
                break
            pos, listed = listed, None
            continue
        pos = start + size
    raise QualityError("Tonspuren nicht gefunden")


def _mkv_track(entry: bytes) -> str | None:
    info = dict(_elements(entry))
    if int.from_bytes(info.get(0x83, b""), "big") != 2:
        return None
    code = info.get(0x22B59D) or info.get(0x22B59C) or b""
    return language(code.decode("latin-1"), info.get(0x536E, b"").decode("utf-8", "replace"))


# ---------- Abruf beim Anbieter ----------
def media_url(server: str, username: str, password: str, kind: str, item_id: Any, ext: str) -> str:
    """kind: "movie" oder "series" (Folge)."""
    ext = ext.lower() if re.fullmatch(r"[A-Za-z0-9]{2,5}", ext or "") else "mp4"
    return f"{server}/{kind}/{quote(str(username), safe='')}/{quote(str(password), safe='')}/{quote(str(item_id), safe='')}.{ext}"


async def read_languages(session: aiohttp.ClientSession, url: str) -> list[str]:
    """Sprachen der Tonspuren. Fehler immer als QualityError ohne URL (sie enthaelt die Zugangsdaten)."""
    async def fetch(pos: int, size: int) -> bytes:
        resp = await get_safe(session, url, same_host_only=False,
                              headers={**HTTP_HEADERS, "Range": f"bytes={pos}-{pos + size - 1}"},
                              timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=15))
        try:
            if resp.status not in (200, 206):
                raise QualityError(f"HTTP {resp.status}", resp.status in BLOCKED_STATUS)
            if pos and resp.status == 200:
                raise QualityError("Anbieter erlaubt keine Teilabfragen")
            buf = bytearray()
            async for chunk in resp.content.iter_chunked(65536):
                buf += chunk
                if len(buf) >= size:
                    break
            return bytes(buf[:size])
        finally:
            resp.close()  # Verbindung beim Anbieter sofort freigeben

    try:
        async with asyncio.timeout(READ_TIMEOUT):
            return await tracks(fetch)
    except TimeoutError:
        raise QualityError("Zeitüberschreitung") from None
    except (aiohttp.ClientError, OSError, ValueError, struct.error) as err:
        raise QualityError(type(err).__name__ if url_in(err, url) else describe_error(err)) from None


def first_episode(info: Any) -> tuple[str, str] | None:
    """(ID, Endung) der ersten Folge aus get_series_info."""
    seasons = info.get("episodes") if isinstance(info, dict) else None
    parts: Iterable[Any] = seasons.values() if isinstance(seasons, dict) else seasons if isinstance(seasons, list) else ()
    for season in parts:
        for ep in season if isinstance(season, list) else [season]:
            if isinstance(ep, dict) and ep.get("id"):
                return str(ep["id"]), str(ep.get("container_extension") or "")
    return None


# ---------- Was als Naechstes? ----------
Row = tuple[str, str, str, str]  # ("m:123" Film / "s:45" Serie, Dateiendung, Sprache der Kategorie, Titel)


def known(result: dict[str, Any] | None, now: float) -> bool:
    """Geprueft, oder vor Kurzem nicht lesbar gewesen."""
    return bool(result) and ("a" in result or now - float(result.get("t") or 0) < RETRY_AFTER)


def _groups(rows: Iterable[Row]) -> dict[tuple[str, str], list[Row]]:
    out: dict[tuple[str, str], list[Row]] = {}
    for r in rows:
        out.setdefault((r[0][0], r[2]), []).append(r)
    return out


def _survey(rows: list[Row], results: dict[str, dict[str, Any]], want: set[str], now: float) -> dict[str, Any]:
    done = [results[r[0]] for r in rows if known(results.get(r[0]), now)]
    read = [d for d in done if "a" in d]
    hits = sum(bool(want & set(d["a"])) for d in read)
    enough = len(read) >= SAMPLE or len(done) - len(read) >= SAMPLE or len(done) == len(rows)
    state = "done" if len(done) == len(rows) else "sample" if not enough else "search" if hits else "none"
    return {"total": len(rows), "done": len(done), "found": hits, "failed": len(done) - len(read),
            "blank": sum(d["a"] in ([], [UNKNOWN]) for d in read), "state": state}


def survey(rows: Iterable[Row], results: dict[str, dict[str, Any]], want: set[str], now: float) -> list[dict[str, Any]]:
    """Stand je Sprache (Filme und Serien getrennt), groesste zuerst."""
    return sorted(({"kind": k, "lang": lang, **_survey(g, results, want, now)} for (k, lang), g in _groups(rows).items()),
                  key=lambda x: -x["total"])


def next_batch(rows: Iterable[Row], results: dict[str, dict[str, Any]], want: set[str], now: float) -> list[Row]:
    """Erst je Sprache eine ueber die Liste verteilte Stichprobe, danach den Rest der Sprachen mit Fund -
    die mit dem hoechsten Anteil zuerst. Leer = fertig."""
    groups = sorted(_groups(rows).values(), key=len, reverse=True)
    rated = []
    for g in groups:
        s = _survey(g, results, want, now)
        left = [r for r in g if not known(results.get(r[0]), now)]
        if s["state"] == "sample":
            n = min(len(left), max(1, SAMPLE - (s["done"] - s["failed"])))
            return [left[i * len(left) // n] for i in range(n)]
        if s["state"] == "search":
            rated.append((s["found"] / max(s["done"] - s["failed"], 1), left))
    return max(rated, key=lambda x: x[0])[1][:BATCH] if rated else []


def totals(items: list[dict[str, Any]]) -> dict[str, int]:
    c: Counter[str] = Counter()
    for i in items:
        c.update({k: i[k] for k in ("total", "done", "found", "failed", "blank")})
    return dict(c)
