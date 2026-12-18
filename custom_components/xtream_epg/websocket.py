"""WebSocket-API fuer das Seitenleisten-Panel (nur Administratoren)."""
from __future__ import annotations

import json
import os
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_STATUS
from .coordinator import SourceError


def _coords(hass: HomeAssistant) -> dict[str, Any]:
    return hass.data.get(DOMAIN, {}).get("coordinators", {})


@callback
def async_register(hass: HomeAssistant) -> None:
    for cmd in (ws_entries, ws_subscribe, ws_report, ws_refresh, ws_source_add, ws_sources_save, ws_override, ws_categories, ws_debug):
        websocket_api.async_register_command(hass, cmd)


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/entries"})
@websocket_api.require_admin
@callback
def ws_entries(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    connection.send_result(msg["id"], [c.status() for c in _coords(hass).values()])


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/subscribe", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Status sofort und danach bei jeder Aenderung (Fortschritt, Ende eines Laufs) senden."""
    entry_id = msg["entry_id"]
    if entry_id not in _coords(hass):
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return

    @callback
    def forward() -> None:
        # Coordinator bei jedem Aufruf neu nachschlagen: nach einem Reload gibt es eine neue Instanz
        coord = _coords(hass).get(entry_id)
        if coord is not None:
            connection.send_message(websocket_api.event_message(msg["id"], coord.status()))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_STATUS.format(entry_id), forward)
    connection.send_result(msg["id"])
    forward()


def _read_report(path: str) -> dict[str, Any] | None:
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data.pop("report_file", None)
    return data


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/report", vol.Required("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_report(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    try:
        report = await hass.async_add_executor_job(_read_report, coord.report_path)
    except (OSError, ValueError) as err:
        connection.send_error(msg["id"], "read_failed", f"Report nicht lesbar: {type(err).__name__}")
        return
    connection.send_result(msg["id"], report)


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/refresh", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_refresh(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.trigger_refresh()
    connection.send_result(msg["id"])


_SHORT = vol.All(str, vol.Length(min=1, max=200))


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/sources/add",
    vol.Required("entry_id"): str,
    vol.Required("url"): vol.All(str, vol.Length(min=1, max=2048)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_source_add(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    try:
        await coord.async_add_source(msg["url"])
    except SourceError as err:
        connection.send_error(msg["id"], "invalid_source", str(err))
        return
    connection.send_result(msg["id"], coord.source_list())


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/sources/save",
    vol.Required("entry_id"): str,
    vol.Required("sources"): vol.All(
        [{vol.Required("id"): _SHORT, vol.Required("enabled"): bool}], vol.Length(max=50)),
})
@websocket_api.require_admin
@callback
def ws_sources_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Reihenfolge, Aktivierung und Loeschen (nicht enthaltene IDs) in einem Schritt."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.set_sources(msg["sources"])
    connection.send_result(msg["id"], coord.source_list())


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/override",
    vol.Required("entry_id"): str,
    vol.Required("provider_key"): _SHORT,
    vol.Optional("source_channel_id"): vol.Any(None, _SHORT),
})
@websocket_api.require_admin
@callback
def ws_override(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Manuelle Zuordnung setzen (source_channel_id) oder loeschen (leer/None)."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    if msg.get("source_channel_id"):
        coord.set_override(msg["provider_key"], msg["source_channel_id"])
    else:
        coord.clear_override(msg["provider_key"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/categories",
    vol.Required("entry_id"): str,
    vol.Required("excluded"): vol.All([vol.All(str, vol.Length(max=64))], vol.Length(max=20000)),
})
@websocket_api.require_admin
@callback
def ws_categories(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Kategorien, die nicht ins EPG sollen (wirksam ab dem naechsten Lauf)."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.set_excluded_categories(msg["excluded"])
    connection.send_result(msg["id"])


def _read_text(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return fh.read()


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/debug", vol.Required("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_debug(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Debug-Report des letzten Laufs als Text (zum Kopieren)."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    try:
        text = await hass.async_add_executor_job(_read_text, coord.debug_path)
    except OSError as err:
        connection.send_error(msg["id"], "read_failed", f"Debug-Datei nicht lesbar: {type(err).__name__}")
        return
    connection.send_result(msg["id"], {"text": text, "path": coord.debug_path})
