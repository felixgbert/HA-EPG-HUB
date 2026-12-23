"""Diagnose-Download mit geschwaerzten Geheimnissen."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

TO_REDACT = {"password", "username", "token", "server", "unique_id", "title", "sources", "report_file",
             "internal_xml", "internal_gz", "external_xml", "external_gz",
             "provider_proxy"}  # Proxy-Adresse kann Zugangsdaten enthalten (http://benutzer:passwort@host:port)


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    coord = hass.data[DOMAIN]["coordinators"].get(entry.entry_id)
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "stats": async_redact_data(dict(coord.data or {}), TO_REDACT) if coord else None,
        "channels_cached": len(coord.channels) if coord else None,
    }
