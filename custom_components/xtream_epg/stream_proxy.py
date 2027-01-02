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
from collections.abc import Callable, Sequence
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp import web

from .net import ResponseTooLarge, read_limited
from .stream_log import SLOW_GAP, Entry, StreamLog
from .ts_check import is_placeholder

_LOGGER = logging.getLogger(__name__)
# Grosser Lesepuffer: Anbieter liefern Live-TV in Schueben (ein Segment auf einmal). Mit dem aiohttp-Standard (64 KB)
# drosselt Home Assistant die Verbindung per TCP, statt den Schub aufzunehmen - der Player bekommt Daten spaeter.
READ_BUFSIZE = 1024 * 1024
# "Verbindung belegt" (viele Konten erlauben nur eine): beim Senderwechsel zaehlt der Anbieter die alte Verbindung
# noch kurz mit. Kurz erneut versuchen, statt dem Player sofort einen Fehler zu geben.
BUSY_STATUS = {429, 458, 460, 509}
BUSY_RETRY = (0.6, 1.0, 1.5, 2.0, 2.5)  # Sekunden, zusammen etwa 7,6 s
MAX_PLAYLIST = 2 * 1024 * 1024  # HLS-Listen sind wenige KB
LINK_TTL = 12 * 3600  # so lange gelten umgeschriebene Segment-Adressen (hoechstens; auf volle Stunden gerundet)
LINK_STEP = 3600
# Live-TS: kommt so lange nichts oder trennt der Anbieter, verbindet Home Assistant neu - der Player merkt hoechstens
# einen kurzen Sprung, statt im Ladekreis zu haengen.
LIVE_STALL = 12.0
# Manche Sender kommen beim Anbieter in Schueben (alle ~10 s ein Segment). Dort sind 10-12 s Pause normal - eine
# Neuverbindung waere ein unnoetiger Sprung im Bild. Hat ein Stream solche Pausen gezeigt, gilt diese Grenze.
LIVE_STALL_BURSTY = 25.0
RECONNECT = (0.3, 1.0, 2.0, 4.0)  # Pausen; danach aufgeben
SNIFF_PAUSE = 0.7  # Pause im Datenstrom: kein Platzhalter (der kommt am Stueck), sofort weitergeben
SNIFF = 3.0  # so lange hoechstens pruefen, ob der Anbieter nur ein Platzhalterbild sendet (kommt immer als Schub)
PLACEHOLDER = "Anbieter sendet nur ein Standbild (Sender dort gerade nicht verfügbar)"
MIN_HEALTHY = 10.0  # lief die Verbindung so lange, beginnt die Zaehlung der Versuche von vorn
TS_PACKET = 188
# Filme, Folgen, Aufnahmen mit bekannter Laenge: reisst die Verbindung ab, holt Home Assistant den Rest ab genau dieser
# Stelle (Range). Der groessere Lesepuffer ueberbrueckt die Zeit dafuer (je Wiedergabe hoechstens rund 8 MB).
FILE_BUFSIZE = 2 * 1024 * 1024
FILE_STALL = 15.0  # so lange ohne Daten, dann neu verbinden
FILE_RETRY = (0.3, 1.0, 2.0, 4.0, 8.0)  # Pausen; danach aufgeben
FILE_PROGRESS = 1024 * 1024  # kamen seit dem Verbinden so viele Bytes, beginnt die Zaehlung der Versuche von vorn
# kein Gesamt-Timeout: ein Live-Stream laeuft stundenlang; nur Verbindungsaufbau und Stillstand begrenzen
TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=45)
_REQ_HEADERS = ("Range", "User-Agent", "Accept", "If-Range")
_RESP_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag")
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "Content-Length, Content-Range",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
HLS_PATH = "/xtream_epg_hls"
_URI_ATTR = re.compile(r'URI="([^"]+)"')
_CONTENT_RANGE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")
_TARGET = re.compile(r"^#EXT-X-TARGETDURATION:\s*(\d+(?:\.\d+)?)", re.M)


def link_key(secret: str) -> bytes:
    return hashlib.sha256(b"xtream_epg-hls|" + secret.encode()).digest()


def _sig(key: bytes, exp: int, url: str) -> str:
    return hmac.new(key, f"{exp}|{url}".encode(), hashlib.sha256).hexdigest()[:32]


