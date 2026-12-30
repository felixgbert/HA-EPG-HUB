"""Xtream IPTV Hub."""
from __future__ import annotations

import os
import secrets

import voluptuous as vol
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_CLOSE, Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType

from homeassistant.helpers.storage import Store

from . import websocket
from .const import CONF_TOKEN, DOMAIN, PANEL_COMPONENT, PANEL_URL_PATH
from .coordinator import XtreamEpgCoordinator
from .lineup_manager import store_key as lineup_store_key
from .quality_check import store_key
from .xtream_server import VIEWS as XTREAM_VIEWS
from .views import EpgView

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
STATIC_URL = f"/{DOMAIN}_static"
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "frontend")


def _get(hass: HomeAssistant, entry_id: str) -> XtreamEpgCoordinator:
    coord = hass.data.get(DOMAIN, {}).get("coordinators", {}).get(entry_id)
    if coord is None:
        raise ServiceValidationError(f"Unbekannter Eintrag: {entry_id}")
    return coord


async def _async_register_panel(hass: HomeAssistant) -> None:
    """Seitenleisten-Eintrag 'IPTV Hub' (nur fuer Admins), solange mindestens ein Eintrag existiert."""
    store = hass.data[DOMAIN]
    if not store.get("static"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, FRONTEND_DIR, cache_headers=False)])
        store["static"] = True
    if store.get("panel"):
        return
    js = os.path.join(FRONTEND_DIR, f"{PANEL_COMPONENT}.js")
    version = int(await hass.async_add_executor_job(os.path.getmtime, js))  # Cache-Busting nach Updates
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title="IPTV Hub",
        sidebar_icon="mdi:television-guide",
        module_url=f"{STATIC_URL}/{PANEL_COMPONENT}.js?v={version}",
        require_admin=True,
        config={},
    )
    store["panel"] = True


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)

    async def refresh(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).trigger_refresh()

    async def set_override(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).set_override(
            call.data["provider_key"], call.data["source_channel_id"], call.data.get("country", ""))

    async def clear_override(call: ServiceCall) -> None:
        _get(hass, call.data["entry_id"]).clear_override(call.data["provider_key"], call.data.get("country", ""))

    async def rotate_token(call: ServiceCall) -> None:
        """Neuen geheimen URL-Token erzeugen; die alte EPG-URL wird sofort ungueltig."""
        coord = _get(hass, call.data["entry_id"])
        hass.config_entries.async_update_entry(
            coord.config_entry, data={**coord.config_entry.data, CONF_TOKEN: secrets.token_urlsafe(24)})

    short = vol.All(cv.string, vol.Length(min=1, max=200))
    base = {vol.Required("entry_id"): cv.string}
    country = {vol.Optional("country", default=""): vol.All(cv.string, vol.Strip, vol.Lower, vol.Match(r"^([a-z]{2})?$"))}
    # Nur Administratoren: sonst koennte jeder HA-Benutzer die EPG-URL ungueltig machen oder Zuordnungen aendern
    async_register_admin_service(hass, DOMAIN, "rotate_token", rotate_token, vol.Schema(base))
    async_register_admin_service(hass, DOMAIN, "refresh", refresh, vol.Schema(base))
    async_register_admin_service(hass, DOMAIN, "set_override", set_override, vol.Schema(
        {**base, **country, vol.Required("provider_key"): short, vol.Required("source_channel_id"): short}))
    async_register_admin_service(hass, DOMAIN, "clear_override", clear_override, vol.Schema(
        {**base, **country, vol.Required("provider_key"): short}))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = hass.data.setdefault(DOMAIN, {"coordinators": {}})
    if not store.get("view"):
        hass.http.register_view(EpgView(hass))
        for view in XTREAM_VIEWS:  # antworten nur, wenn bei einer Playlist der Player-Zugang aktiv ist
            hass.http.register_view(view(hass))
        store["view"] = True

    coordinator = XtreamEpgCoordinator(hass, entry)
    # Eigene Proxy-Session (Verbindungen zum Anbieter) beim Beenden von HA schliessen
    async def _close(_event: Event) -> None:
        await coordinator.async_close()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_CLOSE, _close))
    await coordinator.async_load()
    store["coordinators"][entry.entry_id] = coordinator

    await _async_register_panel(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    # Erster Lauf im Hintergrund nach dem HA-Start - und nur, wenn das gespeicherte EPG veraltet ist
    # oder die Einstellungen sich geaendert haben (ein Neustart laedt nicht jedes Mal alle Quellen neu)
    coordinator.async_start()
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coord = hass.data.get(DOMAIN, {}).get("coordinators", {}).get(entry.entry_id)
    if coord is not None:
        coord.cancel()  # laufenden Build im Executor stoppen, sonst laeuft er nach dem Reload parallel weiter
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN]["coordinators"].pop(entry.entry_id, None)
        if coord is not None:
            await coord.async_flush()
            await coord.async_close()
    elif coord is not None:
        coord.resume()  # Entladen gescheitert: Coordinator laeuft weiter, Builds duerfen nicht abbrechen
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
    await Store(hass, 1, store_key(entry.entry_id)).async_remove()
    await Store(hass, 1, lineup_store_key(entry.entry_id)).async_remove()
    ir.async_delete_issue(hass, DOMAIN, f"build_failed_{entry.entry_id}")
    # Panel erst entfernen, wenn kein Eintrag mehr existiert (nicht bei jedem Reload)
    store = hass.data.get(DOMAIN, {})
    others = [e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]
    if not others and store.get("panel"):
        frontend.async_remove_panel(hass, PANEL_URL_PATH)
        store["panel"] = False
