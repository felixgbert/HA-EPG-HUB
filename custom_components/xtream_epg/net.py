"""Abgesicherte HTTP-Helfer: kontrollierte Weiterleitungen und Groessenlimits."""
from __future__ import annotations

import asyncio
import gzip
import ipaddress

import aiohttp
from yarl import URL


class BlockedRedirect(aiohttp.ClientError):
    """Weiterleitung aus Sicherheitsgruenden abgelehnt."""


class ResponseTooLarge(aiohttp.ClientError):
    """Antwort groesser als erlaubt."""


def is_internal_host(host: str | None) -> bool:
    """localhost oder IP-Literal aus Loopback/privaten/Link-Local-Netzen (Router, NAS, HA selbst)."""
    h = (host or "").strip("[]").lower().rstrip(".")
    if not h or h == "localhost" or h.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified or ip.is_multicast


async def get_safe(
    session: aiohttp.ClientSession,
    url: str,
    *,
    params: dict[str, str] | None = None,
    same_host_only: bool,
    max_redirects: int = 4,
    **kwargs,
) -> aiohttp.ClientResponse:
    """GET mit manueller Redirect-Kontrolle.

    same_host_only=True (Requests MIT Zugangsdaten in der URL): Weiterleitung nur auf denselben Host,
    damit das Passwort nie an Dritte geht. Immer verboten: Downgrade https->http, Nicht-HTTP-Schemata.
    """
    current = URL(url)
    for _ in range(max_redirects + 1):
        resp = await session.get(current, params=params, allow_redirects=False, **kwargs)
        params = None
        if resp.status not in (301, 302, 303, 307, 308):
            return resp
        location = resp.headers.get("Location")
        resp.release()
        if not location:
            raise BlockedRedirect("Weiterleitung ohne Ziel")
        new = current.join(URL(location))
        if new.scheme not in ("http", "https"):
            raise BlockedRedirect("Weiterleitung auf unzulaessiges Schema blockiert")
        if current.scheme == "https" and new.scheme != "https":
            raise BlockedRedirect("Weiterleitung auf unverschluesseltes http blockiert")
        if same_host_only and (new.host or "").lower() != (current.host or "").lower():
            raise BlockedRedirect("Weiterleitung auf anderen Host blockiert")
        # Eine Quelle im Internet darf nicht ins Heimnetz umleiten (SSRF: Router, NAS, HA-API ...);
        # selbst eingetragene lokale Quellen (http://192.168.x.x/epg.xml) duerfen intern weiterleiten.
        if is_internal_host(new.host) and not is_internal_host(current.host):
            raise BlockedRedirect("Weiterleitung ins lokale Netz blockiert")
        current = new
    raise BlockedRedirect("Zu viele Weiterleitungen")


async def read_limited(resp: aiohttp.ClientResponse, limit: int) -> bytes:
    buf = bytearray()
    async for chunk in resp.content.iter_chunked(65536):
        buf += chunk
        if len(buf) > limit:
            raise ResponseTooLarge("Antwort ueberschreitet Groessenlimit")
    return bytes(buf)


class InvalidDownload(ValueError):
    """Heruntergeladene Datei ist kein XMLTV (Fehlerseite, leer, beschaedigt) - der Cache bleibt erhalten."""


def is_transient(err: BaseException) -> bool:
    """Lohnt ein neuer Versuch? Zeitueberschreitung, Verbindungsabbruch, HTTP 5xx/429 - nicht aber 4xx,
    blockierte Weiterleitungen, zu grosse Dateien oder kaputte Inhalte."""
    if isinstance(err, aiohttp.ClientResponseError):
        return err.status >= 500 or err.status == 429
    return isinstance(err, (asyncio.TimeoutError, aiohttp.ClientConnectionError, aiohttp.ClientPayloadError))


MAX_UNPACKED = 3 * 1024**3  # wie xmltv.MAX_XML_BYTES: groesser entpackt = Dekompressionsbombe


def check_xmltv(path: str, max_unpacked: int = MAX_UNPACKED) -> None:
    """Pruefen, ob die Datei vollstaendiges XMLTV ist - eine Fehlerseite (HTML), eine leere Antwort oder ein
    abgebrochener Download darf die funktionierende Version im Cache nicht ersetzen.
    gzip wird dafuer einmal komplett entpackt (Stream, kein Speicherbedarf), das Ende muss </tv> sein."""
    try:
        with open(path, "rb") as fh:
            magic = fh.read(2)
        if magic == b"\x1f\x8b":
            head, tail, total = b"", b"", 0
            with gzip.open(path, "rb") as gz:
                while chunk := gz.read(1 << 20):
                    total += len(chunk)
                    if total > max_unpacked:
                        raise InvalidDownload("Datei entpackt zu groß (über 3 GB) – abgelehnt")
                    if len(head) < 4096:
                        head += chunk[: 4096 - len(head)]
                    tail = (tail + chunk)[-256:]
        else:
            with open(path, "rb") as fh:
                head = fh.read(4096)
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 256))
                tail = fh.read()
    except InvalidDownload:
        raise
    except (OSError, EOFError, ValueError):
        raise InvalidDownload("Datei beschädigt (gzip unvollständig)") from None
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if not text:
        raise InvalidDownload("Leere Antwort")
    if not text.startswith(b"<") or b"<html" in text or b"<!doctype html" in text:
        raise InvalidDownload("Antwort ist kein XMLTV (z. B. Fehler- oder Anmeldeseite)")
    if not tail.rstrip(b" \t\r\n\x00").lower().endswith((b"</tv>", b"<tv/>", b"<tv />")):
        raise InvalidDownload("Datei unvollständig (Ende fehlt – Download abgebrochen?)")