def make_link(base: str, key: bytes, url: str, now: float | None = None) -> str:
    # Ablauf auf volle Stunden: dasselbe Segment behaelt bei jedem Abruf der Liste dieselbe Adresse. Sonst laden
    # Player, die Segmente/Schluessel an der Adresse erkennen, alles bei jeder Aktualisierung neu.
    exp = (int(now if now is not None else time.time()) + LINK_TTL) // LINK_STEP * LINK_STEP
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
                headers: dict[str, str], bufsize: int = READ_BUFSIZE) -> aiohttp.ClientResponse:
    """GET beim Anbieter; ist die Verbindung "belegt", kurz warten und erneut - nur solange der Player wartet."""
    for delay in (*BUSY_RETRY, None):
        resp = await session.get(url, headers=headers, timeout=TIMEOUT, allow_redirects=True,
                                 read_bufsize=bufsize)
        if resp.status not in BUSY_STATUS or delay is None or _gone(request):
            return resp
        resp.close()
        _LOGGER.debug("Anbieter meldet belegt (HTTP %s) - neuer Versuch in %.1f s", resp.status, delay)
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


class _Stalled(Exception):
    """Anbieter liefert nichts mehr."""


async def _next_chunk(request: web.Request, resp: aiohttp.ClientResponse, stall: float | None) -> bytes:
    """Naechste Daten; b"" am Ende. Geht der Player, waehrend der Anbieter haengt, wird das binnen 1 s bemerkt -
    sonst bliebe die (oft einzige) Verbindung belegt und der naechste Sender startet nicht."""
    if data := resp.content.read_nowait(-1):
        return data
    task = asyncio.ensure_future(resp.content.readany())
    began = time.monotonic()
    try:
        while True:
            left = 1.0 if stall is None else max(0.0, stall - (time.monotonic() - began))
            done, _ = await asyncio.wait({task}, timeout=min(1.0, left))
            if done:
                return task.result()
            if _gone(request):
                raise ConnectionResetError
            if stall is not None and time.monotonic() - began >= stall:
                raise _Stalled
    finally:
        if not task.done():
            task.cancel()
            await asyncio.wait({task})


async def _pump(request: web.Request, out: web.StreamResponse, resp: aiohttp.ClientResponse,
                stall: Callable[[], float] | None, entry: Entry | None) -> None:
    """Daten eines Abrufs weitergeben, bis der Anbieter fertig ist. Fehler des Players: ConnectionResetError."""
    while True:
        t = time.monotonic()
        try:
            chunk = await _next_chunk(request, resp, stall() if stall else None)
        finally:  # auch wenn Player oder Anbieter waehrend des Wartens aufgeben - sonst fehlt gerade der Haenger
            if entry is not None and entry.first is not None:
                entry.note_gap(time.monotonic() - t)
        t2 = time.monotonic()
        if not chunk:
            return
        if entry is not None:
            if entry.first is None:
                entry.first = t2 - entry.t0
            entry.size += len(chunk)
        try:
            await out.write(chunk)  # alles, was da ist, sofort weiter
        except (aiohttp.ClientError, OSError, RuntimeError):
            raise ConnectionResetError from None  # Player weg - nicht mit einem Fehler des Anbieters verwechseln
        finally:
            if entry is not None:
                entry.blocked = max(entry.blocked, time.monotonic() - t2)


async def _sniff(request: web.Request, resp: aiohttp.ClientResponse) -> tuple[bytes, bool]:
    """Anfang eines Live-Senders lesen -> (Daten, nur Platzhalterbild?). Echte Sender verzoegert das kaum: sobald
    300 KB da sind, steht das Urteil fest."""
    buf = bytearray()
    began = time.monotonic()
    while (left := SNIFF - (time.monotonic() - began)) > 0:
        try:
            chunk = await _next_chunk(request, resp, min(left, SNIFF_PAUSE) if buf else left)
        except (_Stalled, aiohttp.ClientError, asyncio.TimeoutError):
            break
        if not chunk:
            break
        buf += chunk
        if (verdict := is_placeholder(bytes(buf))) is not None:
            return bytes(buf), verdict
    return bytes(buf), False


