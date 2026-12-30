"""Bildqualitaet: echte Aufloesung eines Senders messen und mit dem Kanalnamen vergleichen.

Keine Home-Assistant-Imports. Der Stream wird per aiohttp angelesen und nur als Bytes an ffprobe uebergeben:
so stehen die Zugangsdaten (Teil der Stream-URL) nie in der Prozessliste.
"""
from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from functools import lru_cache
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import HTTP_HEADERS
from .net import get_safe
from .ts_check import is_placeholder
from .util import describe_error

RANK = {"SD": 0, "HD": 1, "FHD": 2, "4K": 3, "8K": 4}
# Datenmengen, nach denen ffprobe es versucht: meist reicht die erste, 4K mit seltenen Keyframes braucht mehr
PROBE_STEPS = (1_000_000, 3_000_000, 8_000_000, 16_000_000)
STILL = "Nur Standbild vom Anbieter"  # ts_check.py; solche Quellen kommen ans Ende
PROBE_TIMEOUT = 20  # Sekunden je Sender (Verbinden + Lesen + Auswerten)
BLOCKED_STATUS = frozenset({401, 403, 429, 456, 458})  # Anbieter lehnt ab (Verbindungslimit, Sperre)

_TAGS = (
    ("8K", r"8K|4320P"),
    ("4K", r"4K|UHD|3840P|2160P?"),
    ("FHD", r"FHD|FULL[ -]?HD|1080[PI]?"),
    ("HD", r"HD(?!\+)|720P?"),  # "HD+" ist eine Senderplattform, keine Aufloesung
    ("SD", r"SD|LQ|576[PI]|480[PI]|360P"),
)
_TAG_RE = re.compile(
    r"(?<![A-Z0-9])(?:" + "|".join(f"(?P<q{i}>{p})" for i, (_, p) in enumerate(_TAGS)) + r")(?![A-Z0-9])", re.I)
# Sagt nichts ueber die Aufloesung; nur in Klammern oder am Ende, damit "Web TV" ein Name bleibt
_VAGUE_RE = re.compile(r"(?<=[(\[])\s*(?:WEB|MOBILE?)\s*(?=[)\]])|(?<=\s)(?:WEB|MOBILE?)(?=\s*$)", re.I)
_PREFIX_RE = re.compile(r"^\s*(?:[^:|]{1,12}[:|]\s*)+")


class QualityError(Exception):
    """Messung nicht moeglich (Text ohne Zugangsdaten, wird im Panel angezeigt)."""

    def __init__(self, text: str, blocked: bool = False) -> None:
        super().__init__(text)
        self.blocked = blocked


def tier(width: int, height: int) -> str:
    """Stufe nach Breite ODER Hoehe: 1920x800 (Kinoformat) und 1440x1080 sind beide FHD."""
    for name, w, h in (("8K", 7000, 4000), ("4K", 3200, 1800), ("FHD", 1700, 1000), ("HD", 1200, 700)):
        if width >= w or height >= h:
            return name
    return "SD"


def _plain(name: str) -> tuple[str, list[int]]:
    """Hochgestellte Zeichen aufloesen (UHD in Hochstellung) und je Zeichen die Position im Original merken."""
    out: list[str] = []
    pos: list[int] = []
    for i, ch in enumerate(name):
        for c in unicodedata.normalize("NFKC", ch):
            out.append(c)
            pos.append(i)
    return "".join(out), pos


def _tags(plain: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), next(_TAGS[int(k[1:])][0] for k, v in m.groupdict().items() if v))
            for m in _TAG_RE.finditer(plain)]


@lru_cache(maxsize=1 << 16)  # die Playlist ruft das fuer zehntausende Namen auf
def claimed(name: str) -> str | None:
    """Hoechste Qualitaet, die der Kanalname verspricht; None ohne Angabe (auch bei WEB/MOBILE)."""
    return max((t for _, _, t in _tags(_plain(name)[0])), key=RANK.__getitem__, default=None)


def suggest(name: str, actual: str) -> str:
    """Kanalname mit der gemessenen Qualitaet: "DAZN 1 4K" -> "DAZN 1 FHD", "DAZN 1 (WEB)" -> "DAZN 1 (HD)"."""
    if claimed(name) == actual:
        return name
    plain, pos = _plain(name)
    spans = [(a, b) for a, b, _ in _tags(plain)]
    if spans:
        # "UHD 1", "DE: HD 2": ohne das Qualitaetswort bliebe kein Name uebrig - es gehoert zum Sendernamen
        rest = plain
        for a, b in reversed(spans):
            rest = rest[:a] + rest[b:]
        if not re.search(r"[^\W\d_]", _PREFIX_RE.sub("", rest)):
            return name
    else:
        spans = [m.span() for m in _VAGUE_RE.finditer(plain)]
    if not spans:
        return f"{name.rstrip()} {actual}"
    result = name
    for a, b in reversed(spans):
        result = result[:pos[a]] + actual + result[pos[b - 1] + 1:]
    return re.sub(rf"\b{actual}(?:\s+{actual}\b)+", actual, result)  # "UHD 3840P" -> nur einmal


