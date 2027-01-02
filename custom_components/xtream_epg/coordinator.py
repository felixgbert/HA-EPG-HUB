"""Coordinator: Playlist laden, Quellen herunterladen, EPG bauen."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from datetime import timedelta
from functools import partial
from typing import Any
from urllib.parse import urlparse

import aiohttp
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PASSWORD, CONF_SERVER, CONF_TOKEN, CONF_USERNAME, DEFAULT_DAYS_AHEAD, DEFAULT_DAYS_PAST,
    DEFAULT_FUZZY, DEFAULT_FUZZY_THRESHOLD, DEFAULT_INTERVAL_HOURS, DEFAULT_SOURCES,
    DEFAULT_EVENT_EPG, DEFAULT_SPORTS, DEFAULT_USE_PROVIDER_EPG, DOMAIN, HTTP_HEADERS, OPT_DAYS_AHEAD, OPT_DAYS_PAST, OPT_FUZZY,
    OPT_FUZZY_THRESHOLD, OPT_INTERVAL_HOURS, OPT_EVENT_EPG, OPT_PROVIDER_PROXY, OPT_SOURCES, OPT_SPORTS, OPT_USE_PROVIDER_EPG, SIGNAL_STATUS,
)
from . import autosources, shrink_guard
from .engine import MATCH_RULES, run_build
from .matcher import normalize, override_key
from .net import InvalidDownload, ResponseTooLarge, check_xmltv, get_safe, is_transient
from .lineup_manager import Lineup
from .quality_check import QualityChecker
from .sports import fetch_fixtures
from .util import describe_error, is_valid_source, redact_url
from .xtream import XtreamAuthError, XtreamClient, XtreamError

_LOGGER = logging.getLogger(__name__)
MAX_DOWNLOAD_BYTES = 1024**3  # 1 GiB pro Quelle
# Anteil der Phasen am Gesamtfortschritt (Prozent von/bis)
STAGES = {
    "playlist": (0, 4), "download": (4, 34), "sports": (34, 35), "index": (35, 42), "match": (42, 47),
    "probe": (47, 70), "decide": (70, 72), "build": (72, 93), "compress": (93, 95),
    "lineup": (95, 100),  # Playlist: Filme/Serien laden, Sender zusammenstellen, Playlist-EPG schreiben
}
MAX_SOURCES = 30
MAX_URL_LEN = 2048
PROVIDER_ID = "provider"
RETRY_DELAYS = (5, 30)  # Sekunden vor dem 2. und 3. Download-Versuch (nur bei voruebergehenden Fehlern)
FAILURES_FOR_ISSUE = 3  # so viele fehlgeschlagene Laeufe in Folge -> Hinweis unter Einstellungen -> Reparaturen
STALE_TEMP_SECONDS = 3600  # verwaiste Temp-Dateien (Absturz waehrend eines Laufs) nach 1 h loeschen
# nach einem gescheiterten Lauf frueher erneut versuchen als erst nach dem ganzen Intervall (12 h); danach wieder normal
RETRY_RUNS = (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=3))
PARALLEL_DOWNLOADS = 4  # Quellen gleichzeitig laden
LIGHT_INTERVAL = timedelta(hours=1)  # stuendlicher Abgleich der Senderliste (nur Playlist, kein EPG-Lauf)


class BuildCancelled(Exception):
    """Build abgebrochen (Integration entladen/neu geladen)."""


class SourceError(ValueError):
    """Ungueltige Quelle (Text wird im Panel angezeigt)."""


def _source_name(url: str, provider: bool) -> str:
    """Kurzer, geheimnisfreier Anzeigename einer Quelle."""
    if provider:
        return "Anbieter-EPG"
    if url.startswith("/"):
        return os.path.basename(url) or url
    try:
        p = urlparse(url)
        return os.path.basename(p.path) or p.hostname or "Quelle"
    except ValueError:
        return "Quelle"


class XtreamEpgCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN}_{entry.entry_id}", config_entry=entry,
            update_interval=timedelta(hours=float(entry.options.get(OPT_INTERVAL_HOURS, DEFAULT_INTERVAL_HOURS))),
        )
        self._session = async_get_clientsession(hass)
        # Alles, was zum Anbieter geht (Anmeldung, Listen, Anbieter-EPG, Streams, Qualitaetsmessung), auf Wunsch
        # ueber einen HTTP-Proxy (z. B. VPN-Container). Fest in der Session: ohne Proxy geht nichts raus - ist
        # das VPN aus, scheitern die Abrufe, statt still ueber den Heimanschluss zu laufen.
        self.provider_proxy = str(entry.options.get(OPT_PROVIDER_PROXY) or "").strip()
        self._provider_session = async_create_clientsession(
            hass, auto_cleanup=False, proxy=self.provider_proxy) if self.provider_proxy else self._session
        self.client = XtreamClient(
            self._provider_session, entry.data[CONF_SERVER], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self.quality = QualityChecker(self)
        self.lineup = Lineup(self)
        self.channels: list[dict[str, Any]] = []
        self.categories: list[list[str]] = []  # [[category_id, name], ...] in Anbieter-Reihenfolge
        self.overrides: dict[str, str] = {}
        # Quellen in Prioritaetsreihenfolge: {"id", "url" (nicht bei provider), "enabled"}
        self.sources: list[dict[str, Any]] = []
        self.excluded_categories: set[str] = set()  # Kategorie-IDs, die nicht ins EPG sollen
        self._cancel = threading.Event()
        self._queued = False
        self.progress: dict[str, Any] = {"running": False}
        self.signal = SIGNAL_STATUS.format(entry.entry_id)
        self._last_push = 0.0
        self._started: str | None = None
        base = hass.config.path(DOMAIN)
        self.cache_dir = os.path.join(base, "cache")
        self.local_dir = os.path.join(base, "local")
        self.epg_path = os.path.join(base, f"{entry.entry_id}_epg.xml")
        self.gz_path = os.path.join(base, f"{entry.entry_id}_epg.gzdata")
        self.report_path = os.path.join(base, f"{entry.entry_id}_report.json")
        self.debug_path = os.path.join(base, f"{entry.entry_id}_debug.md")
        self._statuses: list[dict[str, Any]] = []
        self._failures = 0  # fehlgeschlagene Laeufe in Folge (fuer den Reparatur-Hinweis)
        self._fresh_channels = False  # Kanalliste in diesem Lauf frisch vom Anbieter
        self.account: dict[str, Any] = {}  # Konto beim Anbieter: Ablauf, Verbindungen (je Lauf abgefragt)
        self.storage: dict[str, int] = {}  # Speicherbedarf in Bytes je Teil
        self._unsub_start: CALLBACK_TYPE | None = None
        self._have_output = False  # EPG-Dateien beim Laden vorhanden (fuer async_start, ohne I/O im Event-Loop)
        # Live-Statistik des laufenden Builds (Panel): run = ganzer Lauf, now = aktuelle Phase
        self._run: dict[str, Any] = {}
        self._now: dict[str, Any] = {}
        self._t_run = 0.0
        self._t_stage = 0.0
        self._stage_times: dict[str, float] = {}
        self._dl: dict[int, float] = {}  # laufende Downloads: Quelle -> Anteil
        self._unsub_hourly: CALLBACK_TYPE | None = None
        self._unsub_retry: CALLBACK_TYPE | None = None  # vorgezogener neuer Versuch nach einem Fehlschlag
        self.auto: dict[str, Any] = autosources.empty_state()  # automatische EPG-Quellen (Tests, Sperren, Log)
        self.shrink: dict[str, Any] = {}  # Schutz vor Teil-Listen (shrink_guard)
        self.light: dict[str, Any] = {}  # letzter stuendlicher Abgleich der Senderliste (Debug-Report)

    @property
    def session(self) -> aiohttp.ClientSession:
        return self._session

    @property
    def provider_session(self) -> aiohttp.ClientSession:
        """Session fuer Verbindungen zum Anbieter (mit Proxy, falls eingestellt)."""
        return self._provider_session

    async def async_close(self) -> None:
        if self._provider_session is not self._session and not self._provider_session.closed:
            await self._provider_session.close()

    # ---------- Persistenz ----------
    async def async_load(self) -> None:
        await self.hass.async_add_executor_job(_make_dirs, self.cache_dir, self.local_dir)
        await self.hass.async_add_executor_job(
            _remove_stale_temp, (os.path.dirname(self.epg_path), self.cache_dir), self.config_entry.entry_id)
        stored = await self._store.async_load() or {}
        self.channels = stored.get("channels", [])
        self.categories = stored.get("categories", [])
        self.overrides = stored.get("overrides", {})
        self.sources = stored.get("sources") or self._sources_from_options()
        self.excluded_categories = set(stored.get("excluded_categories", []))
        self.auto = {**autosources.empty_state(), **(stored.get("auto") or {})}
        self.data = stored.get("stats") or {}
        self.shrink = stored.get("shrink") or {}
        self.account = stored.get("account") or {}
        await self.quality.async_load()
        await self.lineup.async_load()
        if not self.account and self.lineup.provider:  # bis zum ersten Lauf: Stand aus der Playlist
            self.account = dict(self.lineup.provider)
        await self.async_update_storage()
        self._have_output = await self.hass.async_add_executor_job(
            lambda: os.path.isfile(self.epg_path) and os.path.isfile(self.gz_path))

    def _sources_from_options(self) -> list[dict[str, Any]]:
        """Einmalige Uebernahme aus den alten Optionen (Textfeld); auskommentierte Zeilen -> deaktiviert."""
        result = [{"id": PROVIDER_ID, "enabled": bool(self._opt(OPT_USE_PROVIDER_EPG, DEFAULT_USE_PROVIDER_EPG))}]
        seen: set[str] = set()
        for line in str(self._opt(OPT_SOURCES, DEFAULT_SOURCES)).splitlines():
            line = line.strip()
            enabled = not line.startswith("#")
            url = line.lstrip("#").strip()
            if url and url not in seen and is_valid_source(url) and len(result) <= MAX_SOURCES:
                seen.add(url)
                result.append({"id": secrets.token_hex(6), "url": url, "enabled": enabled})
        return result

    def _snapshot(self) -> dict[str, Any]:
        return {"channels": self.channels, "categories": self.categories, "overrides": self.overrides,
                "account": self.account,
                "sources": self.sources, "excluded_categories": sorted(self.excluded_categories),
                "stats": self.data, "auto": self.auto, "shrink": self.shrink}

    def _save(self) -> None:
        self._store.async_delay_save(self._snapshot, 5)

    async def async_flush(self) -> None:
        """Ausstehende Aenderungen sofort schreiben (beim Entladen) - sonst liest ein Reload kurz nach einem
        Lauf den alten Stand und baut unnoetig alles neu."""
        await self._store.async_save(self._snapshot())
        await self.quality.async_flush()
        await self.lineup.async_flush()

    # ---------- Quellenverwaltung (Panel) ----------
    def _source_names(self) -> dict[str, str]:
        """Eindeutige Anzeigenamen: gleiche Dateinamen ("de.xml.gz") bekommen den Host angehaengt."""
        base = {s["id"]: _source_name(s.get("url", ""), s["id"] == PROVIDER_ID) for s in self.sources}
        counts: dict[str, int] = {}
        for n in base.values():
            counts[n] = counts.get(n, 0) + 1
        result: dict[str, str] = {}
        for s in self.sources:
            name = base[s["id"]]
            if counts[name] > 1 and s["id"] != PROVIDER_ID:
                try:
                    host = urlparse(s["url"]).hostname if not s["url"].startswith("/") else "lokal"
                except ValueError:
                    host = None
                name = f"{name} ({host or s['id'][:4]})"
            result[s["id"]] = name
        return result

    def source_list(self) -> list[dict[str, Any]]:
        """Fuer das Panel: nie die volle URL (kann Tokens enthalten), nur geschwaerzte Anzeige."""
        out = []
        names = self._source_names()
        for s in self.sources:
            if s["id"] == PROVIDER_ID:
                out.append({"id": PROVIDER_ID, "kind": "provider", "name": "Anbieter-EPG",
                            "display": redact_url(self.client.xmltv_url), "enabled": s["enabled"]})
            else:
                url = s["url"]
                out.append({"id": s["id"], "kind": "local" if url.startswith("/") else "url",
                            "name": names[s["id"]], "display": redact_url(url), "enabled": s["enabled"],
                            "auto": bool(s.get("auto")), "trial": url in self.auto["trials"]})
        return out

    async def async_add_source(self, url: str) -> None:
        url = url.strip()
        if len(url) > MAX_URL_LEN or not is_valid_source(url):
            raise SourceError("Nur http(s)-URLs oder Dateien aus /config/xtream_epg/local/ erlaubt")
        if len(self.sources) >= MAX_SOURCES:
            raise SourceError(f"Maximal {MAX_SOURCES} Quellen")
        if any(s.get("url") == url for s in self.sources):
            raise SourceError("Quelle ist bereits vorhanden")
        if url.startswith("/") and await self.hass.async_add_executor_job(self._local_path, url) is None:
            raise SourceError(f"Datei nicht gefunden - lokale Quellen nur aus {self.local_dir}/")
        self.sources.append({"id": secrets.token_hex(6), "url": url, "enabled": True})
        self._sources_changed()

    def set_sources(self, items: list[dict[str, Any]]) -> None:
        """Neue Reihenfolge/Aktivierung; fehlende IDs werden geloescht (Anbieter-EPG nur deaktivierbar)."""
        by_id = {s["id"]: s for s in self.sources}
        result, seen = [], set()
        for item in items:
            src = by_id.get(item.get("id"))
            if src is None or src["id"] in seen:
                continue
            seen.add(src["id"])
            result.append({**src, "enabled": bool(item.get("enabled", src["enabled"]))})
        if PROVIDER_ID in by_id and PROVIDER_ID not in seen:
            result.append({**by_id[PROVIDER_ID], "enabled": False})
        self.sources = result
        self._sources_changed()

    def set_excluded_categories(self, ids: list[str]) -> None:
        self.excluded_categories = {str(i) for i in ids}
        self._save()
        async_dispatcher_send(self.hass, self.signal)

    def _sources_changed(self) -> None:
        self._save()
        async_dispatcher_send(self.hass, self.signal)

    def set_override(self, provider_key: str, source_channel_id: str, country: str = "") -> None:
        """country: Land des Senders bei Zuordnung ueber den Namen - sie gilt dann nur dort ("sport1@at"). Ohne Land
        (EPG-ID als Schluessel, aeltere Aufrufer) wie bisher."""
        keys = {override_key(provider_key, country)} if country and normalize(provider_key) else \
            {provider_key.strip().lower(), normalize(provider_key)}
        for k in keys:
            if k:
                self.overrides[k] = source_channel_id.strip()
        self._save()

    def clear_override(self, provider_key: str, country: str = "") -> None:
        for k in {provider_key.strip().lower(), normalize(provider_key), override_key(provider_key, country)}:
            self.overrides.pop(k, None)
        self._save()

    def trigger_refresh(self) -> None:
        """Neuen Lauf starten - laeuft gerade einer, genau einen weiteren danach einreihen (z. B. nach
        Quellen-Aenderung waehrend des Laufs); weitere Klicks bis dahin werden zusammengefasst."""
        if self._queued:
            return
        self._queued = True  # wird zurueckgesetzt, sobald der Lauf das Lock haelt
        self.config_entry.async_create_background_task(self.hass, self.async_refresh(), "xtream_epg_refresh")

    def cancel(self) -> None:
        """Laufenden Build beim Entladen abbrechen (der Executor-Thread prueft das Flag regelmaessig)."""
        self._cancel.set()
        if self._unsub_start:
            self._unsub_start()
            self._unsub_start = None
        if self._unsub_hourly:
            self._unsub_hourly()
            self._unsub_hourly = None
        self._cancel_retry()

    @callback
    def _cancel_retry(self) -> None:
        if self._unsub_retry:
            self._unsub_retry()
            self._unsub_retry = None

    @callback
    def _schedule_retry(self, rejected: bool) -> None:
        """Neuer Versuch nach einem Fehlschlag. Abgelehnte Anmeldung: Home Assistant plant danach selbst keinen Lauf
        mehr - ohne diesen Versuch bliebe das EPG auch nach einer Verlaengerung des Abos stehen."""
        self._cancel_retry()
        interval = self.update_interval or timedelta(hours=DEFAULT_INTERVAL_HOURS)
        if rejected:
            delay = interval
        elif self._failures <= len(RETRY_RUNS) and RETRY_RUNS[self._failures - 1] < interval:
            delay = RETRY_RUNS[self._failures - 1]
        else:
            return  # der regulaere Lauf kommt frueher

        @callback
        def _again(_now: Any) -> None:
            self._unsub_retry = None
            self.trigger_refresh()

        self._unsub_retry = async_call_later(self.hass, delay, _again)

    def resume(self) -> None:
        """Entladen ist fehlgeschlagen - Coordinator bleibt aktiv."""
        self._cancel.clear()
        self._start_hourly()

    def config_signature(self) -> str:
        """Fingerabdruck aller Einstellungen, die das Ergebnis beeinflussen (nicht der URL-Token)."""
        data = self.config_entry.data
        raw = json.dumps([dict(self.config_entry.options), data.get(CONF_SERVER), data.get(CONF_USERNAME)],
                         sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    @callback
    def async_start(self) -> None:
        """Erster Lauf nach dem Laden: nicht bei jedem HA-Neustart alles neu herunterladen.
        Ist das gespeicherte EPG noch frisch und mit denselben Einstellungen gebaut, wird der Lauf erst
        faellig, wenn das Intervall abgelaeuft; sonst startet er, sobald Home Assistant hochgefahren ist."""
        last = dt_util.parse_datetime(str((self.data or {}).get("last_update") or ""))
        fresh = (
            last is not None
            and (self.data or {}).get("config_sig") == self.config_signature()
            # neue Zuordnungsregeln: gespeicherte Zuordnungen gleich neu berechnen, nicht erst nach Stunden
            and (self.data or {}).get("match_rules") == MATCH_RULES
            and self._have_output
        )
        due = 0.0
        if fresh and self.update_interval:
            due = (last + self.update_interval - dt_util.utcnow()).total_seconds()

        @callback
        def _go(_now: Any = None) -> None:
            self._unsub_start = None
            self.trigger_refresh()

        if due > 60:
            _LOGGER.debug("EPG noch aktuell - naechster Lauf in %.0f min", due / 60)
            self._unsub_start = async_call_later(self.hass, due, _go)
        else:
            @callback
            def _started(_hass: HomeAssistant) -> None:  # @callback: laeuft im Event-Loop, nicht im Executor
                _go()

            self._unsub_start = async_at_started(self.hass, _started)
        self._start_hourly()

    @callback
    def _start_hourly(self) -> None:
        if self._unsub_hourly is None:
            self._unsub_hourly = async_track_time_interval(self.hass, self._hourly_tick, LIGHT_INTERVAL)

    @callback
    def _hourly_tick(self, _now: Any = None) -> None:
        self.config_entry.async_create_background_task(self.hass, self.async_light_refresh(), "xtream_epg_hourly")

    async def async_light_refresh(self) -> None:
        """Stuendlich nur die Senderliste abgleichen und die Playlist neu bauen - kein EPG-Lauf. Neue Events
        und frisch belegte Slots erscheinen so binnen einer Stunde, beendete verschwinden; ihr EPG kommt aus dem
        aktuellen Namen. Laeuft gerade ein Lauf (oder steht einer an), entfaellt der Abgleich."""
        lu = self.lineup
        if not (lu.cfg["enabled"] and lu.cfg.get("hourly", True)) or self._lock.locked() or self._queued:
            return
        last = dt_util.parse_datetime(str((self.data or {}).get("last_update") or ""))
        if last is not None and dt_util.utcnow() - last < LIGHT_INTERVAL / 2:
            return  # der Lauf hat die Liste gerade erst geholt
        t0 = time.monotonic()
        async with self._lock:
            try:
                changed = await self._fetch_channels(progress=False)
            except XtreamError as err:  # auch Anmeldefehler: der naechste volle Lauf meldet sie richtig
                self.light = {"time": dt_util.utcnow().isoformat(timespec="seconds"),
                              "error": self._scrub(describe_error(err))}
                _LOGGER.debug("Stuendlicher Abgleich: Senderliste nicht abrufbar (%s)", describe_error(err))
                return
            if changed:
                self._save()
        await lu.async_rebuild()  # auch unveraendert: beendete Events fallen nach Zeit heraus
        self.light = {"time": dt_util.utcnow().isoformat(timespec="seconds"), "changed": changed,
                      "channels": len(self.channels), "s": round(time.monotonic() - t0, 1)}

    def light_info(self) -> str:
        info = self.light
        if not info:
            return "noch nicht"
        if info.get("error"):
            return f"{info['time']} fehlgeschlagen: {info['error']}"
        return (f"{info['time']}, {info['channels']} Kanäle, {'geändert' if info['changed'] else 'unverändert'}, "
                f"{info['s']} s")

    # ---------- Status / Fortschritt (Panel) ----------
    @callback
    def _set_progress(self, stage: str, frac: float, detail: str = "", info: dict[str, Any] | None = None) -> None:
        """Fortschritt fuer Panel/Sensor. `info`: Live-Zaehler der Phase (Schritt, gelesene Sendungen, MB ...);
        Schluessel unter "run" gelten fuer den ganzen Lauf (Kanaele, Kandidaten, geladene MB)."""
        lo, hi = STAGES.get(stage, (self.progress.get("percent", 0),) * 2)  # unbekannte Phase: nie abbrechen
        frac = max(0.0, min(1.0, frac))
        now = time.monotonic()
        prev = self.progress.get("stage") if self.progress.get("running") else None
        changed = prev != stage
        if changed:
            if prev:
                self._stage_times[prev] = round(self._stage_times.get(prev, 0.0) + now - self._t_stage, 1)
            self._t_stage = now
            self._now = {}
        if info:
            self._run.update(info.pop("run", None) or {})
            self._now.update(info)
        elapsed = now - self._t_run if self._t_run else 0.0
        percent = round(lo + (hi - lo) * frac, 1)
        self.progress = {
            "running": True, "stage": stage, "detail": detail, "started": self._started, "percent": percent,
            "elapsed": round(elapsed), "eta": self._eta(stage, frac, now, percent, elapsed),
            "stage_times": dict(self._stage_times), "run": dict(self._run), "now": dict(self._now),
        }
        if changed or now - self._last_push >= 0.5:  # max. 2 Updates/s an die Oberflaeche
            self._last_push = now
            async_dispatcher_send(self.hass, self.signal)
        if changed:
            self.async_update_listeners()  # Status-Sensor: "laeuft" + aktuelle Phase

    def _eta(self, stage: str, frac: float, now: float, percent: float, elapsed: float) -> int | None:
        """Geschaetzte Restzeit in Sekunden: aus den Phasendauern des letzten Laufs, die aktuelle Phase nach ihrem
        bisherigen Tempo. Ohne Vorlauf (erster Lauf) linear aus dem Gesamtfortschritt."""
        last = (self.data or {}).get("stage_seconds") or {}
        order = list(STAGES)
        in_stage = now - self._t_stage
        if last and stage in order:
            expected = float(last.get(stage, 0.0))
            if frac >= 0.05 and in_stage >= 3:
                expected = in_stage / frac  # tatsaechliches Tempo dieser Phase
            rest = max(expected - in_stage, 0.0)
            rest += sum(float(last.get(k, 0.0)) for k in order[order.index(stage) + 1:])
            return round(rest)
        if percent >= 5 and elapsed >= 10:
            return round(elapsed * (100 - percent) / percent)
        return None

    def _progress_threadsafe(self, stage: str, frac: float, detail: str = "", info: dict | None = None) -> None:
        if self._cancel.is_set():
            raise BuildCancelled
        self.hass.loop.call_soon_threadsafe(self._set_progress, stage, frac, detail, info)

    def status(self) -> dict[str, Any]:
        stats = {k: v for k, v in (self.data or {}).items() if k not in ("unmatched_sample", "report_file")}
        error = None
        if not self.last_update_success and self.last_exception is not None:
            error = self._scrub(str(self.last_exception) or type(self.last_exception).__name__)
        return {
            "entry_id": self.config_entry.entry_id,
            "title": self.config_entry.title,
            "progress": self.progress,
            "stats": stats,
            "error": error,
            "interval_hours": float(self._opt(OPT_INTERVAL_HOURS, DEFAULT_INTERVAL_HOURS)),
            "urls": self.urls,
            "source_config": self.source_list(),
            "excluded_categories": sorted(self.excluded_categories),
            "quality": self.quality.state,
            "lineup": self.lineup.state,
            "auto_excluded": sorted(self.lineup.auto_excluded()),
            "system": {"storage": self.storage, "account": self.account, "playlist": self.lineup.summary()},
        }

    # ---------- URLs ----------
    @property
    def urls(self) -> dict[str, str]:
        token = self.config_entry.data[CONF_TOKEN]
        result: dict[str, str] = {}
        for label, external in (("internal", False), ("external", True)):
            try:
                base = get_url(self.hass, allow_internal=not external, allow_external=external,
                               allow_cloud=False, prefer_external=external)
            except NoURLAvailableError:
                continue
            result[f"{label}_xml"] = f"{base}/api/{DOMAIN}/{token}/epg.xml"
            result[f"{label}_gz"] = f"{base}/api/{DOMAIN}/{token}/epg.xml.gz"
        return result

    # ---------- Update ----------
    def _opt(self, key: str, default: Any) -> Any:
        return self.config_entry.options.get(key, default)

    def _source_urls(self) -> list[tuple[str, str]]:
        """Aktive Quellen als (id, url) in Prioritaetsreihenfolge."""
        result: list[tuple[str, str]] = []
        for s in self.sources:
            if not s["enabled"]:
                continue
            url = self.client.xmltv_url if s["id"] == PROVIDER_ID else s["url"]
            if all(url != u for _, u in result):
                result.append((s["id"], url))
        return result

    def _local_path(self, path: str) -> str | None:
        """Lokale Quellen nur aus /config/xtream_epg/local/ (kein Lesen beliebiger Dateien, Symlinks aufgeloest)."""
        base = os.path.realpath(self.local_dir)
        real = os.path.realpath(path)
        # Kein hass.config.is_allowed_path(): der Ordner steht nicht in allowlist_external_dirs und waere sonst
        # immer gesperrt. Die Einschraenkung auf local_dir (nach realpath) ist die eigentliche Schutzmassnahme.
        if real.startswith(base + os.sep) and os.path.isfile(real):
            return real
        return None

    async def _fetch_source(
        self, url: str, credentialed: bool, keep: set[str], name: str, pos: int, count: int,
    ) -> tuple[str | None, str, str | None]:
        """Quelle laden -> (Pfad oder None, Status ok/unchanged/cached/failed, Fehlertext).

        Zuverlaessigkeit: bis zu 3 Versuche bei voruebergehenden Fehlern, bedingte Abfrage (ETag /
        Last-Modified -> unveraenderte Dateien werden nicht erneut geladen), Pruefung auf echtes XMLTV,
        bevor die zwischengespeicherte Version ersetzt wird."""
        label = redact_url(url)
        self._dl_step(pos, 0.0, count, name, {"file": name})
        if url.startswith("/"):
            local = await self.hass.async_add_executor_job(self._local_path, url)
            if local is None:
                _LOGGER.warning("Lokale Quelle nicht erlaubt/gefunden (nur %s): %s", self.local_dir, url)
                return None, "failed", f"Datei nicht gefunden oder nicht erlaubt (nur {self.local_dir})"
            return local, "ok", None
        key = str(self.config_entry.data.get(CONF_TOKEN, "")).encode()
        digest = hmac.new(key, url.encode(), hashlib.sha256).hexdigest()[:16]
        dest = os.path.join(self.cache_dir, f"{self.config_entry.entry_id}_{digest}.dat")
        meta_path = f"{dest}.meta"
        keep.update((dest, meta_path))
        have = await self.hass.async_add_executor_job(os.path.isfile, dest)
        cond: dict[str, str] = {}
        if have:
            meta = await self.hass.async_add_executor_job(_read_json, meta_path)
            if meta.get("etag"):
                cond["If-None-Match"] = str(meta["etag"])
            if meta.get("last_modified"):
                cond["If-Modified-Since"] = str(meta["last_modified"])
        last_err: BaseException | None = None
        broken = 0
        attempts = len(RETRY_DELAYS) + 1
        for attempt in range(attempts):
            if attempt:
                self._dl_step(pos, 0.0, count, f"{name} – neuer Versuch {attempt + 1}/{attempts}")
                try:
                    await self._sleep(RETRY_DELAYS[attempt - 1])
                except BuildCancelled:
                    raise UpdateFailed("EPG-Build abgebrochen") from None
            tmp = f"{dest}.{secrets.token_hex(4)}.part"
            try:
                state = await self._download(url, credentialed, dest, meta_path, tmp, cond, name, pos, count)
                return dest, state, None
            except BuildCancelled:
                await self.hass.async_add_executor_job(_silent_remove, tmp)
                raise UpdateFailed("EPG-Build abgebrochen") from None
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, InvalidDownload) as err:
                await self.hass.async_add_executor_job(_silent_remove, tmp)
                last_err = err
                broken += isinstance(err, InvalidDownload)
                # abgeschnittene Datei: ein zweiter Versuch hilft oft; bleibt sie kaputt, liegt es an der Quelle
                if not (is_transient(err) or broken == 1 and isinstance(err, InvalidDownload)) or attempt == attempts - 1:
                    break
                _LOGGER.info("Download von %s fehlgeschlagen (%s) - neuer Versuch", label, describe_error(err))
        error = describe_error(last_err) if last_err else "Unbekannter Fehler"
        _LOGGER.warning("Download fehlgeschlagen (%s): %s", label, error)
        if have:
            _LOGGER.info("Nutze zwischengespeicherte Version von %s", label)
            return dest, "cached", error
        return None, "failed", error

    @callback
    def _dl_step(self, pos: int, frac: float, count: int, detail: str, info: dict[str, Any] | None = None) -> None:
        """Fortschritt gleichzeitiger Downloads: Summe der Anteile, geht nie zurueck."""
        self._dl[pos] = max(frac, self._dl.get(pos, 0.0))
        done = sum(1 for f in self._dl.values() if f >= 1.0)
        self._set_progress("download", sum(self._dl.values()) / count, detail,
                           {**(info or {}), "step": [min(done + 1, count), count]})

    async def _sleep(self, seconds: float) -> None:
        """Warten, aber sofort abbrechen, wenn die Integration entladen wird."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._cancel.is_set():
                raise BuildCancelled
            await asyncio.sleep(min(1.0, end - time.monotonic()))

    async def _download(
        self, url: str, credentialed: bool, dest: str, meta_path: str, tmp: str, cond: dict[str, str],
        name: str, pos: int, count: int,
    ) -> str:
        """Ein Download-Versuch -> "ok" (neu geladen) oder "unchanged" (HTTP 304, Cache ist aktuell)."""
        # credentialed=True (Provider-URL mit Passwort): Redirects nur auf denselben Host
        resp = await get_safe(
            self._provider_session if credentialed else self._session, url, same_host_only=credentialed, headers={**HTTP_HEADERS, **cond},
            timeout=aiohttp.ClientTimeout(total=1800, sock_read=120),
        )
        async with resp:
            if resp.status == 304 and cond:
                await self.hass.async_add_executor_job(_touch, dest)
                return "unchanged"
            resp.raise_for_status()
            length = getattr(resp, "content_length", None) or 0
            etag, modified = resp.headers.get("ETag"), resp.headers.get("Last-Modified")
            fh = await self.hass.async_add_executor_job(open, tmp, "wb")
            size = 0
            t_file = time.monotonic()
            try:
                async for chunk in resp.content.iter_chunked(512 * 1024):
                    if self._cancel.is_set():
                        raise BuildCancelled
                    size += len(chunk)
                    if size > MAX_DOWNLOAD_BYTES:
                        raise ResponseTooLarge("Quelle ueberschreitet 1 GiB")
                    await self.hass.async_add_executor_job(fh.write, chunk)
                    mb = size / 1048576
                    secs = time.monotonic() - t_file
                    info = {"file": name, "file_bytes": size, "file_total": length,
                            "speed": round(size / secs) if secs >= 0.5 else None,
                            "run": {"downloaded": int(self._run.get("downloaded", 0)) + len(chunk)}}
                    if length:
                        self._dl_step(pos, min(size / length, 1.0), count,
                                      f"{name} – {mb:.1f} / {length / 1048576:.1f} MB", info)
                    else:
                        self._dl_step(pos, 0.0, count, f"{name} – {mb:.1f} MB", info)
            finally:
                await self.hass.async_add_executor_job(fh.close)
        await self.hass.async_add_executor_job(check_xmltv, tmp)
        await self.hass.async_add_executor_job(os.replace, tmp, dest)
        await self.hass.async_add_executor_job(
            _write_json, meta_path, {"etag": etag, "last_modified": modified} if (etag or modified) else {})
        return "ok"

    def _scrub(self, text: str | None) -> str | None:
        """Host des Anbieters aus Fehlertexten entfernen (landen im Panel und im Debug-Report)."""
        if not text:
            return text
        host = urlparse(self.client.server).hostname
        return text.replace(host, "<anbieter>") if host else text

    async def _meta(self) -> dict[str, Any]:
        from homeassistant.const import __version__ as ha_version
        from homeassistant.loader import async_get_integration
        try:
            version = str((await async_get_integration(self.hass, DOMAIN)).version)
        except Exception:  # noqa: BLE001
            version = "?"
        return {"version": version, "ha_version": ha_version}

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            self._queued = False
            self._started = dt_util.utcnow().isoformat()
            self._statuses = []
            self._run, self._now, self._stage_times = {}, {}, {}
            self._t_run = self._t_stage = time.monotonic()
            self._fresh_channels = False
            self._cancel_retry()
            try:
                result = await self._build()
            except (UpdateFailed, ConfigEntryAuthFailed) as err:
                if not self._cancel.is_set():  # Abbruch durch Reload: letzten echten Report behalten
                    await self.hass.async_add_executor_job(self._write_failure_debug, str(err) or type(err).__name__)
                    self._note_failure(str(err) or type(err).__name__, rejected=isinstance(err, ConfigEntryAuthFailed))
                    self._lineup_after_failure()
                raise
            except Exception as err:  # noqa: BLE001 - unerwarteter Fehler: trotzdem Debug-Report schreiben
                _LOGGER.exception("EPG-Lauf mit unerwartetem Fehler abgebrochen")
                if not self._cancel.is_set():
                    self._lineup_after_failure()
                msg = f"Interner Fehler: {type(err).__name__}: {describe_error(err)}"
                if not self._cancel.is_set():
                    await self.hass.async_add_executor_job(self._write_failure_debug, msg)
                    self._note_failure(msg)
                raise UpdateFailed(msg) from err
            else:
                self._failures = 0
                for flow in list(self.config_entry.async_get_active_flows(self.hass, {SOURCE_REAUTH})):
                    self.hass.config_entries.flow.async_abort(flow["flow_id"])  # Zugang geht wieder: Nachfrage erledigt
                ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
                return result
            finally:
                self.progress = {"running": False}
                # erst nach dem Coordinator-Bookkeeping (last_update_success/last_exception) melden
                self.hass.loop.call_soon(async_dispatcher_send, self.hass, self.signal)
                # Entitaeten (Status-Sensor) immer aktualisieren - HA tut das bei Fehler-auf-Fehler nicht selbst,
                # sonst bliebe der Status nach dem 2. Fehlschlag auf "laeuft" stehen
                self.hass.loop.call_soon(self.async_update_listeners)

    async def _run_lineup(self) -> None:
        """Playlist im Lauf bauen (Fehler darin brechen das EPG nicht ab - die Playlist meldet sie selbst)."""
        if not self.lineup.cfg["enabled"]:
            return
        self._set_progress("lineup", 0, "Filme und Serien laden")
        await self.lineup.async_after_build(
            progress=lambda frac, detail: self._set_progress("lineup", frac, detail))

    @callback
    def _schedule_lineup(self) -> None:
        """Filme/Serien laden und Playlist bauen, ohne das EPG aufzuhalten."""
        if self.lineup.cfg["enabled"]:
            self.config_entry.async_create_background_task(
                self.hass, self.lineup.async_after_build(), "xtream_epg_lineup")

    @callback
    def _lineup_after_failure(self) -> None:
        """EPG gescheitert, die Senderliste kam aber frisch vom Anbieter: Playlist trotzdem aktualisieren -
        neue oder entfernte Sender sollen nicht bis zum naechsten erfolgreichen Lauf warten."""
        if self._fresh_channels:
            self._save()  # neue Kanalliste auch ueber einen Neustart behalten
            self._schedule_lineup()

    @property
    def issue_id(self) -> str:
        return f"build_failed_{self.config_entry.entry_id}"

    @callback
    def _note_failure(self, error: str, rejected: bool = False) -> None:
        """Nach mehreren Fehlschlaegen in Folge einen Hinweis unter Einstellungen -> Reparaturen anlegen."""
        self._failures += 1
        self._schedule_retry(rejected)
        if self._failures >= FAILURES_FOR_ISSUE:
            ir.async_create_issue(
                self.hass, DOMAIN, self.issue_id, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                translation_key="build_failed",
                translation_placeholders={"title": self.config_entry.title, "count": str(self._failures),
                                          "error": self._scrub(error) or "?"},
            )

    def _write_failure_debug(self, error: str) -> None:
        """Auch bei einem fehlgeschlagenen Lauf einen (kurzen) Debug-Report hinterlassen."""
        lines = ["# Xtream IPTV Hub – Debug-Report (Lauf FEHLGESCHLAGEN)",
                 f"Zeit: {dt_util.utcnow().strftime('%Y-%m-%d %H:%M')} UTC", f"Fehler: {self._scrub(error)}",
                 f"Kanaele gespeichert: {len(self.channels)} · Kategorien: {len(self.categories)}", "", "## Quellen"]
        for st in self._statuses:
            lines.append(f"{st['order'] + 1}. {st['name']} [{st['kind']}] status={st['status']} "
                         f"fehler={st.get('error') or '-'} download_s={st.get('seconds')}")
        tmp = f"{self.debug_path}.{secrets.token_hex(4)}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            os.replace(tmp, self.debug_path)
        except OSError:
            _silent_remove(tmp)

    async def async_update_storage(self) -> None:
        """Speicherbedarf fuer die Uebersicht (im Executor - der Cache kann viele Dateien haben)."""
        lu = self.lineup
        files = {"epg": self.epg_path, "epg_gz": self.gz_path, "report": self.report_path, "debug": self.debug_path,
                 "playlist": lu.path, "vod": lu.vod_path, "playlist_epg": lu.epg_path,
                 "playlist_epg_gz": lu.epg_path + ".gz"}
        self.storage = await self.hass.async_add_executor_job(
            _storage, files, {"cache": self.cache_dir, "logos": lu.logo_dir})

    async def fetch_account(self, max_age: float = 0) -> None:
        """Ablaufdatum und Verbindungen - nur fuer die Anzeige, ein Fehler stoert den Lauf nicht.
        max_age: nicht erneut fragen, wenn der Stand juenger ist (Sekunden)."""
        checked = dt_util.parse_datetime(str(self.account.get("checked") or "")) if max_age else None
        if checked and dt_util.utcnow() - checked < timedelta(seconds=max_age):
            return
        try:
            info = (await self.client.authenticate()).get("user_info") or {}
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - nur Anzeige
            _LOGGER.debug("Kontodaten nicht abrufbar: %s", describe_error(err))
            return
        self.account = {k: info.get(k) for k in ("status", "exp_date", "max_connections", "active_cons",
                                                  "created_at", "is_trial")}
        self.account["checked"] = dt_util.utcnow().isoformat(timespec="seconds")

    async def _build(self) -> dict[str, Any]:
        t0 = time.monotonic()
        self._set_progress("playlist", 0, "Kanalliste vom Anbieter laden")
        await self.fetch_account()
        try:
            await self._fetch_channels()
        except XtreamError as err:
            if isinstance(err, XtreamAuthError) and await self._login_rejected(err):
                raise ConfigEntryAuthFailed("Der Anbieter lehnt die Zugangsdaten ab") from None
            if not self.channels:
                raise UpdateFailed(f"Playlist nicht abrufbar: {describe_error(err)}") from None
            _LOGGER.warning("Playlist nicht abrufbar (%s) - nutze gespeicherte Kanalliste", describe_error(err))

        # Spielplaene parallel zu den Downloads laden (beides wartet nur aufs Netz)
        fixtures_task: asyncio.Task | None = None
        if bool(self._opt(OPT_SPORTS, DEFAULT_SPORTS)):
            fixtures_task = asyncio.ensure_future(self._fetch_fixtures(
                int(self._opt(OPT_DAYS_PAST, DEFAULT_DAYS_PAST)), int(self._opt(OPT_DAYS_AHEAD, DEFAULT_DAYS_AHEAD))))
        try:
            return await self._build_with(t0, fixtures_task)
        finally:
            if fixtures_task is not None and not fixtures_task.done():
                fixtures_task.cancel()

    async def _login_rejected(self, err: XtreamAuthError) -> bool:
        """Sind wirklich die Zugangsdaten abgelehnt? Ein 403 auf die Senderliste allein (VPN-Adresse gesperrt, zu viele
        Abfragen) ist voruebergehend: dann laeuft das EPG mit der gespeicherten Senderliste weiter."""
        try:
            await self.client.authenticate()
        except XtreamAuthError as login:
            return login.definite
        except XtreamError:
            pass  # Anmeldung gerade nicht pruefbar: nicht als abgelehnt werten
        return False

    def _auto_sources(self, stats: dict[str, Any]) -> None:
        """Nach einem erfolgreichen Lauf: Testquellen bewerten, neue fuer die groessten Luecken eintragen
        (getestet im naechsten regulaeren Lauf - kein zusaetzlicher Download jetzt)."""
        try:
            self.auto, sources, changed = autosources.step(
                self.auto, self.sources, stats, dt_util.utcnow(), MAX_SOURCES, lambda: secrets.token_hex(6),
                prefer=set(self.lineup.cfg["full"]) if self.lineup.cfg["enabled"] else set())
        except Exception:  # noqa: BLE001 - die Automatik darf den Lauf nie scheitern lassen
            _LOGGER.exception("Automatische Quellen: Fehler bei der Auswertung")
            return
        if changed:
            self.sources = sources
            async_dispatcher_send(self.hass, self.signal)
            for item in self.auto["log"][-autosources.TRIALS_PER_RUN * 2:]:
                if item["time"] == self.auto["log"][-1]["time"]:
                    _LOGGER.info("Automatische EPG-Quelle %s: %s (%s)", item["action"],
                                 redact_url(item["url"]), item["why"])

    def auto_sources_text(self) -> str:
        """Abschnitt fuer den Debug-Report: was die Automatik wann und warum getan hat."""
        st = self.auto
        out = ["", "## Automatische EPG-Quellen", ""]
        names = self._source_names()
        active = [s for s in self.sources if s.get("auto")]
        out.append(f"- Aktiv: {len(active)} (davon im Test: {len(st['trials'])}) · gesperrt: {len(st['blocked'])}"
                   f" · Schwelle: mindestens {autosources.MIN_KEEP} Sender, die nur dort EPG haben")
        for s in active:
            own = next((x.get("exclusive") for x in (self.data or {}).get("sources") or []
                        if x.get("id") == s["id"]), None)
            state = "Test seit " + st["trials"][s["url"]]["since"] if s["url"] in st["trials"] else "behalten"
            out.append(f"  - {names.get(s['id'], '?')}: {state}, zuletzt {own if own is not None else '–'} "
                       f"Sender nur hieraus")
        if st["log"]:
            out.append("- Verlauf (neueste zuletzt):")
            out += [f"  - {e['time']} {e['action']}: {redact_url(e['url'])} – {e['why']}" for e in st["log"][-15:]]
        else:
            out.append("- Verlauf: noch nichts getan")
        return "\n".join(out) + "\n"

    def list_shrunk(self, key: str, before: int, count: int) -> bool:
        """Nur ein Bruchteil der bisherigen Liste? Dann bis zu 24 h den gespeicherten Stand behalten."""
        was = dict(self.shrink.get(key) or {})
        keep = shrink_guard.keep_old(self.shrink, key, shrink_guard.account_key(self.client.server, self.client.username),
                                     before, count, dt_util.utcnow().timestamp())
        if self.shrink[key] != was:
            self._save()
        return keep

    async def _fetch_channels(self, progress: bool = True) -> bool:
        """Senderliste und Kategorien vom Anbieter (XtreamError, wenn die Senderliste fehlt) -> geaendert?"""
        raw = await self.client.live_streams()
        if not raw and self.channels:  # Stoerung beim Anbieter: sonst waeren Playlist und EPG bis zum naechsten Lauf leer
            raise XtreamError("Anbieter liefert eine leere Senderliste")
        if self.list_shrunk("live", len(self.channels), len(raw)):
            raise XtreamError(f"Anbieter liefert nur {len(raw)} statt {len(self.channels)} Sender")
        channels = [
            {"id": s.get("stream_id"), "name": s.get("name") or "",
             "epg": s.get("epg_channel_id") or "", "icon": s.get("stream_icon") or "",
             "cat": str(s.get("category_id") or ""),
             "arch": _int(s.get("tv_archive")), "archd": _int(s.get("tv_archive_duration"))}
            for s in raw if isinstance(s, dict)
        ]
        changed = channels != self.channels
        self.channels = channels
        self._fresh_channels = True
        if progress:
            self._set_progress("playlist", 0.6, "Kategorien laden", {"run": {"channels": len(self.channels)}})
        try:
            cats = await self.client.live_categories()
        except XtreamError as err:
            _LOGGER.warning("Kategorien nicht abrufbar (%s)", describe_error(err))
        else:
            categories = [[str(c.get("category_id") or ""), str(c.get("category_name") or "")]
                          for c in cats if isinstance(c, dict)]
            if categories or not self.categories:  # leere Antwort: bisherige Kategorien behalten
                changed = changed or categories != self.categories
                self.categories = categories
        return changed

    async def _fetch_fixtures(self, days_past: int, days_ahead: int) -> dict | None:
        now = dt_util.utcnow()
        try:
            return await fetch_fixtures(self._session, now - timedelta(days=days_past),
                                        now + timedelta(days=days_ahead), headers=HTTP_HEADERS)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - optional, der Build laeuft auch ohne
            _LOGGER.warning("Spielpläne nicht abrufbar: %s", describe_error(err))
            return None

    async def _build_with(self, t0: float, fixtures_task: asyncio.Task | None) -> dict[str, Any]:
        sources: list[dict[str, Any]] = []
        statuses: list[dict[str, Any]] = []
        keep: set[str] = set()
        urls = self._source_urls()
        names = self._source_names()
        self._set_progress("download", 0, "", {"run": {
            "channels": len(self.channels), "categories": len(self.categories), "sources_total": len(urls),
            "sources_done": 0, "sources": []}})
        self._dl = {}
        slots = asyncio.Semaphore(PARALLEL_DOWNLOADS)

        async def load(i: int, sid: str, url: str) -> tuple[dict[str, Any], str | None]:
            provider = sid == PROVIDER_ID
            name = names.get(sid) or _source_name(url, provider)
            async with slots:
                t_dl = time.monotonic()
                path, state, error = await self._fetch_source(url, provider, keep, name, i, len(urls))
            error = self._scrub(error)
            info = {
                "order": i, "id": sid, "name": name, "status": state, "error": error,
                # Anbieter: nie den Host speichern (die Statistik steht in Sensor-Attributen fuer alle Benutzer)
                "source": "<anbieter>" if provider else redact_url(url),
                "kind": "provider" if provider else ("local" if url.startswith("/") else "url"),
                "seconds": round(time.monotonic() - t_dl, 1),
            }
            if state == "cached" and path:
                info["cache_age_h"] = await self.hass.async_add_executor_job(_age_hours, path)
            self._statuses = sorted([*self._statuses, info], key=lambda st: st["order"])
            size = await self.hass.async_add_executor_job(_file_size, path) if path else 0
            done = [*self._run.get("sources", []),
                    {"name": name, "status": state, "mb": round(size / 1048576, 1), "s": info["seconds"]}]
            self._dl_step(i, 1.0, len(urls), name, {"run": {"sources_done": len(done), "sources": done}})
            return info, path

        # mehrere Quellen zugleich - die meiste Zeit wartet jede nur auf ihren Server
        tasks = [asyncio.ensure_future(load(i, sid, url)) for i, (sid, url) in enumerate(urls)]
        try:
            results = await asyncio.gather(*tasks)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for info, path in results:
            statuses.append(info)
            if path:
                sources.append({**info, "path": path})
        await self.hass.async_add_executor_job(_cleanup_cache, self.cache_dir, self.config_entry.entry_id, keep)
        await self.lineup.async_update_excluded()  # nur Kategorien der Playlist-Laender brauchen ein EPG
        if not sources:
            raise UpdateFailed("Keine EPG-Quelle verfuegbar")

        opts = {
            "fuzzy": self._opt(OPT_FUZZY, DEFAULT_FUZZY),
            "fuzzy_threshold": self._opt(OPT_FUZZY_THRESHOLD, DEFAULT_FUZZY_THRESHOLD),
            "days_past": int(self._opt(OPT_DAYS_PAST, DEFAULT_DAYS_PAST)),
            "days_ahead": int(self._opt(OPT_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)),
            "sports": bool(self._opt(OPT_SPORTS, DEFAULT_SPORTS)),
            "event_epg": bool(self._opt(OPT_EVENT_EPG, DEFAULT_EVENT_EPG)),
            "tz": self.hass.config.time_zone,
            "country": self.hass.config.country or "",  # bevorzugtes Land bei gleichnamigen Kanaelen
        }
        fixtures = None
        if fixtures_task is not None:
            if not fixtures_task.done():
                self._set_progress("sports", 0, "Spielpläne laden")
            fixtures = await fixtures_task
        try:
            stats = await self.hass.async_add_executor_job(partial(
                run_build, channels=self.channels, sources=sources, overrides=dict(self.overrides),
                opts=opts, out_path=self.epg_path, gz_path=self.gz_path, report_path=self.report_path,
                categories=list(self.categories),
                excluded_categories=frozenset(self.excluded_categories | self.lineup.auto_excluded()),
                progress=self._progress_threadsafe, debug_path=self.debug_path, meta=await self._meta(),
                fixtures=fixtures,
                configured_urls=[s["url"] for s in self.sources if s.get("url")],
                work_dir=self.cache_dir,
            ))
        except BuildCancelled:
            raise UpdateFailed("EPG-Build abgebrochen") from None
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("EPG-Build fehlgeschlagen: %s", describe_error(err))
            raise UpdateFailed(f"EPG-Build fehlgeschlagen: {describe_error(err)}") from None
        built = {s["order"]: s for s in stats["sources"]}
        stats["sources"] = [
            built.get(st["order"], {**st, "channels": 0, "programmes_used": 0, "matched": 0}) for st in statuses
        ]
        stats["categories"] = len(self.categories)
        await self._run_lineup()  # Teil des Laufs: ein Fortschritt fuer EPG und Playlist
        stats["duration"] = round(time.monotonic() - t0)
        stats["last_update"] = dt_util.utcnow().isoformat()
        stats["config_sig"] = self.config_signature()
        times = dict(self._stage_times)
        if self.progress.get("stage"):
            cur = self.progress["stage"]
            times[cur] = round(times.get(cur, 0.0) + time.monotonic() - self._t_stage, 1)
        stats["stage_seconds"] = times
        self.data = stats
        self._auto_sources(stats)
        self._save()
        await self.async_update_storage()
        _LOGGER.info("EPG fertig: %s%% Abdeckung (%s Kanaele, %s Programme)",
                     stats["coverage"], stats["unique_channels"], stats["programmes"])
        return stats


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _storage(files: dict[str, str], dirs: dict[str, str]) -> dict[str, int]:
    sizes = {key: _file_size(path) for key, path in files.items()}
    for key, top in dirs.items():
        total = 0
        for root, _dirs, names in os.walk(top):
            total += sum(_file_size(os.path.join(root, n)) for n in names)
        sizes[key] = total
    sizes["total"] = sum(sizes.values())
    return sizes


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _make_dirs(*dirs: str) -> None:
    for d in dirs:
        os.makedirs(d, exist_ok=True)


def _cleanup_cache(cache_dir: str, prefix: str, keep: set[str]) -> None:
    """Veraltete Cache-Dateien (entfernte Quellen) loeschen."""
    try:
        for name in os.listdir(cache_dir):
            full = os.path.join(cache_dir, name)
            if name.startswith(prefix + "_") and full not in keep:
                _silent_remove(full)
    except OSError:
        pass


def _silent_remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _remove_stale_temp(folders: tuple[str, ...], prefix: str) -> None:
    """Temp-Dateien eines abgebrochenen Laufs (HA-Absturz, Stromausfall) aufraeumen - sie koennen GB gross sein."""
    cutoff = time.time() - STALE_TEMP_SECONDS
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.startswith(prefix) and name.endswith((".tmp", ".part")):
                full = os.path.join(folder, name)
                try:
                    if os.path.getmtime(full) < cutoff:
                        os.remove(full)
                except OSError:
                    pass


def _read_json(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: str, data: dict[str, Any]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except OSError:
        pass


def _touch(path: str) -> None:
    try:
        os.utime(path)
    except OSError:
        pass


def _age_hours(path: str) -> float | None:
    try:
        return round((time.time() - os.path.getmtime(path)) / 3600, 1)
    except OSError:
        return None