async def _reopen(request: web.Request, session: aiohttp.ClientSession, url: str, headers: dict[str, str],
                  origin: str) -> aiohttp.ClientResponse | None:
    """Neue Verbindung fuer einen laufenden Live-Sender; None, wenn der Anbieter gerade keinen Stream liefert."""
    try:
        async with asyncio.timeout(LIVE_STALL + 3):  # nur bis zur Antwort; danach gilt die Grenze des Streams
            resp = await session.get(url, headers=headers, allow_redirects=True, read_bufsize=READ_BUFSIZE,
                                     timeout=TIMEOUT)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return None
    if resp.status == 200 and not _is_playlist(resp) and allowed_target(str(resp.url), origin):
        return resp
    resp.close()
    return None


async def _relay_live(request: web.Request, session: aiohttp.ClientSession, url: str, headers: dict[str, str],
                      out: web.StreamResponse, resp: aiohttp.ClientResponse, entry: Entry | None,
                      head: bytes = b"") -> None:
    """Endloser TS-Strom: bei Trennung oder Stillstand neu verbinden, solange der Player zuschaut."""
    attempt = 0
    sent = entry if entry is not None else Entry("", "TS")  # zaehlt die Bytes auch ohne Protokoll
    current: aiohttp.ClientResponse | None = resp
    try:
        if head:  # beim Pruefen auf ein Platzhalterbild schon gelesen
            sent.first = time.monotonic() - sent.t0
            sent.size += len(head)
            await out.write(head)
        while True:
            if current is not None:
                began = time.monotonic()
                try:
                    await _pump(request, out, current, lambda: LIVE_STALL_BURSTY if sent.gap >= SLOW_GAP
                                else LIVE_STALL, sent)
                except (_Stalled, aiohttp.ClientError, asyncio.TimeoutError) as err:
                    _LOGGER.debug("Live-Stream unterbrochen: %s", type(err).__name__)
                finally:
                    current.close()  # vor dem neuen Versuch: viele Konten erlauben nur eine Verbindung
                current = None
                if time.monotonic() - began >= MIN_HEALTHY:
                    attempt = 0
            if attempt >= len(RECONNECT):
                sent.error = "Abgebrochen: Anbieter liefert nicht mehr"
                return
            await asyncio.sleep(RECONNECT[attempt])
            attempt += 1
            if _gone(request):
                return
            current = await _reopen(request, session, url, headers, url)
            if current is None:
                continue
            sent.reconnects += 1
            if rest := sent.size % TS_PACKET:  # angefangenes TS-Paket auffuellen, damit der Player im Takt bleibt
                sent.size += TS_PACKET - rest
                await out.write(b"\xff" * (TS_PACKET - rest))
    finally:
        if current is not None:
            current.close()


def _span(resp: aiohttp.ClientResponse) -> tuple[int, int, int] | None:
    """Ausschnitt der Datei in dieser Antwort: (erstes Byte, letztes Byte, Dateigroesse); None = nicht fortsetzbar."""
    if "Content-Encoding" in resp.headers:
        return None
    if resp.status == 206:
        m = _CONTENT_RANGE.match(resp.headers.get("Content-Range", "").strip())
        return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    if resp.status == 200 and resp.content_length:
        return 0, resp.content_length - 1, resp.content_length
    return None


async def _resume(session: aiohttp.ClientSession, url: str, headers: dict[str, str],
                  want: tuple[int, int, int]) -> tuple[aiohttp.ClientResponse | None, bool]:
    """Rest einer Datei ab want[0] -> (Antwort oder None, weiterer Versuch sinnvoll?). Nur wenn der Anbieter genau
    diesen Ausschnitt einer gleich grossen Datei liefert - sonst kaemen falsche Daten mitten in den Film."""
    pos, end, total = want
    headers = {k: v for k, v in headers.items() if k != "If-Range"}
    headers["Range"] = f"bytes={pos}-" if end == total - 1 else f"bytes={pos}-{end}"
    try:
        async with asyncio.timeout(FILE_STALL):
            resp = await session.get(url, headers=headers, allow_redirects=True, read_bufsize=FILE_BUFSIZE,
                                     timeout=TIMEOUT)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return None, True
    if resp.status == 206 and _span(resp) == want and allowed_target(str(resp.url), url):
        return resp, True
    resp.close()
    # Spulen nicht moeglich, andere Datei oder geloescht: kein weiterer Versuch. Alles andere kann voruebergehen.
    return None, resp.status >= 400 and resp.status not in (404, 410, 416)


