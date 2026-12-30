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
from .quality import QualityError
from .quality_check import MAX_PLAYLIST


def _coords(hass: HomeAssistant) -> dict[str, Any]:
    return hass.data.get(DOMAIN, {}).get("coordinators", {})


@callback
def async_register(hass: HomeAssistant) -> None:
    for cmd in (ws_entries, ws_subscribe, ws_report, ws_refresh, ws_source_add, ws_sources_save, ws_override, ws_categories, ws_debug,
                ws_quality, ws_quality_start, ws_quality_stop, ws_lineup, ws_lineup_config, ws_lineup_edit,
                ws_lineup_password, ws_lineup_measure):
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
    vol.Optional("country", default=""): vol.All(str, vol.Match(r"^[a-z]{0,6}$")),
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
        coord.set_override(msg["provider_key"], msg["source_channel_id"], msg["country"])
    else:
        coord.clear_override(msg["provider_key"], msg["country"])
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
    except FileNotFoundError:
        text = ""  # noch kein Lauf: der Playlist-Abschnitt allein hilft trotzdem
    except OSError as err:
        connection.send_error(msg["id"], "read_failed", f"Debug-Datei nicht lesbar: {type(err).__name__}")
        return
    # ein Report fuer das ganze Tool: EPG-Lauf und Playlist
    text = (text or "# Debug-Report\n\nNoch kein EPG-Lauf.\n") + coord.auto_sources_text() + coord.lineup.debug_text()
    connection.send_result(msg["id"], {"text": text, "path": coord.debug_path})


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/quality", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_quality(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Alle gespeicherten Messungen der Bildqualitaet samt Vergleich mit dem Kanalnamen."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    connection.send_result(msg["id"], {"rev": coord.quality.state["rev"], "results": coord.quality.all_results()})


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/quality/start",
    vol.Required("entry_id"): str,
    vol.Required("stream_ids"): vol.All([vol.All(str, vol.Length(max=64))], vol.Length(min=1, max=500)),
})
@websocket_api.require_admin
@callback
def ws_quality_start(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    try:
        coord.quality.start(msg["stream_ids"])
    except QualityError as err:
        connection.send_error(msg["id"], "quality", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/lineup/measure",
    vol.Required("entry_id"): str,
    vol.Optional("groups"): vol.All([vol.All(str, vol.Length(max=300))], vol.Length(min=1, max=2000)),
})
@websocket_api.require_admin
@callback
def ws_lineup_measure(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Bildqualitaet aller festen Sender der Playlist messen, die noch keinen Messwert haben."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    groups = set(msg["groups"]) if "groups" in msg else None
    todo = coord.lineup.measure_todo(groups)
    if not todo:
        connection.send_error(msg["id"], "quality", "Hier ist nichts (mehr) zu messen")
        return
    try:
        coord.quality.start(todo, limit=MAX_PLAYLIST)
    except QualityError as err:
        connection.send_error(msg["id"], "quality", str(err))
        return
    connection.send_result(msg["id"], {"queued": min(len(todo), MAX_PLAYLIST)})


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/quality/stop", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_quality_stop(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Nach dem gerade laufenden Sender anhalten."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.quality.stop()
    connection.send_result(msg["id"])


def _lineup_payload(hass: HomeAssistant, coord: Any, preview: bool = True) -> dict:
    """Vorschau, Einstellungen und Zugangsdaten - nur fuer Administratoren."""
    from homeassistant.helpers.network import NoURLAvailableError, get_url

    urls = {}
    for label, external in (("internal", False), ("external", True)):
        try:
            urls[label] = get_url(hass, allow_internal=not external, allow_external=external, allow_cloud=external,
                                  prefer_external=external, prefer_cloud=external)
        except NoURLAvailableError:
            pass
    return {**coord.lineup.panel(preview), "urls": urls}


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/lineup", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_lineup(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    connection.send_result(msg["id"], _lineup_payload(hass, coord))


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/lineup/config",
    vol.Required("entry_id"): str,
    vol.Optional("enabled"): bool,
    vol.Optional("movies"): bool,
    vol.Optional("series"): bool,
    vol.Optional("countries"): vol.All([vol.All(str, vol.Length(min=2, max=6))], vol.Length(max=30)),
    vol.Optional("full"): vol.All([vol.All(str, vol.Length(min=2, max=6))], vol.Length(max=30)),
    vol.Optional("quality_tag"): bool,
    vol.Optional("no_247"): bool,
    vol.Optional("vod"): vol.All([vol.All(str, vol.Length(min=2, max=6))], vol.Length(max=30)),
    vol.Optional("vod_langs"): vol.All([vol.All(str, vol.Length(min=2, max=8))], vol.Length(max=80)),
    vol.Optional("audio_check"): bool,
    vol.Optional("audio_langs"): vol.All([vol.All(str, vol.Length(min=2, max=8))], vol.Length(max=10)),
    vol.Optional("drop_genres"): vol.All([vol.All(str, vol.Length(max=40))], vol.Length(max=20)),
    vol.Optional("favorites"): vol.All([vol.All(str, vol.Length(max=60))], vol.Length(max=40)),
    vol.Optional("logo_style"): vol.In(["tile", "transparent"]),
    vol.Optional("no_replay"): bool,
    vol.Optional("event_filter"): bool,
    vol.Optional("hourly"): bool,
    vol.Optional("proxy"): bool,
    vol.Optional("tmdb_key"): vol.All(str, vol.Length(max=400)),
    vol.Optional("sport_only"): vol.All([vol.All(str, vol.Length(min=2, max=6))], vol.Length(max=30)),
    vol.Optional("top_count"): vol.All(int, vol.Range(min=5, max=300)),
    vol.Optional("regions"): vol.All([vol.All(str, vol.Length(max=10))], vol.Length(max=30)),
})
@websocket_api.require_admin
@callback
def ws_lineup_config(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.lineup.set_config({k: msg[k] for k in ("enabled", "movies", "series", "countries", "full", "quality_tag",
                                                       "no_247", "vod", "vod_langs", "drop_genres", "favorites",
                                                       "logo_style", "no_replay", "top_count", "regions",
                                                       "event_filter", "hourly", "proxy", "sport_only", "tmdb_key",
                                                       "audio_check", "audio_langs")
                                if k in msg})
    connection.send_result(msg["id"], _lineup_payload(hass, coord, preview=False))


@websocket_api.websocket_command({
    vol.Required("type"): "xtream_epg/lineup/edit",
    vol.Required("entry_id"): str,
    vol.Required("op"): vol.In(["rename", "move", "hide", "hide_group", "hide_vod", "group_name", "group_order", "logo",
                                "top", "reset"]),
    vol.Optional("key", default=""): vol.All(str, vol.Length(max=300)),
    vol.Optional("value"): vol.Any(None, bool, vol.All(str, vol.Length(max=300)),
                                   vol.All([vol.All(str, vol.Length(max=300))], vol.Length(max=2000))),
})
@websocket_api.require_admin
@callback
def ws_lineup_edit(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Umbenennen, verschieben, ausblenden, Gruppen ordnen - wirkt nach etwa einer Sekunde."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.lineup.edit(msg["op"], msg["key"], msg.get("value"))
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "xtream_epg/lineup/password", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_lineup_password(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Neues Passwort fuer den Player-Zugang; das alte gilt sofort nicht mehr."""
    coord = _coords(hass).get(msg["entry_id"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Eintrag")
        return
    coord.lineup.new_password()
    connection.send_result(msg["id"], _lineup_payload(hass, coord, preview=False))
