"""Einrichtung, Neu-Konfigurieren, kompletter Lauf, Auslieferung, Neustart und Fehlerfaelle."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.xtream_epg.const import DOMAIN, OPT_EVENT_EPG, OPT_SOURCES, OPT_SPORTS

SERVER = "http://provider.example:8080"
API = f"{SERVER}/player_api.php"
XMLTV = f"{SERVER}/xmltv.php"
DATA = {"server": SERVER, "username": "user", "password": "secret", "token": "tok_" + "a" * 28}
# keine externen Abrufe im Test: nur das Anbieter-EPG, keine Sport-APIs
OPTIONS = {OPT_SPORTS: False, OPT_EVENT_EPG: False, OPT_SOURCES: "# keine externen Quellen"}


def _xmltv() -> str:
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    fmt = lambda h: (now + timedelta(hours=h)).strftime("%Y%m%d%H%M%S +0000")  # noqa: E731
    progs = "".join(
        f'<programme channel="das.erste.de" start="{fmt(i)}" stop="{fmt(i + 1)}"><title>Sendung {i}</title></programme>'
        for i in range(6))
    return f'<?xml version="1.0"?><tv><channel id="das.erste.de"><display-name>Das Erste</display-name></channel>{progs}</tv>'


STREAMS = [{"stream_id": 1, "name": "DE: Das Erste HD", "epg_channel_id": "das.erste.de", "category_id": "1"}]
CATS = [{"category_id": "1", "category_name": "DE| Vollprogramm"}]


def _mock_provider(aioclient_mock, xmltv_status: int = 200) -> None:
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_live_streams"}, json=STREAMS)
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_live_categories"}, json=CATS)
    aioclient_mock.get(API, params={"username": "user", "password": "secret"},
                       json={"user_info": {"auth": 1}})
    if xmltv_status == 200:
        aioclient_mock.get(XMLTV, text=_xmltv())
    else:
        aioclient_mock.get(XMLTV, status=xmltv_status)


async def _setup(hass: HomeAssistant, aioclient_mock) -> MockConfigEntry:
    _mock_provider(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options=OPTIONS, unique_id=f"{SERVER}|user", title="user@provider.example")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


def _coord(hass, entry):
    return hass.data[DOMAIN]["coordinators"][entry.entry_id]


# ---------- Config-Flow ----------
async def test_user_flow_creates_entry_with_token(hass: HomeAssistant, aioclient_mock) -> None:
    _mock_provider(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.xtream_epg.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"server": "provider.example:8080/player_api.php", "username": "user", "password": "secret"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["server"] == SERVER  # normalisiert
    assert len(result["data"]["token"]) >= 32


async def test_user_flow_invalid_auth(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(API, json={"user_info": {"auth": 0}})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"server": SERVER, "username": "user", "password": "falsch"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_auth"}


async def test_reconfigure_keeps_token_and_password(hass: HomeAssistant, aioclient_mock) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options=OPTIONS, unique_id=f"{SERVER}|user", title="user@provider.example")
    entry.add_to_hass(hass)
    new = "http://neu.example:8080"
    aioclient_mock.get(f"{new}/player_api.php", json={"user_info": {"auth": 1}})
    with patch("custom_components.xtream_epg.async_setup_entry", return_value=True):
        result = await entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"server": new, "username": "user"})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data["server"] == new
    assert entry.data["password"] == "secret"  # leer gelassen -> beibehalten
    assert entry.data["token"] == DATA["token"]  # EPG-URL bleibt gleich
    assert entry.title == "user@neu.example"


# ---------- Kompletter Lauf ----------
async def test_full_build_serves_epg_with_token_only(hass: HomeAssistant, aioclient_mock, hass_client_no_auth) -> None:
    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    assert coord.data["with_epg"] == 1 and coord.data["programmes"] >= 5

    states = [s for s in hass.states.async_all("sensor") if s.entity_id.endswith("_epg_status")]
    assert len(states) == 1 and states[0].state == "ok"
    for s in hass.states.async_all():  # Zugangsdaten und Provider-Host nirgends im State
        text = str(s.attributes) + s.state
        assert "secret" not in text and "provider.example:8080/xmltv" not in text

    client = await hass_client_no_auth()
    resp = await client.get(f"/api/{DOMAIN}/{DATA['token']}/epg.xml")
    assert resp.status == 200
    body = await resp.text()
    assert 'channel id="das.erste.de"' in body and "Sendung 1" in body
    assert (await client.get(f"/api/{DOMAIN}/falsch/epg.xml")).status == 404
    assert (await client.get(f"/api/{DOMAIN}/{DATA['token']}/../../secrets.yaml")).status == 404


async def test_restart_does_not_redownload_fresh_epg(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    calls = aioclient_mock.call_count
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == calls  # EPG frisch, Einstellungen gleich -> kein neuer Lauf

    hass.config_entries.async_update_entry(entry, options={**OPTIONS, "days_ahead": 3})  # Einstellung geaendert
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count > calls


async def test_error_page_does_not_replace_cache_and_issue_after_three_failures(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    first = coord.data["last_update"]

    aioclient_mock.clear_requests()
    _mock_provider(aioclient_mock, xmltv_status=404)
    with patch("custom_components.xtream_epg.coordinator.RETRY_DELAYS", (0, 0)):
        for _ in range(3):
            await coord.async_refresh()
    # Quelle kaputt -> Cache genutzt, Lauf erfolgreich, letztes EPG bleibt
    assert coord.last_update_success
    assert coord.data["last_update"] != first
    assert coord.data["sources"][0]["status"] == "cached"

    # Playlist und alle Quellen weg -> Lauf scheitert, nach 3 Fehlschlaegen ein Reparatur-Hinweis
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, status=500)
    aioclient_mock.get(XMLTV, status=500)
    coord.channels = []
    with patch("custom_components.xtream_epg.coordinator.RETRY_DELAYS", (0, 0)):
        for _ in range(3):
            await coord.async_refresh()
    await hass.async_block_till_done()
    assert not coord.last_update_success
    assert ir.async_get(hass).async_get_issue(DOMAIN, coord.issue_id) is not None
    status = [s for s in hass.states.async_all("sensor") if s.entity_id.endswith("_epg_status")][0]
    assert status.state == "error"
    cov = [s for s in hass.states.async_all("sensor") if s.entity_id.endswith("_epg_abdeckung") or s.entity_id.endswith("_epg_coverage")]
    assert cov and cov[0].state != "unavailable"  # letztes EPG wird weiter ausgeliefert


@pytest.mark.parametrize("body", ["<!DOCTYPE html><html>Just a moment...</html>", ""])
async def test_html_error_page_is_rejected(hass: HomeAssistant, aioclient_mock, body) -> None:
    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_live_streams"}, json=STREAMS)
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_live_categories"}, json=CATS)
    aioclient_mock.get(XMLTV, text=body)
    await coord.async_refresh()
    src = coord.data["sources"][0]
    assert src["status"] == "cached" and "XMLTV" in (src["error"] or "") or "Leere" in (src["error"] or "")
    assert coord.data["with_epg"] == 1  # altes EPG aus dem Cache weiter genutzt


# ---------- Security ----------
async def test_panel_commands_are_admin_only(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_admin_user) -> None:
    entry = await _setup(hass, aioclient_mock)
    hass_admin_user.groups = []  # Benutzer ohne Admin-Rechte
    client = await hass_ws_client(hass)
    for msg in ({"type": "xtream_epg/entries"}, {"type": "xtream_epg/debug", "entry_id": entry.entry_id},
                {"type": "xtream_epg/sources/add", "entry_id": entry.entry_id, "url": "http://evil.example/x.xml"}):
        await client.send_json_auto_id(msg)
        res = await client.receive_json()
        assert not res["success"] and res["error"]["code"] == "unauthorized"


async def test_diagnostics_contain_no_secrets(hass: HomeAssistant, aioclient_mock) -> None:
    from custom_components.xtream_epg.diagnostics import async_get_config_entry_diagnostics

    entry = await _setup(hass, aioclient_mock)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("secret", DATA["token"], "provider.example"):
        assert secret not in text