async def _relay_file(request: web.Request, session: aiohttp.ClientSession, url: str, headers: dict[str, str],
                      out: web.StreamResponse, resp: aiohttp.ClientResponse, entry: Entry | None) -> bool:
    """Film, Folge oder Aufnahme weitergeben; nach Abriss oder Stillstand an derselben Stelle weiter -> vollstaendig?"""
    span = _span(resp)
    sent = entry if entry is not None else Entry("", "Datei")  # zaehlt die Bytes auch ohne Protokoll
    current: aiohttp.ClientResponse | None = resp
    attempt, since, lost = 0, 0, 0.0
    try:
        while True:
            if current is not None:
                try:
                    await _pump(request, out, current, (lambda: FILE_STALL) if span else None, sent)
                    if span is None:
                        return True
                except (_Stalled, aiohttp.ClientError, asyncio.TimeoutError) as err:
                    _LOGGER.debug("Datei unterbrochen: %s", type(err).__name__)
                finally:
                    current.close()  # vor dem neuen Versuch: viele Konten erlauben nur eine Verbindung
                current = None
                lost = time.monotonic()
                if span is not None and sent.size > span[1] - span[0]:
                    return True
                if sent.size - since >= FILE_PROGRESS:
                    attempt = 0
            if span is None or attempt >= len(FILE_RETRY):
                break
            await asyncio.sleep(FILE_RETRY[attempt])
            attempt += 1
            if _gone(request):
                raise ConnectionResetError
            current, again = await _resume(session, url, headers, (span[0] + sent.size, span[1], span[2]))
            if current is not None:
                since = sent.size
                sent.reconnects += 1
                sent.note_gap(time.monotonic() - lost)
            elif not again:
                break
        sent.error = "Abgebrochen: Anbieter liefert nicht mehr"
        return False
    finally:
        if current is not None:
            current.close()


