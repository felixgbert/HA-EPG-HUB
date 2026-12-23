"""Streams ueber Home Assistant durchreichen (statt Weiterleitung zum Anbieter).

Noetig, wenn der Anbieter Abrufe vom Player ablehnt, Home Assistant aber durchlaesst - z. B. weil Home Assistant
ueber ein VPN ins Netz geht und der Player nicht (Anbieter antwortet dann mit 403/511), oder weil ein Browser-Player
die Segmente des Anbieters wegen fehlender CORS-Header nicht laden darf.
HLS-Listen (.m3u8) werden umgeschrieben: jede Segment-/Unterlisten-Adresse zeigt auf /xtream_epg_hls/... mit einer
HMAC-Signatur und Ablaufzeit - so ist der Endpunkt kein offener Proxy, obwohl Player dort keine Zugangsdaten senden.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import logging
import re
import time
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp import web

_LOGGER = logging.getLogger(__name__)
# Grosser Lesepuffer: Anbieter liefern Live-TV in Schueben (ein Segment auf einmal). Mit dem aiohttp-Standard (64 KB)
# drosselt Home Assistant die Verbindung per TCP, statt den Schub aufzunehmen - der Player bekommt Daten spaeter.
READ_BUFSIZE = 1024 * 1024
# "Verbindung belegt" (viele Konten erlauben nur eine): beim Senderwechsel zaehlt der Anbieter die alte Verbindung
# noch kurz mit. Kurz erneut versuchen, statt dem Player sofort einen Fehler zu geben.
BUSY_STATUS = {429, 458, 460, 509}
BUSY_RETRY = (0.6, 1.0, 1.5, 2.0, 2.5)  # Sekunden, zusammen etwa 7,6 s
MAX_PLAYLIST = 2 * 1024 * 1024  # HLS-Listen sind wenige KB
LINK_TTL = 12 * 3600  # so lange gelten umgeschriebene Segment-Adressen
# kein Gesamt-Timeout: ein Live-Stream laeuft stundenlang; nur Verbindungsaufbau und Stillstand begrenzen
TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=45)
_REQ_HEADERS = ("Range", "User-Agent", "Accept", "If-Range")
_RESP_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag")
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "Content-Length, Content-Range",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
HLS_PATH = "/xtream_epg_hls"
_URI_ATTR = re.compile(r'URI="([^"]+)"')


def link_key(secret: str) -> bytes:
    return hashlib.sha256(b"xtream_epg-hls|" + secret.encode()).digest()


def _sig(key: bytes, exp: int, url: str) -> str:
    return hmac.new(key, f"{exp}|{url}".encode(), hashlib.sha256).hexdigest()[:32]


def make_link(base: str, key: bytes, url: str, now: float | None = None) -> str:
    exp = int(now if now is not None else time.time()) + LINK_TTL
    enc = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return f"{base}{HLS_PATH}/{exp}/{_sig(key, exp, url)}/{enc}"


def open_link(keys: list[bytes], exp: str, sig: str, enc: str, now: float | None = None) -> tuple[int, str] | None:
    """-> (Index des passenden Schluessels, Ziel-URL) oder None (falsch signiert, abgelaufen, kaputt)."""
    if not exp.isdigit() or int(exp) < (now if now is not None else time.time()):
        return None
    try:
        url = base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if not url.startswith(("http://", "https://")):
        return None
    hit = None
    for i, key in enumerate(keys):  # alle pruefen (zeitkonstant je Schluessel)
        if hmac.compare_digest(_sig(key, int(exp), url), sig):
            hit = i
    return None if hit is None else (hit, url)


def allowed_target(url: str, provider_url: str) -> bool:
    """Ziel einer signierten HLS-Adresse: kein Rechner im Heimnetz (Router, NAS, Home Assistant selbst) - ausser der
    Anbieter steht selbst dort. Sonst koennte eine manipulierte Liste Home Assistant interne Seiten abrufen lassen."""
    from .net import is_internal_host

    host = urlsplit(url).hostname
    return not is_internal_host(host) or is_internal_host(urlsplit(provider_url).hostname)


def rewrite_playlist(text: str, src_url: str, base: str, key: bytes, now: float | None = None) -> str:
    """Alle Adressen einer HLS-Liste (Segmente, Unterlisten, URI="..." in EXT-X-KEY/-MAP/-MEDIA) ueber HA leiten."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            out.append(make_link(base, key, urljoin(src_url, s), now))
        elif s.startswith("#") and 'URI="' in s:
            out.append(_URI_ATTR.sub(lambda m: f'URI="{make_link(base, key, urljoin(src_url, m.group(1)), now)}"', s))
        else:
            out.append(line)
    return "\n".join(out) + "\n"


