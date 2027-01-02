"""Einrichtung, Neu-Konfigurieren, kompletter Lauf, Auslieferung, Neustart und Fehlerfaelle."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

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
                {"type": "xtream_epg/quality", "entry_id": entry.entry_id},
                {"type": "xtream_epg/quality/start", "entry_id": entry.entry_id, "stream_ids": ["1"]},
                {"type": "xtream_epg/quality/stop", "entry_id": entry.entry_id},
                {"type": "xtream_epg/lineup", "entry_id": entry.entry_id},
                {"type": "xtream_epg/lineup/password", "entry_id": entry.entry_id},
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


async def test_partial_lists_keep_playlist(hass: HomeAssistant, aioclient_mock) -> None:
    """Der Anbieter schickt nur einen Bruchteil der Sender bzw. Filme: gespeicherten Stand behalten, auch in der Ablage."""
    from custom_components.xtream_epg.lineup_manager import _read, _write
    from custom_components.xtream_epg.xtream import XtreamError

    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    coord.channels = [dict(coord.channels[0], id=i) for i in range(300)]
    with pytest.raises(XtreamError, match="nur 1 statt 300"):
        await coord._fetch_channels(progress=False)
    assert len(coord.channels) == 300 and coord._snapshot()["shrink"]["live"]["since"]
    lu = coord.lineup
    lu.cfg.update(movies=True, series=False)
    await hass.async_add_executor_job(_write, lu.vod_path, {"vod": [{"stream_id": i} for i in range(300)]})
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, json=[{"stream_id": 1}])
    await lu._fetch_provider()
    assert len((await hass.async_add_executor_job(_read, lu.vod_path))["vod"]) == 300
    assert any("nur 1 statt 300" in x for x in lu.vod_failed)


async def test_empty_channel_list_keeps_playlist(hass: HomeAssistant, aioclient_mock) -> None:
    """Der Anbieter antwortet bei Stoerungen mit [] - das darf die gespeicherten Sender nicht loeschen."""
    from custom_components.xtream_epg.xtream import XtreamError

    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    assert len(coord.channels) == 1 and len(coord.categories) == 1
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, json=[])
    with pytest.raises(XtreamError):
        await coord._fetch_channels(progress=False)
    assert len(coord.channels) == 1 and len(coord.categories) == 1


@pytest.mark.parametrize("source", ["options", "reconfigure"])
async def test_provider_proxy_can_be_removed(hass: HomeAssistant, aioclient_mock, source) -> None:
    """HA schickt geleerte Textfelder gar nicht mit - ein Vorgabewert im Formular setzte den alten Proxy wieder ein."""
    proxy = "http://192.168.1.10:8888"
    entry = await _setup(hass, aioclient_mock)
    with patch("custom_components.xtream_epg.coordinator.XtreamEpgCoordinator.async_start"):
        hass.config_entries.async_update_entry(entry, options={**OPTIONS, "provider_proxy": proxy})
        await hass.async_block_till_done(wait_background_tasks=True)
        if source == "options":
            flow = await hass.config_entries.options.async_init(entry.entry_id)
            res = await hass.config_entries.options.async_configure(flow["flow_id"], {})
            assert res["type"] is FlowResultType.CREATE_ENTRY
        else:
            flow = await entry.start_reconfigure_flow(hass)
            res = await hass.config_entries.flow.async_configure(
                flow["flow_id"], {"server": SERVER, "username": "user"})
            assert res["type"] is FlowResultType.ABORT and res["reason"] == "reconfigure_successful"
        await hass.async_block_till_done(wait_background_tasks=True)
    assert not entry.options["provider_proxy"]


# ---------- Bildqualitaet ----------
async def test_quality_check_via_websocket(hass: HomeAssistant, aioclient_mock, hass_ws_client) -> None:
    entry = await _setup(hass, aioclient_mock)
    ws = await hass_ws_client(hass)
    measured = {"w": 1920, "h": 1080, "fps": 50.0, "codec": "h264", "q": "FHD"}
    with (patch("custom_components.xtream_epg.quality_check.shutil.which", return_value="ffprobe"),
          patch("custom_components.xtream_epg.quality_check.measure", return_value=measured)):
        await ws.send_json_auto_id({"type": "xtream_epg/quality/start", "entry_id": entry.entry_id, "stream_ids": ["1", "999"]})
        assert (await ws.receive_json())["success"]
        await hass.async_block_till_done(wait_background_tasks=True)
    await ws.send_json_auto_id({"type": "xtream_epg/quality", "entry_id": entry.entry_id})
    result = (await ws.receive_json())["result"]
    assert result["rev"] == 1 and list(result["results"]) == ["1"]
    assert result["results"]["1"]["verdict"] == "higher" and result["results"]["1"]["suggest"] == "DE: Das Erste FHD"
    state = _coord(hass, entry).quality.state
    assert state["running"] is False and state["error"] is None and state["total"] == 1

    assert await hass.config_entries.async_reload(entry.entry_id)  # Ergebnisse ueberleben einen Neustart
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _coord(hass, entry).quality.results["1"]["q"] == "FHD"


async def test_quality_check_does_not_steal_connection(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, json={"user_info": {"auth": 1, "active_cons": "1", "max_connections": "1"}})
    quality = _coord(hass, entry).quality
    with (patch("custom_components.xtream_epg.quality_check.shutil.which", return_value="ffprobe"),
          patch("custom_components.xtream_epg.quality_check.measure") as measure):
        quality.start(["1"])
        await hass.async_block_till_done(wait_background_tasks=True)
    assert not measure.called and "belegt" in quality.state["error"] and not quality.state["running"]


async def test_quality_check_yields_to_playback(hass: HomeAssistant, aioclient_mock) -> None:
    """Startet waehrend einer Messung die Wiedergabe, bricht die Messung ab und laeuft erst danach weiter."""
    import asyncio

    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    calls, cancelled = [], []

    async def slow(*_args):
        calls.append(1)
        try:
            await asyncio.sleep(60 if len(calls) == 1 else 0)
        except asyncio.CancelledError:
            cancelled.append(1)
            raise
        return {"w": 1920, "h": 1080, "fps": 50.0, "codec": "h264", "q": "FHD"}

    with (patch("custom_components.xtream_epg.quality_check.shutil.which", return_value="ffprobe"),
          patch("custom_components.xtream_epg.quality_check.PLAY_POLL", 0.01),
          patch("custom_components.xtream_epg.quality_check.measure", slow)):
        coord.quality.start(["1"])
        while not calls:
            await asyncio.sleep(0.01)
        stream = coord.lineup.streams.start("Das Erste", "TS")
        while not cancelled:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        assert "Pausiert" in coord.quality.state["current"] and len(calls) == 1
        coord.lineup.streams.finish(stream)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 2 and coord.quality.results["1"]["q"] == "FHD"


# ---------- Kuratierte Playlist (Xtream-Zugang ueber Home Assistant) ----------
VOD_CATS = [{"category_id": "50", "category_name": "DE| NETFLIX"}, {"category_id": "51", "category_name": "FR| FILMS"}]
VOD = [{"stream_id": 900, "name": "DE - THE BATMAN - 2022", "category_id": "50", "container_extension": "mkv"},
       {"stream_id": 901, "name": "FR: Film", "category_id": "51"}]
SERIES_CATS = [{"category_id": "60", "category_name": "DE| NETFLIX SERIEN"}]
SERIES = [{"series_id": 700, "name": "DE: DARK", "category_id": "60"}]


async def _setup_lineup(hass, aioclient_mock, hass_ws_client):
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()  # spezielle Abfragen vor der allgemeinen Anmeldung registrieren
    for action, data in (("get_vod_categories", VOD_CATS), ("get_vod_streams", VOD),
                         ("get_series_categories", SERIES_CATS), ("get_series", SERIES)):
        aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": action}, json=data)
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_series_info",
                                    "series_id": "700"}, json={"episodes": {"1": [{"id": "7001"}]}})
    _mock_provider(aioclient_mock)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "xtream_epg/lineup/config", "entry_id": entry.entry_id,
                                "enabled": True, "countries": ["de"]})
    res = await ws.receive_json()
    assert res["success"]
    await hass.async_block_till_done(wait_background_tasks=True)  # neuer EPG-Lauf + Playlist
    await ws.send_json_auto_id({"type": "xtream_epg/lineup", "entry_id": entry.entry_id})
    return entry, (await ws.receive_json())["result"]


async def test_lineup_serves_xtream_api(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_client_no_auth) -> None:
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    user, pw = info["username"], info["password"]
    assert info["counts"] == {"live": 1, "versions": 0, "vod": 1, "series": 1}
    assert info["preview"]["groups"][0]["label"] == "DE | Top-Sender"
    client = await hass_client_no_auth()
    q = f"username={user}&password={pw}"

    resp = await client.get(f"/player_api.php?{q}")
    assert resp.status == 200 and resp.headers["Access-Control-Allow-Origin"] == "*"
    body = await resp.json()
    assert body["user_info"]["auth"] == 1 and body["server_info"]["url"]

    cats = await (await client.get(f"/player_api.php?{q}&action=get_live_categories")).json()
    assert [c["category_name"] for c in cats] == ["DE | Top-Sender"]
    live = await (await client.get(f"/player_api.php?{q}&action=get_live_streams")).json()
    assert live[0]["name"] == "Das Erste" and live[0]["epg_channel_id"] == "das.erste.de"
    assert "src" not in live[0]  # Anbieter-IDs bleiben intern

    # Weiterleitung zum Anbieter nur mit ausgeschalteter Durchleitung (Standard seit 2.3.1: Streams ueber Home
    # Assistant - das Durchreichen pruefen tests/test_stream_proxy.py)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "xtream_epg/lineup/config", "entry_id": entry.entry_id, "proxy": False})
    assert (await ws.receive_json())["success"]
    await hass.async_block_till_done(wait_background_tasks=True)
    resp = await client.get(f"/live/{user}/{pw}/{live[0]['stream_id']}.m3u8", allow_redirects=False)
    assert resp.status == 302 and resp.headers["Location"] == f"{SERVER}/live/user/secret/1.m3u8"

    vod = await (await client.get(f"/player_api.php?{q}&action=get_vod_streams")).json()
    assert [(m["name"], m["stream_id"]) for m in vod] == [("The Batman (2022)", 900)]
    resp = await client.get(f"/movie/{user}/{pw}/900.mkv", allow_redirects=False)
    assert resp.headers["Location"] == f"{SERVER}/movie/user/secret/900.mkv"
    assert (await client.get(f"/movie/{user}/{pw}/901.mkv", allow_redirects=False)).status == 404  # nicht ausgewaehlt
    series = await (await client.get(f"/player_api.php?{q}&action=get_series_info&series_id=700")).json()
    assert series["episodes"]["1"][0]["id"] == "7001"

    epg = await client.get(f"/xmltv.php?{q}")
    assert epg.status == 200 and "das.erste.de" in await epg.text()
    m3u = await (await client.get(f"/get.php?{q}&type=m3u_plus&output=ts")).text()
    assert m3u.startswith("#EXTM3U") and f"/live/{user}/{pw}/" in m3u and "The Batman (2022)" in m3u

    # falsches Passwort: kein Zugang, kein Stream
    assert (await client.get(f"/player_api.php?username={user}&password=falsch")).status == 401
    assert (await client.get(f"/live/{user}/falsch/1.ts", allow_redirects=False)).status == 401


async def test_lineup_password_rotation_and_disable(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_client_no_auth) -> None:
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "xtream_epg/lineup/password", "entry_id": entry.entry_id})
    new = (await ws.receive_json())["result"]["password"]
    assert new != info["password"]
    client = await hass_client_no_auth()
    assert (await client.get(f"/player_api.php?username={info['username']}&password={info['password']}")).status == 401
    assert (await client.get(f"/player_api.php?username={info['username']}&password={new}")).status == 200

    await ws.send_json_auto_id({"type": "xtream_epg/lineup/config", "entry_id": entry.entry_id, "enabled": False})
    assert (await ws.receive_json())["success"]
    assert (await client.get(f"/player_api.php?username={info['username']}&password={new}")).status == 401


async def test_lineup_edits_apply(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_client_no_auth) -> None:
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    key = info["preview"]["groups"][0]["channels"][0]["key"]
    ws = await hass_ws_client(hass)
    for op, k, value in (("rename", key, "ARD"), ("move", key, "DE | Meine Sender")):
        await ws.send_json_auto_id({"type": "xtream_epg/lineup/edit", "entry_id": entry.entry_id, "op": op, "key": k, "value": value})
        assert (await ws.receive_json())["success"]
    lineup = _coord(hass, entry).lineup
    await lineup.async_rebuild()
    client = await hass_client_no_auth()
    q = f"username={info['username']}&password={info['password']}"
    live = await (await client.get(f"/player_api.php?{q}&action=get_live_streams")).json()
    cats = await (await client.get(f"/player_api.php?{q}&action=get_live_categories")).json()
    assert live[0]["name"] == "ARD" and cats[0]["category_name"] == "DE | Meine Sender"
    assert live[0]["stream_id"] == 1  # stabile ID bleibt nach Umbenennen und Verschieben
    epg = await (await client.get(f"/xmltv.php?{q}")).text()
    assert "<display-name>ARD</display-name>" in epg  # Playlist-EPG traegt den Namen aus der Playlist


async def test_lineup_playlist_epg_logos_and_short_epg(hass: HomeAssistant, aioclient_mock, hass_ws_client,
                                                       hass_client_no_auth) -> None:
    """Eigenes EPG nur fuer die Playlist, Kurz-EPG aus Home Assistant, quadratische Logos, neue Einstellungen."""
    import base64

    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    lu = _coord(hass, entry).lineup
    assert info["catalog"] and "Musik" in info["genres"] and info["config"]["vod_langs"] == ["DE", "EN"]
    client = await hass_client_no_auth()
    q = f"username={info['username']}&password={info['password']}"

    epg = await (await client.get(f"/xmltv.php?{q}")).text()
    assert epg.count("<channel ") == 1 and "Xtream IPTV Hub (Playlist)" in epg
    live = await (await client.get(f"/player_api.php?{q}&action=get_live_streams")).json()
    sid = live[0]["stream_id"]
    short = await (await client.get(f"/player_api.php?{q}&action=get_short_epg&stream_id={sid}&limit=2")).json()
    titles = [base64.b64decode(x["title"]).decode() for x in short["epg_listings"]]
    assert len(titles) == 2 and all(t.startswith("Sendung") for t in titles)  # lokal, nicht vom Anbieter
    table = await (await client.get(f"/player_api.php?{q}&action=get_simple_data_table&stream_id={sid}")).json()
    assert sum(x["now_playing"] for x in table["epg_listings"]) == 1

    # ohne Logo-Quellen (kein Netz im Test): Kuerzel-Logo, von Home Assistant ausgeliefert
    icon = live[0]["stream_icon"]
    assert "/xtream_epg_logo/" in icon and icon.endswith(".png")
    resp = await client.get("/xtream_epg_logo/" + icon.rsplit("/", 1)[1])
    assert resp.status == 200 and resp.headers["Content-Type"] == "image/png"
    assert (await resp.read())[:8] == b"\x89PNG\r\n\x1a\n"
    # Pfad mit "../": abgelehnt - je nach aiohttp-Version schon vom Webserver (400) oder von der Integration (404)
    assert (await client.get("/xtream_epg_logo/..%2F..%2Fsecrets.yaml")).status in (400, 404)
    assert (await client.get("/xtream_epg_logo/" + "0" * 24 + ".png")).status == 404

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "xtream_epg/lineup/config", "entry_id": entry.entry_id,
                                "vod_langs": ["EN"], "favorites": ["soccer/esp.1", "unbekannt"],
                                "drop_genres": ["Musik", "Quatsch"], "logo_style": "transparent"})
    cfg = (await ws.receive_json())["result"]["config"]
    assert cfg["vod_langs"] == ["EN"] and cfg["favorites"] == ["soccer/esp.1"] and cfg["drop_genres"] == ["Musik"]
    assert cfg["logo_style"] == "transparent"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert lu.vod_ids == set()  # nur noch englische Filme - im Test gibt es keine


async def test_lineup_measure_tags_measured_quality(hass: HomeAssistant, aioclient_mock, hass_ws_client,
                                                    hass_client_no_auth) -> None:
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    coord = _coord(hass, entry)
    lineup = coord.lineup
    assert {k: info["measure"][k] for k in ("total", "done", "failed", "todo")} == {"total": 1, "done": 0, "failed": 0,
                                                                                  "todo": 1}
    src = lineup.measure_todo()
    assert len(src) == 1
    started = []
    with patch.object(coord.quality, "start", side_effect=lambda ids, limit: started.append((ids, limit))):
        ws = await hass_ws_client(hass)
        await ws.send_json_auto_id({"type": "xtream_epg/lineup/measure", "entry_id": entry.entry_id})
        msg = await ws.receive_json()
    assert msg["success"] and msg["result"] == {"queued": 1} and started[0][0] == src
    coord.quality.results[src[0]] = {"q": "FHD", "w": 1920, "h": 1080}
    await lineup.async_rebuild()
    assert lineup.measure_todo() == [] and lineup.measure_status()["done"] == 1
    client = await hass_client_no_auth()
    q = f"username={info['username']}&password={info['password']}"
    live = await (await client.get(f"/player_api.php?{q}&action=get_live_streams")).json()
    assert live[0]["name"] == "Das Erste FHD"


async def test_lineup_updates_when_epg_fails(hass: HomeAssistant, aioclient_mock, hass_ws_client) -> None:
    """Senderliste frisch geladen, EPG gescheitert: die Playlist bekommt den neuen Sender trotzdem."""
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    assert info["counts"]["live"] == 1
    coord = _coord(hass, entry)
    aioclient_mock.clear_requests()
    for action, data in (("get_vod_categories", VOD_CATS), ("get_vod_streams", VOD),
                         ("get_series_categories", SERIES_CATS), ("get_series", SERIES),
                         ("get_live_streams", [*STREAMS, {"stream_id": 2, "name": "DE: ZDF HD", "category_id": "1"}])):
        aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": action}, json=data)
    aioclient_mock.get(API, params={"username": "user", "password": "secret", "action": "get_live_categories"}, json=CATS)
    aioclient_mock.get(API, params={"username": "user", "password": "secret"}, json={"user_info": {"auth": 1}})
    aioclient_mock.get(XMLTV, text=_xmltv())
    with patch("custom_components.xtream_epg.coordinator.run_build", side_effect=OSError("Platte voll")):
        await coord.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not coord.last_update_success
    assert sorted(s["name"] for s in coord.lineup.live_by_id.values()) == ["Das Erste", "ZDF"]


async def test_system_info_and_sensors(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_client_no_auth) -> None:
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    coord = _coord(hass, entry)
    client = await hass_client_no_auth()
    resp = await client.get(f"/player_api.php?username={info['username']}&password={info['password']}")
    assert resp.status == 200
    await hass.async_block_till_done()
    system = coord.status()["system"]
    assert system["storage"]["total"] > 0 and system["storage"]["playlist"] > 0
    pl = system["playlist"]
    assert pl["live"] == 1 and pl["vod"] == 1 and pl["series"] == 1 and pl["groups"] == 1
    assert pl["access"]["count"] == 1 and pl["access"]["last"]
    states = {s.entity_id: s for s in hass.states.async_all("sensor")}
    channels = next(s for e, s in states.items() if "playlist" in e)
    assert channels.state == "1"
    access = next(s for e, s in states.items() if "player" in e or "abruf" in e)
    assert access.state not in ("unknown", "unavailable")
    resp = await client.get("/player_api.php?username=x&password=y")
    assert resp.status == 401 and coord.lineup.access["count"] == 1  # Fehlversuche zaehlen nicht als Abruf


async def test_m3u_rejects_line_injection(hass: HomeAssistant, aioclient_mock, hass_ws_client, hass_client_no_auth) -> None:
    """Sender- und Filmnamen vom Anbieter duerfen keine eigenen Zeilen (Stream-Adressen) in die M3U schmuggeln."""
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    lu = _coord(hass, entry).lineup
    lu.data["live"]["streams"][0]["name"] = "Das Erste\nhttp://evil.example/x.ts"
    lu.data["vod"]["items"][0]["name"] = "Film\r\n#EXTINF:-1,boese"
    lu.data["vod"]["items"][0]["container_extension"] = "mp4\nhttp://evil.example/y"
    client = await hass_client_no_auth()
    resp = await client.get(f"/get.php?username={info['username']}&password={info['password']}&type=m3u_plus")
    body = await resp.text()
    lines = body.splitlines()
    assert not any(line.startswith("http://evil") for line in lines)
    assert sum(line.startswith("#EXTINF") for line in lines) == 2  # 1 Sender + 1 Film, nichts eingeschleust
    assert all(line.startswith(("#EXT", "http://127.0.0.1", "http://localhost")) or line.startswith("http") for line in lines)
    assert "/movie/" in body and body.count(".mp4") == 1


# ---------- 2.10: Umstellung, Downloads, gepackte Listen, Zuordnung je Land ----------
async def test_new_match_rules_rebuild_after_update(hass: HomeAssistant, aioclient_mock) -> None:
    """Nach einem Update mit neuen Zuordnungsregeln startet sofort ein Lauf - auch wenn das EPG noch frisch ist."""
    entry = await _setup(hass, aioclient_mock)
    calls = aioclient_mock.call_count
    with patch("custom_components.xtream_epg.coordinator.MATCH_RULES", 99), \
            patch("custom_components.xtream_epg.engine.MATCH_RULES", 99):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count > calls
        assert _coord(hass, entry).data["match_rules"] == 99
        calls = aioclient_mock.call_count  # danach gilt wieder das normale Intervall
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count == calls


async def test_truncated_download_is_retried_once(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    aioclient_mock.clear_requests()
    _mock_provider(aioclient_mock)
    from custom_components.xtream_epg.net import InvalidDownload
    real, seen = coord._download, []

    async def flaky(*args):
        seen.append(1)
        if len(seen) == 1:
            raise InvalidDownload("Datei abgeschnitten")
        return await real(*args)

    with patch.object(coord, "_download", flaky), patch("custom_components.xtream_epg.coordinator.RETRY_DELAYS", (0, 0)):
        await coord.async_refresh()
    assert len(seen) == 2 and coord.data["sources"][0]["status"] == "ok"


async def test_one_bad_source_does_not_disturb_parallel_downloads(hass: HomeAssistant, aioclient_mock) -> None:
    urls = [f"http://quelle{i}.example/epg.xml" for i in range(6)]
    for i, url in enumerate(urls):
        aioclient_mock.get(url, **({"status": 404} if i == 2 else {"text": _xmltv()}))
    _mock_provider(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options={**OPTIONS, OPT_SOURCES: "\n".join(urls)},
                            unique_id=f"{SERVER}|user", title="t")
    entry.add_to_hass(hass)
    with patch("custom_components.xtream_epg.coordinator.RETRY_DELAYS", (0, 0)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    data = _coord(hass, entry).data
    assert [s["status"] for s in data["sources"]].count("failed") == 1 and data["with_epg"] == 1
    shown = [s["name"] for s in data["sources"]]  # Reihenfolge = Prioritaet, nicht Reihenfolge des Eintreffens
    assert [n for n in shown if "quelle" in n] == sorted(n for n in shown if "quelle" in n)


async def test_override_service_per_country(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    coord = _coord(hass, entry)
    base = {"entry_id": entry.entry_id, "provider_key": "SPORT1 HD"}
    await hass.services.async_call(DOMAIN, "set_override", {**base, "source_channel_id": "Sport1.at", "country": "AT"},
                                   blocking=True)
    assert coord.overrides == {"sport1@at": "Sport1.at"}
    await hass.services.async_call(DOMAIN, "clear_override", {**base, "country": "at"}, blocking=True)
    assert coord.overrides == {}
    await hass.services.async_call(DOMAIN, "set_override", {**base, "source_channel_id": "Sport1.de"}, blocking=True)
    assert coord.overrides["sport1"] == "Sport1.de"  # ohne Land wie bisher


async def test_large_lists_are_gzipped_only_when_accepted(hass: HomeAssistant, aioclient_mock, hass_ws_client,
                                                          hass_client_no_auth) -> None:
    _entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    client = await hass_client_no_auth()
    params = {"username": info["username"], "password": info["password"], "action": "get_live_streams"}
    with patch("custom_components.xtream_epg.xtream_server.GZIP_MIN", 1):
        plain = await client.get("/player_api.php", params=params, headers={"Accept-Encoding": "identity"})
        off = await client.get("/player_api.php", params=params, headers={"Accept-Encoding": "gzip;q=0"})
        packed = await client.get("/player_api.php", params=params, headers={"Accept-Encoding": "gzip, deflate"})
    assert "Content-Encoding" not in plain.headers and "Content-Encoding" not in off.headers
    assert packed.headers["Content-Encoding"] == "gzip" and packed.headers["Vary"] == "Accept-Encoding"
    assert await packed.json() == await plain.json() == await off.json()


# ---------- 2.11.1: Standbild des Anbieters ----------
async def test_still_picture_source_moves_to_the_end(hass: HomeAssistant, aioclient_mock, hass_ws_client) -> None:
    entry, _ = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    coord = _coord(hass, entry)
    stream = {"src": [1, 2, 3]}
    assert coord.lineup.sources(stream) == [1, 2, 3]
    coord.lineup.note_placeholder("1")
    assert coord.lineup.sources(stream) == [2, 3, 1]
    assert "Standbild" in coord.quality.all_results()["1"]["err"]
    await coord.lineup.async_rebuild()
    assert coord.lineup.live_by_id  # bleibt in der Playlist, auch wenn es die einzige Quelle ist


# ---------- Ausfaelle beim Anbieter ----------
def _provider_answers(aioclient_mock, login, lists: int) -> None:
    aioclient_mock.clear_requests()
    q = {"username": "user", "password": "secret"}
    aioclient_mock.get(API, params={**q, "action": "get_live_streams"}, status=lists)
    aioclient_mock.get(API, params={**q, "action": "get_live_categories"}, status=lists)
    aioclient_mock.get(API, params=q, **login)
    aioclient_mock.get(XMLTV, text=_xmltv())


@pytest.mark.parametrize("login", [{"json": {"user_info": {"auth": 1}}}, {"status": 403}, {"status": 500}])
async def test_temporary_403_keeps_running_with_saved_channels(hass: HomeAssistant, aioclient_mock, login) -> None:
    """403 auf die Senderliste (VPN-Adresse gesperrt): kein Login-Fehler - sonst plant HA nie wieder einen Lauf."""
    coord = _coord(hass, await _setup(hass, aioclient_mock))
    _provider_answers(aioclient_mock, login, 403)
    await coord.async_refresh()
    assert coord.last_update_success and coord.data["with_epg"] == 1
    assert not hass.config_entries.flow.async_progress()
    assert coord._unsub_refresh is not None  # noqa: SLF001 - naechster Lauf geplant


async def test_rejected_login_asks_and_recovers_by_itself(hass: HomeAssistant, aioclient_mock) -> None:
    coord = _coord(hass, await _setup(hass, aioclient_mock))
    _provider_answers(aioclient_mock, {"json": {"user_info": {"auth": 0}}}, 403)
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert not coord.last_update_success
    assert [f["context"]["source"] for f in hass.config_entries.flow.async_progress()] == ["reauth"]
    aioclient_mock.clear_requests()  # Abo verlaengert: der geplante Versuch laeuft ohne Zutun
    _mock_provider(aioclient_mock)
    async_fire_time_changed(hass, dt_util.utcnow() + coord.update_interval + timedelta(minutes=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coord.last_update_success and not hass.config_entries.flow.async_progress()


async def test_failed_run_is_retried_early(hass: HomeAssistant, aioclient_mock) -> None:
    coord = _coord(hass, await _setup(hass, aioclient_mock))
    aioclient_mock.clear_requests()
    aioclient_mock.get(API, status=500)
    coord.channels = []
    await coord.async_refresh()
    assert not coord.last_update_success
    aioclient_mock.clear_requests()
    _mock_provider(aioclient_mock)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))  # nicht erst nach 12 Stunden
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coord.last_update_success and coord._unsub_retry is None  # noqa: SLF001


async def test_letter_logo_is_replaced_once_the_real_one_loads(hass: HomeAssistant, aioclient_mock) -> None:
    lu = _coord(hass, await _setup(hass, aioclient_mock)).lineup
    old = (dt_util.utcnow() - timedelta(days=4)).isoformat()
    entry = {"c": ["https://logos.example/a.png"], "s": "tile", "n": "RTL", "f": "kuerzel.png", "m": True, "t": old}
    lu.logo_map = {"a": entry, "b": {**entry, "t": dt_util.utcnow().isoformat()}, "c": {**entry, "c": []},
                   "d": {**entry, "m": False}}
    assert [k for k, _ in lu._logo_todo()] == ["a"]  # noqa: SLF001 - frisch versucht, ohne Adresse oder fertig: nicht
    with patch.object(lu, "_get", return_value=b"x"), \
            patch("custom_components.xtream_epg.lineup_manager.logos.render", return_value=b"png"), \
            patch("custom_components.xtream_epg.lineup_manager._write_bytes"):
        name = await lu._fetch_logo(entry)  # noqa: SLF001
    assert name != "kuerzel.png" and "m" not in entry


async def test_lineup_versions_per_quality(hass: HomeAssistant, aioclient_mock, hass_ws_client,
                                           hass_client_no_auth) -> None:
    """Mehrere Versionen je Sender in der Player-Liste, gezaehlt wird der Sender einmal; Einstellung im Panel."""
    entry, info = await _setup_lineup(hass, aioclient_mock, hass_ws_client)
    coord = _coord(hass, entry)
    first = next(c for c in coord.channels if str(c["id"]) == "1")
    coord.channels = [*coord.channels, *({**first, "id": i, "name": n} for i, n in (
        (91, "DE: DAS ERSTE 4K"), (92, "DE: DAS ERSTE FHD"), (93, "DE: DAS ERSTE FHD"), (94, "DE: DAS ERSTE FHD")))]
    await coord.lineup.async_rebuild()
    client, ws = await hass_client_no_auth(), await hass_ws_client(hass)
    q = f"username={info['username']}&password={info['password']}"

    async def names() -> list[str]:
        res = await (await client.get(f"/player_api.php?{q}&action=get_live_streams")).json()
        assert {s["epg_channel_id"] for s in res} == {"das.erste.de"} and len({s["stream_id"] for s in res}) == len(res)
        return [s["name"] for s in res]

    before = await names()
    assert before[:3] == ["Das Erste 4K", "Das Erste FHD", "Das Erste FHD (2)"] and len(before) == 4
    summary, panel = coord.lineup.summary(), coord.lineup.panel()
    assert (summary["live"], summary["versions"], summary["with_epg"]) == (1, 3, 1)
    assert panel["counts"]["live"] == 1 and len(panel["preview"]["groups"][0]["channels"][0]["vers"]) == 4
    assert coord.lineup.measure_status()["total"] == 4 == len(coord.lineup.measure_todo())
    assert "weitere Versionen" in coord.lineup.debug_text()
    for value, count in ((0, 1), (1, 3)):
        await ws.send_json_auto_id({"type": "xtream_epg/lineup/config", "entry_id": entry.entry_id, "versions": value})
        assert (await ws.receive_json())["success"]
        await coord.lineup.async_rebuild()
        assert len(await names()) == count