async def relay(request: web.Request, session: aiohttp.ClientSession, url: str, base: str, key: bytes,
                log: StreamLog | None = None, label: str = "", live: bool = False,
                segment: bool = False, alternatives: Sequence[str] = (),
                on_placeholder: Callable[[str], None] | None = None) -> web.StreamResponse:
    """Abruf beim Anbieter und Weitergabe an den Player. Bricht der Player ab, wird die Verbindung zum Anbieter
    sofort geschlossen (viele Konten erlauben nur eine Verbindung - der naechste Sender soll gleich starten).
    live: endloser Sender (bei Aussetzern neu verbinden). segment: Teil einer HLS-Wiedergabe.
    alternatives: weitere Quellen desselben Senders - sie springen ein, wenn eine nicht laeuft oder der Anbieter dort nur
    ein Platzhalterbild sendet (dann auch on_placeholder(Adresse))."""
    headers = {h: request.headers[h] for h in _REQ_HEADERS if h in request.headers}
    if live:
        headers.pop("Range", None)  # ein Live-Strom hat keinen Anfang, ab dem man spulen koennte
        headers.pop("If-Range", None)
    entry: Entry | None = None
    if log is not None:
        entry = log.hls() if segment else log.start(label or "?", "TS" if live else "Datei", show=live)
    t0 = time.monotonic()

    def fail(status: int, text: str) -> web.Response:
        if entry is not None:
            entry.error = text
            log.show(entry)
        return web.Response(status=status, text=text, headers=CORS)

    resp: aiohttp.ClientResponse | None = None
    try:
        begin = b""
        rest = list(alternatives) if live else []
        waits = [] if live or segment else list(FILE_RETRY[:3])  # Film/Folge: kurze Stoerung beim Start abwarten
        while True:
            try:
                resp = await _open(request, session, url, headers, READ_BUFSIZE if live or segment else FILE_BUFSIZE)
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                _LOGGER.debug("Stream nicht erreichbar: %s", type(err).__name__)
                if waits and not _gone(request):
                    await asyncio.sleep(waits.pop(0))
                    continue
                if not rest or _gone(request):
                    return fail(502, "Anbieter nicht erreichbar")
            else:
                if waits and resp.status >= 500 and resp.status not in BUSY_STATUS and not _gone(request):
                    resp.close()
                    await asyncio.sleep(waits.pop(0))
                    continue
                if resp.status in (404, 410) or resp.status >= 500 and resp.status not in BUSY_STATUS:
                    skip = True  # diese Quelle gibt es nicht (mehr); 401/403/belegt betreffen das ganze Konto
                elif live and resp.status == 200 and not _is_playlist(resp) and allowed_target(str(resp.url), url):
                    begin, skip = await _sniff(request, resp)
                    if skip and on_placeholder is not None:
                        on_placeholder(url)
                    if skip and not rest and entry is not None:
                        entry.error = PLACEHOLDER
                else:
                    skip = False
                if not skip or not rest or _gone(request):
                    break
                resp.close()  # vor dem naechsten Versuch: viele Konten erlauben nur eine Verbindung
            url, begin = rest.pop(0), b""
            if entry is not None:
                entry.skipped += 1
        if not allowed_target(str(resp.url), url):  # Weiterleitung des Anbieters ins Heimnetz
            _LOGGER.debug("Weiterleitung ins lokale Netz blockiert")
            return fail(502, "Weiterleitung blockiert")
        if resp.status >= 400:
            _LOGGER.debug("Anbieter lehnt Stream ab: HTTP %s", resp.status)
            return fail(resp.status, f"Anbieter: HTTP {resp.status}")
        if _is_playlist(resp):
            try:
                # bis zum Ende lesen: content.read(n) liefert nur, was gerade da ist - Listen, die in mehreren
                # Paketen kommen (typisch ueber VPN), waren sonst abgeschnitten und der Player lud endlos
                raw = await read_limited(resp, MAX_PLAYLIST)
            except ResponseTooLarge:
                return fail(502, "HLS-Liste zu groß")
            except (aiohttp.ClientError, asyncio.TimeoutError):
                return fail(502, "HLS-Liste unvollständig")
            text = raw.decode("utf-8", "replace")
            if log is not None and entry is not None:
                if not segment:  # Eintrag je Wiedergabe statt je Listenabruf
                    log.finish(entry)
                    entry = log.hls(label)
                entry.error = ""
                if m := _TARGET.search(text):
                    entry.target = float(m.group(1))
                if entry.first is None:
                    entry.first = time.monotonic() - t0
            return web.Response(text=rewrite_playlist(text, str(resp.url), base, key),
                                content_type="application/vnd.apple.mpegurl", headers=CORS)
        if log is not None and entry is not None:
            log.show(entry)
        passed = {h: resp.headers[h] for h in _RESP_HEADERS if h in resp.headers}
        if "Content-Encoding" in resp.headers:  # aiohttp entpackt - die Laenge stimmt dann nicht mehr
            passed.pop("Content-Length", None)
        if live:  # der Strom kann aus mehreren Verbindungen bestehen: keine Laenge, kein Spulen
            for h in ("Content-Length", "Content-Range", "Accept-Ranges", "ETag", "Last-Modified"):
                passed.pop(h, None)
        out = web.StreamResponse(status=resp.status, headers={**CORS, **passed})
        await out.prepare(request)
        complete = False
        try:
            if live:
                await _relay_live(request, session, url, headers, out, resp, entry, begin)
            elif not segment:
                if not await _relay_file(request, session, url, headers, out, resp, entry):
                    return out
            else:
                part = Entry("", "HLS")
                await _pump(request, out, resp, None, part)
                if entry is not None:
                    took = max(time.monotonic() - t0 - part.blocked, 0.001)
                    entry.segments += 1
                    entry.size += part.size
                    entry.load += took
                    entry.slow_segments += bool(entry.target and took > entry.target)
                    entry.error = ""
            await out.write_eof()
            complete = True
        except (OSError, aiohttp.ClientError, asyncio.TimeoutError, RuntimeError):
            pass  # Player hat abgebrochen bzw. Anbieter hat aufgehoert - beides normal beim Senderwechsel
        finally:
            # Es fehlen Daten: Verbindung zum Player schliessen. Bliebe sie offen, wartete er endlos auf den
            # angekuendigten Rest (Content-Length), statt es selbst neu zu versuchen.
            if not complete and request.transport is not None:
                request.transport.close()
        return out
    finally:
        if resp is not None:
            resp.close()
        if log is not None and entry is not None and entry.kind != "HLS":
            log.finish(entry)
