"""Xtream EPG Hub."""
from __future__ import annotations

import os
import secrets

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from homeassistant.helpers.storage import Store

from .const import CONF_TOKEN, DOMAIN
from .coordinator import XtreamEpgCoordinator
from .views import EpgView

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _get(hass: HomeAssistant, entry_id: str) -> XtreamEpgCoordinator:
    coord = hass.data.get(DOMAIN, {}).get("coordinators", {}).get(entry_id)
    if coord is None:
        raise ServiceValidationError(f"Unbekannter Eintrag: {entry_id}")
    return coord


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def refresh(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).trigger_refresh()

    async def set_override(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).set_override(call.data["provider_key"], call.data["source_channel_id"])

    async def clear_override(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).clear_override(call.data["provider_key"])

    async def rotate_token(call: ServiceCall) -> None:
        """Neuen geheimen URL-Token erzeugen; die alte EPG-URL wird sofort ungueltig."""
        coord = _get(hass, call.data["entry_id"])
        hass.config_entries.async_update_entry(
            coord.config_entry, data={**coord.config_entry.data, CONF_TOKEN: secrets.token_urlsafe(24)})

    short = vol.All(cv.string, vol.Length(min=1, max=200))
    base = {vol.Required("entry_id"): cv.string}
    hass.services.async_register(DOMAIN, "rotate_token", rotate_token, vol.Schema(base))
    hass.services.async_register(DOMAIN, "refresh", refresh, vol.Schema(base))
    hass.services.async_register(DOMAIN, "set_override", set_override, vol.Schema(
        {**base, vol.Required("provider_key"): short, vol.Required("source_channel_id"): short}))
    hass.services.async_register(DOMAIN, "clear_override", clear_override, vol.Schema(
        {**base, vol.Required("provider_key"): short}))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = hass.data.setdefault(DOMAIN, {"coordinators": {}})
    if not store.get("view"):
        hass.http.register_view(EpgView(hass))
        store["view"] = True

    coordinator = XtreamEpgCoordinator(hass, entry)
    await coordinator.async_load()
    store["coordinators"][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    # Erster Lauf im Hintergrund, damit der HA-Start nicht blockiert (Downloads koennen Minuten dauern)
    coordinator.trigger_refresh()
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN]["coordinators"].pop(entry.entry_id, None)
    return ok


def _purge(base: str, entry_id: str) -> None:
    for folder in (base, os.path.join(base, "cache")):
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if name.startswith(entry_id):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Beim Entfernen alle gespeicherten Daten (EPG, Cache, Report, Kanalliste) loeschen."""
    await hass.async_add_executor_job(_purge, hass.config.path(DOMAIN), entry.entry_id)
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