async def head(session: aiohttp.ClientSession, request: web.Request, url: str) -> web.Response:
    """HEAD fuer Filme/Folgen: Groesse und Spulbarkeit vom Anbieter (Player brauchen das fuers Vorspulen) - ohne
    Download. Antwortet der Anbieter nicht, genuegt ein 200."""
    headers = {h: request.headers[h] for h in ("User-Agent",) if h in request.headers}
    try:
        async with session.head(url, headers=headers, allow_redirects=True,
                                timeout=aiohttp.ClientTimeout(total=15)) as resp:
            passed = {h: resp.headers[h] for h in _RESP_HEADERS if h in resp.headers}
            return web.Response(status=resp.status if resp.status < 400 else 200, headers={**CORS, **passed})
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return web.Response(status=200, headers=CORS)


def _is_playlist(resp: aiohttp.ClientResponse) -> bool:
    ctype = resp.headers.get("Content-Type", "").lower()
    return "mpegurl" in ctype or resp.url.path.lower().endswith(".m3u8")


def _gone(request: web.Request) -> bool:
    transport = request.transport
    return transport is None or transport.is_closing()


async def _open(request: web.Request, session: aiohttp.ClientSession, url: str,
                headers: dict[str, str]) -> aiohttp.ClientResponse:
    """GET beim Anbieter; ist die Verbindung "belegt", kurz warten und erneut - nur solange der Player wartet."""
    for delay in (*BUSY_RETRY, None):
        resp = await session.get(url, headers=headers, timeout=TIMEOUT, allow_redirects=True,
                                 read_bufsize=READ_BUFSIZE)
        if resp.status not in BUSY_STATUS or delay is None or _gone(request):
            return resp
        resp.close()
        _LOGGER.debug("Anbieter meldet belegt (HTTP %s) - neuer Versuch in %.1f s", resp.status, delay)
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


async def relay(request: web.Request, session: aiohttp.ClientSession, url: str, base: str,
                key: bytes) -> web.StreamResponse:
    """Abruf beim Anbieter und Weitergabe an den Player. Bricht der Player ab, wird die Verbindung zum Anbieter
    sofort geschlossen (viele Konten erlauben nur eine Verbindung - der naechste Sender soll gleich starten)."""
    headers = {h: request.headers[h] for h in _REQ_HEADERS if h in request.headers}
    try:
        resp = await _open(request, session, url, headers)
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        _LOGGER.debug("Stream nicht erreichbar: %s", type(err).__name__)
        return web.Response(status=502, text="Anbieter nicht erreichbar", headers=CORS)
    try:
        if not allowed_target(str(resp.url), url):  # Weiterleitung des Anbieters ins Heimnetz
            _LOGGER.debug("Weiterleitung ins lokale Netz blockiert")
            return web.Response(status=502, text="Weiterleitung blockiert", headers=CORS)
        if resp.status >= 400:
            _LOGGER.debug("Anbieter lehnt Stream ab: HTTP %s", resp.status)
            return web.Response(status=resp.status, text=f"Anbieter: HTTP {resp.status}", headers=CORS)
        if _is_playlist(resp):
            raw = await resp.content.read(MAX_PLAYLIST + 1)
            if len(raw) > MAX_PLAYLIST:
                return web.Response(status=502, text="HLS-Liste zu groß", headers=CORS)
            text = rewrite_playlist(raw.decode("utf-8", "replace"), str(resp.url), base, key)
            return web.Response(text=text, content_type="application/vnd.apple.mpegurl", headers=CORS)
        passed = {h: resp.headers[h] for h in _RESP_HEADERS if h in resp.headers}
        if "Content-Encoding" in resp.headers:  # aiohttp entpackt - die Laenge stimmt dann nicht mehr
            passed.pop("Content-Length", None)
        out = web.StreamResponse(status=resp.status, headers={**CORS, **passed})
        await out.prepare(request)
        try:
            async for chunk in resp.content.iter_any():  # alles, was da ist, sofort weiter - kein Warten auf Blockgroesse
                await out.write(chunk)
            await out.write_eof()
        except (ConnectionResetError, aiohttp.ClientError, asyncio.TimeoutError, RuntimeError):
            pass  # Player hat abgebrochen bzw. Anbieter hat aufgehoert - beides normal beim Senderwechsel
        return out
    finally:
        resp.close()
