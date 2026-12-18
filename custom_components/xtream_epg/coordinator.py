"""Coordinator: Playlist laden, Quellen herunterladen, EPG bauen."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from datetime import timedelta
from functools import partial
from typing import Any
from urllib.parse import urlparse

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PASSWORD, CONF_SERVER, CONF_TOKEN, CONF_USERNAME, DEFAULT_DAYS_AHEAD, DEFAULT_DAYS_PAST,
    DEFAULT_FUZZY, DEFAULT_FUZZY_THRESHOLD, DEFAULT_INTERVAL_HOURS, DEFAULT_SOURCES,
    DEFAULT_USE_PROVIDER_EPG, DOMAIN, HTTP_HEADERS, OPT_DAYS_AHEAD, OPT_DAYS_PAST, OPT_FUZZY,
    OPT_FUZZY_THRESHOLD, OPT_INTERVAL_HOURS, OPT_SOURCES, OPT_USE_PROVIDER_EPG, SIGNAL_STATUS,
)
from .engine import run_build
from .matcher import normalize
from .net import ResponseTooLarge, get_safe
from .util import describe_error, redact_url
from .xtream import XtreamAuthError, XtreamClient, XtreamError

_LOGGER = logging.getLogger(__name__)
MAX_DOWNLOAD_BYTES = 1024**3  # 1 GiB pro Quelle
# Anteil der Phasen am Gesamtfortschritt (Prozent von/bis)
STAGES = {
    "playlist": (0, 5), "download": (5, 45), "index": (45, 55),
    "match": (55, 60), "build": (60, 97), "compress": (97, 100),
}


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
        self.client = XtreamClient(
            self._session, entry.data[CONF_SERVER], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self.channels: list[dict[str, Any]] = []
        self.categories: list[list[str]] = []  # [[category_id, name], ...] in Anbieter-Reihenfolge
        self.overrides: dict[str, str] = {}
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

    # ---------- Persistenz ----------
    async def async_load(self) -> None:
        await self.hass.async_add_executor_job(_make_dirs, self.cache_dir, self.local_dir)
        stored = await self._store.async_load() or {}
        self.channels = stored.get("channels", [])
        self.categories = stored.get("categories", [])
        self.overrides = stored.get("overrides", {})
        self.data = stored.get("stats") or {}

    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {"channels": self.channels, "categories": self.categories,
                     "overrides": self.overrides, "stats": self.data}, 5
        )

    def set_override(self, provider_key: str, source_channel_id: str) -> None:
        for k in {provider_key.strip().lower(), normalize(provider_key)}:
            if k:
                self.overrides[k] = source_channel_id.strip()
        self._save()

    def clear_override(self, provider_key: str) -> None:
        for k in {provider_key.strip().lower(), normalize(provider_key)}:
            self.overrides.pop(k, None)
        self._save()

    def trigger_refresh(self) -> None:
        if not self._lock.locked():
            self.config_entry.async_create_background_task(self.hass, self.async_refresh(), "xtream_epg_refresh")

    # ---------- Status / Fortschritt (Panel) ----------
    @callback
    def _set_progress(self, stage: str, frac: float, detail: str = "") -> None:
        lo, hi = STAGES[stage]
        changed = self.progress.get("stage") != stage
        self.progress = {
            "running": True, "stage": stage, "detail": detail, "started": self._started,
            "percent": round(lo + (hi - lo) * max(0.0, min(1.0, frac)), 1),
        }
        now = time.monotonic()
        if changed or now - self._last_push >= 0.5:  # max. 2 Updates/s an die Oberflaeche
            self._last_push = now
            async_dispatcher_send(self.hass, self.signal)

    def _progress_threadsafe(self, stage: str, frac: float, detail: str = "") -> None:
        self.hass.loop.call_soon_threadsafe(self._set_progress, stage, frac, detail)

    def status(self) -> dict[str, Any]:
        stats = {k: v for k, v in (self.data or {}).items() if k not in ("unmatched_sample", "report_file")}
        error = None
        if not self.last_update_success and self.last_exception is not None:
            error = str(self.last_exception) or type(self.last_exception).__name__
        return {
            "entry_id": self.config_entry.entry_id,
            "title": self.config_entry.title,
            "progress": self.progress,
            "stats": stats,
            "error": error,
            "interval_hours": float(self._opt(OPT_INTERVAL_HOURS, DEFAULT_INTERVAL_HOURS)),
            "urls": self.urls,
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

    def _source_urls(self) -> list[str]:
        urls: list[str] = []
        if self._opt(OPT_USE_PROVIDER_EPG, DEFAULT_USE_PROVIDER_EPG):
            urls.append(self.client.xmltv_url)
        for line in str(self._opt(OPT_SOURCES, DEFAULT_SOURCES)).splitlines():
            line = line.strip()
            if line and not line.startswith("#") and line not in urls:
                urls.append(line)
        return urls

    def _local_path(self, path: str) -> str | None:
        """Lokale Quellen nur aus /config/xtream_epg/local/ (kein Lesen beliebiger Dateien, Symlinks aufgeloest)."""
        base = os.path.realpath(self.local_dir)
        real = os.path.realpath(path)
        if real.startswith(base + os.sep) and os.path.isfile(real) and self.hass.config.is_allowed_path(real):
            return real
        return None

    async def _fetch_source(
        self, url: str, credentialed: bool, keep: set[str], name: str, pos: int, count: int,
    ) -> tuple[str | None, str, str | None]:
        """Quelle laden -> (Pfad oder None, Status ok/cached/failed, Fehlertext)."""
        label = redact_url(url)
        self._set_progress("download", pos / count, name)
        if url.startswith("/"):
            local = await self.hass.async_add_executor_job(self._local_path, url)
            if local is None:
                _LOGGER.warning("Lokale Quelle nicht erlaubt/gefunden (nur %s): %s", self.local_dir, url)
                return None, "failed", f"Datei nicht gefunden oder nicht erlaubt (nur {self.local_dir})"
            return local, "ok", None
        digest = hashlib.sha256(url.encode()).hexdigest()[:16]
        dest = os.path.join(self.cache_dir, f"{self.config_entry.entry_id}_{digest}.dat")
        keep.add(dest)
        tmp = dest + ".part"
        try:
            # credentialed=True (Provider-URL mit Passwort): Redirects nur auf denselben Host
            resp = await get_safe(
                self._session, url, same_host_only=credentialed, headers=HTTP_HEADERS,
                timeout=aiohttp.ClientTimeout(total=1800, sock_read=120),
            )
            async with resp:
                resp.raise_for_status()
                length = resp.content_length or 0
                fh = await self.hass.async_add_executor_job(open, tmp, "wb")
                size = 0
                try:
                    async for chunk in resp.content.iter_chunked(512 * 1024):
                        size += len(chunk)
                        if size > MAX_DOWNLOAD_BYTES:
                            raise ResponseTooLarge("Quelle ueberschreitet 1 GiB")
                        await self.hass.async_add_executor_job(fh.write, chunk)
                        mb = size / 1048576
                        if length:
                            self._set_progress("download", (pos + min(size / length, 1.0)) / count,
                                               f"{name} – {mb:.1f} / {length / 1048576:.1f} MB")
                        else:
                            self._set_progress("download", pos / count, f"{name} – {mb:.1f} MB")
                finally:
                    await self.hass.async_add_executor_job(fh.close)
            await self.hass.async_add_executor_job(os.replace, tmp, dest)
            return dest, "ok", None
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            error = describe_error(err)
            _LOGGER.warning("Download fehlgeschlagen (%s): %s", label, error)
            await self.hass.async_add_executor_job(_silent_remove, tmp)
            if await self.hass.async_add_executor_job(os.path.isfile, dest):
                _LOGGER.info("Nutze zwischengespeicherte Version von %s", label)
                return dest, "cached", error
            return None, "failed", error

    async def _async_update_data(self) -> dict[str, Any]:
        async with self._lock:
            self._started = dt_util.utcnow().isoformat()
            try:
                return await self._build()
            finally:
                self.progress = {"running": False}
                # erst nach dem Coordinator-Bookkeeping (last_update_success/last_exception) melden
                self.hass.loop.call_soon(async_dispatcher_send, self.hass, self.signal)

    async def _build(self) -> dict[str, Any]:
        t0 = time.monotonic()
        self._set_progress("playlist", 0, "Kanalliste vom Anbieter laden")
        try:
            raw = await self.client.live_streams()
        except XtreamAuthError as err:
            raise ConfigEntryAuthFailed from err
        except XtreamError as err:
            if not self.channels:
                raise UpdateFailed(f"Playlist nicht abrufbar: {describe_error(err)}") from None
            _LOGGER.warning("Playlist nicht abrufbar (%s) - nutze gespeicherte Kanalliste", describe_error(err))
        else:
            self.channels = [
                {"id": s.get("stream_id"), "name": s.get("name") or "",
                 "epg": s.get("epg_channel_id") or "", "icon": s.get("stream_icon") or "",
                 "cat": str(s.get("category_id") or "")}
                for s in raw if isinstance(s, dict)
            ]
            self._set_progress("playlist", 0.6, "Kategorien laden")
            try:
                cats = await self.client.live_categories()
            except XtreamError as err:
                _LOGGER.warning("Kategorien nicht abrufbar (%s)", describe_error(err))
            else:
                self.categories = [
                    [str(c.get("category_id") or ""), str(c.get("category_name") or "")]
                    for c in cats if isinstance(c, dict)
                ]

        sources: list[dict[str, Any]] = []
        statuses: list[dict[str, Any]] = []
        keep: set[str] = set()
        urls = self._source_urls()
        for i, url in enumerate(urls):
            provider = url == self.client.xmltv_url
            name = _source_name(url, provider)
            path, state, error = await self._fetch_source(url, provider, keep, name, i, len(urls))
            info = {
                "order": i, "name": name, "source": redact_url(url), "status": state, "error": error,
                "kind": "provider" if provider else ("local" if url.startswith("/") else "url"),
            }
            statuses.append(info)
            if path:
                sources.append({**info, "path": path})
        await self.hass.async_add_executor_job(_cleanup_cache, self.cache_dir, self.config_entry.entry_id, keep)
        if not sources:
            raise UpdateFailed("Keine EPG-Quelle verfuegbar")

        opts = {
            "fuzzy": self._opt(OPT_FUZZY, DEFAULT_FUZZY),
            "fuzzy_threshold": self._opt(OPT_FUZZY_THRESHOLD, DEFAULT_FUZZY_THRESHOLD),
            "days_past": int(self._opt(OPT_DAYS_PAST, DEFAULT_DAYS_PAST)),
            "days_ahead": int(self._opt(OPT_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)),
        }
        try:
            stats = await self.hass.async_add_executor_job(partial(
                run_build, channels=self.channels, sources=sources, overrides=dict(self.overrides),
                opts=opts, out_path=self.epg_path, gz_path=self.gz_path, report_path=self.report_path,
                categories=list(self.categories), progress=self._progress_threadsafe,
            ))
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"EPG-Build fehlgeschlagen: {describe_error(err)}") from None
        built = {s["order"]: s for s in stats["sources"]}
        stats["sources"] = [
            built.get(st["order"], {**st, "channels": 0, "programmes_used": 0, "matched": 0}) for st in statuses
        ]
        stats["categories"] = len(self.categories)
        stats["duration"] = round(time.monotonic() - t0)
        stats["last_update"] = dt_util.utcnow().isoformat()
        self.data = stats
        self._save()
        _LOGGER.info("EPG fertig: %s%% Abdeckung (%s Kanaele, %s Programme)",
                     stats["coverage"], stats["unique_channels"], stats["programmes"])
        return stats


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