def compare(name: str, actual: str) -> dict[str, Any]:
    """verdict: match | lower (schlechter als versprochen) | higher | untagged (Name ohne Angabe)."""
    claim = claimed(name)
    if claim is None:
        verdict = "untagged"
    else:
        diff = RANK[actual] - RANK[claim]
        verdict = "match" if diff == 0 else "lower" if diff < 0 else "higher"
    return {"claim": claim, "verdict": verdict, "suggest": suggest(name, actual)}


def stream_url(server: str, username: str, password: str, stream_id: Any) -> str:
    parts = "/".join(quote(str(p), safe="") for p in (username, password, stream_id))
    return f"{server}/live/{parts}.ts"


def _fps(value: Any) -> float | None:
    try:
        num, den = str(value).split("/")
        fps = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return None
    return round(fps, 2) if 1 <= fps <= 240 else None


async def run_ffprobe(binary: str, data: bytes) -> dict[str, Any] | None:
    """Aufloesung aus den ersten Bytes eines MPEG-TS; None, wenn noch kein Bild erkannt wurde."""
    proc = await asyncio.create_subprocess_exec(
        binary, "-v", "quiet", "-protocol_whitelist", "pipe", "-f", "mpegts",
        "-probesize", str(PROBE_STEPS[-1]), "-analyzeduration", "10000000", "-i", "pipe:0",
        "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height,avg_frame_rate", "-of", "json",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await proc.communicate(data)
    finally:
        if proc.returncode is None:  # Zeitueberschreitung oder Abbruch
            proc.kill()
            await proc.wait()
    try:
        streams = json.loads(out).get("streams") or []
    except ValueError:
        return None
    if not streams or not streams[0].get("width") or not streams[0].get("height"):
        return None
    s = streams[0]
    w, h = int(s["width"]), int(s["height"])
    return {"w": w, "h": h, "fps": _fps(s.get("avg_frame_rate")), "codec": str(s.get("codec_name") or ""),
            "q": tier(w, h)}


async def measure(session: aiohttp.ClientSession, url: str, binary: str) -> dict[str, Any]:
    """Sender kurz oeffnen und die Aufloesung messen. Fehler immer als QualityError ohne URL."""
    try:
        async with asyncio.timeout(PROBE_TIMEOUT):
            # Anbieter leiten Streams ueblicherweise auf einen anderen Server um; die uebrigen Schutzregeln
            # (kein https -> http, nicht ins Heimnetz) gelten weiter.
            resp = await get_safe(session, url, same_host_only=False, headers=HTTP_HEADERS,
                                  timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=10))
            try:
                if resp.status != 200:
                    raise QualityError(f"HTTP {resp.status}", resp.status in BLOCKED_STATUS)
                buf = bytearray()
                steps = list(PROBE_STEPS)
                async for chunk in resp.content.iter_chunked(65536):
                    buf += chunk
                    if len(buf) >= steps[0]:
                        if len(steps) == len(PROBE_STEPS) and is_placeholder(bytes(buf)):
                            raise QualityError(STILL)
                        steps.pop(0)
                        if result := await run_ffprobe(binary, bytes(buf)):
                            return result
                        if not steps:
                            break
                if buf and steps and (result := await run_ffprobe(binary, bytes(buf))):
                    return result
                raise QualityError("Kein Bild erkannt" if buf else "Sender liefert keine Daten")
            finally:
                resp.close()  # nicht release(): die Verbindung beim Anbieter sofort freigeben
    except TimeoutError:
        raise QualityError("Zeitüberschreitung") from None
    except (aiohttp.ClientError, OSError, ValueError) as err:
        # Fehlertexte von aiohttp koennen die URL enthalten, und hier stehen die Zugangsdaten im Pfad
        raise QualityError(describe_error(err) if not url_in(err, url) else type(err).__name__) from None


def url_in(err: BaseException, url: str) -> bool:
    text = str(err)
    return "/live/" in text or "://" in text or any(p and p in text for p in url.split("/")[4:6])
