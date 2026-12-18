"""Abgesicherte HTTP-Helfer: kontrollierte Weiterleitungen und Groessenlimits."""
from __future__ import annotations

import aiohttp
from yarl import URL


class BlockedRedirect(aiohttp.ClientError):
    """Weiterleitung aus Sicherheitsgruenden abgelehnt."""


class ResponseTooLarge(aiohttp.ClientError):
    """Antwort groesser als erlaubt."""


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
        current = new
    raise BlockedRedirect("Zu viele Weiterleitungen")


async def read_limited(resp: aiohttp.ClientResponse, limit: int) -> bytes:
    buf = bytearray()
    async for chunk in resp.content.iter_chunked(65536):
        buf += chunk
        if len(buf) > limit:
            raise ResponseTooLarge("Antwort ueberschreitet Groessenlimit")
    return bytes(buf)
