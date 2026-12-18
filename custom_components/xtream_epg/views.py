"""Token-geschuetzte Auslieferung der EPG-Dateien."""
from __future__ import annotations

import os

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN, DOMAIN
from .util import token_matches

_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class EpgView(HomeAssistantView):
    url = "/api/xtream_epg/{token}/{filename}"
    name = "api:xtream_epg"
    requires_auth = False  # IPTV-Player koennen keinen HA-Login; Schutz = geheimer 192-Bit-Token in der URL

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, token: str, filename: str) -> web.StreamResponse:
        coordinator = None
        for c in self.hass.data.get(DOMAIN, {}).get("coordinators", {}).values():
            if token_matches(str(c.config_entry.data.get(CONF_TOKEN, "")), token):
                coordinator = c
        if coordinator is None or filename not in ("epg.xml", "epg.xml.gz"):
            return web.Response(status=404, headers=_HEADERS)
        path = coordinator.epg_path if filename == "epg.xml" else coordinator.gz_path
        if not await self.hass.async_add_executor_job(os.path.isfile, path):  # kein Datei-I/O im Event-Loop
            return web.Response(status=503, text="EPG wird noch erstellt.", headers=_HEADERS)
        ctype = "application/xml; charset=utf-8" if filename == "epg.xml" else "application/gzip"
        return web.FileResponse(path, headers={**_HEADERS, "Content-Type": ctype})
