"""Minimaler async Xtream-Codes-Client."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import HTTP_HEADERS
from .net import get_safe, read_limited
from .util import describe_error

MAX_JSON_BYTES = 256 * 1024 * 1024


class XtreamError(Exception):
    """Generic Xtream error (Text enthaelt nie Zugangsdaten)."""


class XtreamAuthError(XtreamError):
    """Anbieter verweigert den Zugriff. `definite`: die Zugangsdaten selbst sind abgelehnt (auth=0 oder HTTP 401) -
    ein 403 kommt dagegen auch von einer voruebergehenden Sperre (VPN-Adresse, zu viele Abfragen)."""

    def __init__(self, message: str, definite: bool = False) -> None:
        super().__init__(message)
        self.definite = definite


def normalize_server(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "http://" + url
    url = re.sub(r"/(?:player_api|get|xmltv|panel_api)\.php.*$", "", url, flags=re.I)
    return url.rstrip("/")


class XtreamClient:
    def __init__(self, session: aiohttp.ClientSession, server: str, username: str, password: str) -> None:
        self._session = session
        self.server = normalize_server(server)
        self.username = username
        self.password = password

    @property
    def xmltv_url(self) -> str:
        return f"{self.server}/xmltv.php?username={quote(self.username)}&password={quote(self.password)}"

    async def _get(self, **params: str) -> Any:
        query = {"username": self.username, "password": self.password, **params}
        try:
            resp = await get_safe(
                self._session, f"{self.server}/player_api.php", params=query, same_host_only=True,
                headers=HTTP_HEADERS, timeout=aiohttp.ClientTimeout(total=300),
            )
            async with resp:
                if resp.status in (401, 403):
                    raise XtreamAuthError(f"HTTP {resp.status}", definite=resp.status == 401)
                resp.raise_for_status()
                body = await read_limited(resp, MAX_JSON_BYTES)
            return await asyncio.get_running_loop().run_in_executor(None, json.loads, body)
        except XtreamError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            # "from None": die verkettete Original-Exception enthaelt die URL samt Passwort und
            # wuerde sonst im Traceback geloggt.
            raise XtreamError(describe_error(err)) from None

    async def authenticate(self) -> dict[str, Any]:
        data = await self._get()
        info = data.get("user_info") if isinstance(data, dict) else None
        if not isinstance(info, dict):
            raise XtreamAuthError("Unerwartete Antwort bei der Anmeldung")
        if str(info.get("auth")) != "1":
            raise XtreamAuthError("Login abgelehnt", definite=True)
        return data

    async def call(self, action: str, **params: str) -> Any:
        """Beliebige player_api-Abfrage (Filme, Serien, Infos) - Antwort unveraendert."""
        return await self._get(action=action, **params)

    async def live_streams(self) -> list[dict[str, Any]]:
        data = await self._get(action="get_live_streams")
        if not isinstance(data, list):
            raise XtreamError("Unerwartete Antwort bei get_live_streams")
        return data

    async def live_categories(self) -> list[dict[str, Any]]:
        data = await self._get(action="get_live_categories")
        if not isinstance(data, list):
            raise XtreamError("Unerwartete Antwort bei get_live_categories")
        return data
