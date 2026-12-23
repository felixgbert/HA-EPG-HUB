"""Sensoren: EPG-URL, Abdeckung, Programme."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.util import dt as dt_util
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import XtreamEpgCoordinator


@dataclass(frozen=True, kw_only=True)
class XtreamSensorDescription(SensorEntityDescription):
    value_fn: Callable[[XtreamEpgCoordinator], Any]
    attrs_fn: Callable[[XtreamEpgCoordinator], dict[str, Any]] | None = None
    push: bool = False  # auch zwischen den Laeufen aktualisieren (Playlist, Player-Abrufe)


def _d(c: XtreamEpgCoordinator) -> dict[str, Any]:
    return c.data or {}


def _state(c: XtreamEpgCoordinator) -> str:
    if c.progress.get("running"):
        return "running"
    if not c.last_update_success and c.last_exception is not None:
        return "error"
    return "ok" if _d(c).get("last_update") else "pending"


def _state_attrs(c: XtreamEpgCoordinator) -> dict[str, Any]:
    p = c.progress
    err = c.status().get("error") if _state(c) == "error" else None
    failed = [s.get("name") for s in _d(c).get("sources") or [] if s.get("status") in ("failed", "cached")]
    return {"stage": p.get("stage"), "percent": p.get("percent"), "elapsed_s": p.get("elapsed"),
            "eta_s": p.get("eta"), "error": err,
            "sources_with_problems": failed, "last_update": _d(c).get("last_update")}


def _pl(c: XtreamEpgCoordinator) -> dict[str, Any]:
    return c.lineup.summary()


def _ts(value: Any) -> Any:
    """Unix-Zeit (Anbieter) oder ISO-Text -> datetime."""
    if value in (None, "", "null"):
        return None
    if str(value).isdigit():
        return dt_util.utc_from_timestamp(int(value))
    return dt_util.parse_datetime(str(value))


def _mb(n: Any) -> float | None:
    return round(n / 1_000_000, 1) if isinstance(n, int) else None


SENSORS = (
    XtreamSensorDescription(
        key="status", translation_key="status", device_class=SensorDeviceClass.ENUM,
        options=["ok", "running", "error", "pending"], value_fn=_state, attrs_fn=_state_attrs,
    ),
    XtreamSensorDescription(
        key="epg_url", translation_key="epg_url", device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: dt_util.parse_datetime(_d(c).get("last_update") or ""),
        attrs_fn=lambda c: c.urls,
    ),
    XtreamSensorDescription(
        key="coverage", translation_key="coverage", native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT, value_fn=lambda c: _d(c).get("coverage"),
        attrs_fn=lambda c: {k: _d(c).get(k) for k in (
            "provider_channels", "unique_channels", "matched", "with_epg", "unmatched_count",
            "by_method", "sources", "unmatched_sample", "report_file", "last_update")},
    ),
    XtreamSensorDescription(
        key="programmes", translation_key="programmes", state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: _d(c).get("programmes"),
    ),
    XtreamSensorDescription(
        key="playlist_channels", translation_key="playlist_channels", state_class=SensorStateClass.MEASUREMENT,
        push=True, value_fn=lambda c: _pl(c).get("live"),
        attrs_fn=lambda c: {k: _pl(c).get(k) for k in ("events", "groups", "vod", "series", "with_epg", "countries",
                                                        "generated")} | {"provider_channels": len(c.channels)},
    ),
    XtreamSensorDescription(
        key="storage", translation_key="storage", device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.MEGABYTES, suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC, push=True,
        value_fn=lambda c: _mb(c.storage.get("total")),
        attrs_fn=lambda c: {f"{k}_mb": _mb(v) for k, v in c.storage.items() if k != "total"},
    ),
    XtreamSensorDescription(
        key="account_expiry", translation_key="account_expiry", device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: _ts(c.account.get("exp_date")),
        attrs_fn=lambda c: {k: c.account.get(k) for k in ("status", "max_connections", "active_cons", "checked")},
    ),
    XtreamSensorDescription(
        key="player_access", translation_key="player_access", device_class=SensorDeviceClass.TIMESTAMP, push=True,
        value_fn=lambda c: _ts((_pl(c).get("access") or {}).get("last")),
        attrs_fn=lambda c: {"requests": (_pl(c).get("access") or {}).get("count")},
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: XtreamEpgCoordinator = hass.data[DOMAIN]["coordinators"][entry.entry_id]
    async_add_entities(XtreamSensor(coordinator, d) for d in SENSORS)


class XtreamSensor(CoordinatorEntity[XtreamEpgCoordinator], SensorEntity):
    _attr_has_entity_name = True
    entity_description: XtreamSensorDescription
    # Die geheime URL (enthaelt den Token) soll nicht in der Recorder-Datenbank/History landen
    _unrecorded_attributes = frozenset({"internal_xml", "internal_gz", "external_xml", "external_gz",
                                        "sources", "unmatched_sample", "by_method", "report_file",
                                        "missing_sources", "elapsed_s", "eta_s"})

    def __init__(self, coordinator: XtreamEpgCoordinator, description: XtreamSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
                                            manufacturer="Xtream IPTV Hub")

    @property
    def available(self) -> bool:
        # Ein fehlgeschlagener Lauf macht das zuletzt gebaute EPG nicht ungueltig - es wird weiter ausgeliefert
        if self.entity_description.key == "status":
            return True
        return bool(self.coordinator.data) or super().available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.entity_description.push:
            self.async_on_remove(async_dispatcher_connect(self.hass, self.coordinator.signal, self._pushed))

    @callback
    def _pushed(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator) if fn else None
