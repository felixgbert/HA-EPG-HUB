"""Kuratierte Playlist in Home Assistant: Einstellungen speichern, Filme/Serien laden, Auswahl bauen, ausliefern."""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import re
import secrets
import time
from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

import aiohttp
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from yarl import URL

from . import lineup_epg, logos, tmdb
from .events import idle_programmes, name_programmes
from .const import DOMAIN, HTTP_HEADERS
from .lineup import _vod_brand, build_live, build_vod, country_categories, merge_old_genres
from .lineup_rules import EVENTS_PREFIX, GENRES, REGIONS, TOP, TOP_COUNT, VOD_LANG
from .net import get_safe, is_internal_host, read_limited
from .quality import RANK, STILL, claimed
from .quality_check import PAUSE
from .stream_log import StreamLog
from .sports import guess_sport, league_from_text
from .rights import COMPETITIONS, MAX_FAVORITES, NAMES, family, scan_epg
from .util import describe_error, dump_json
from .xtream import XtreamError

# Hochzaehlen, wenn sich die Regeln fuer Namen/Gruppen aendern: nach einem Update baut HA die Playlist
# dann beim Start aus den gespeicherten Listen neu, statt bis zum naechsten EPG-Lauf den alten Stand zu zeigen.
RULES_VERSION = 17

if TYPE_CHECKING:
    from .coordinator import XtreamEpgCoordinator

_LOGGER = logging.getLogger(__name__)
DEFAULTS: dict[str, Any] = {
    "enabled": False, "countries": ["de", "es", "uk", "us"], "movies": True, "series": True,
    "renames": {}, "moves": {}, "hidden": [], "group_names": {}, "group_order": [], "hidden_groups": [],
    "vod_hidden": [],
    # Laender, die komplett uebernommen werden; die uebrigen nur mit Sport und den wichtigsten Sendern
    "full": ["de", "at", "ch"],
    "vod": ["de", "at", "ch"],  # frueher: Laender, deren Filme und Serien in die Playlist kommen (siehe vod_langs)
    "vod_langs": ["DE", "EN"],  # Sprachen der Filme und Serien - eigene Auswahl, unabhaengig von den Live-Laendern
    "drop_genres": ["Musik", "Shopping", "Religion"],  # Inhalts-Gruppen, die ganz wegfallen
    "favorites": [],  # Lieblings-Wettbewerbe (rights.COMPETITIONS), bestimmen die Reihenfolge der Sportsender
    "logo_style": "tile",  # "tile": Logo auf quadratischer Kachel, "transparent": nur quadratisch freigestellt
    "logos": {},  # eigene Logo-Adressen je Sender
    "quality_tag": True,  # gemessene Qualitaet (SD/HD/FHD/4K) ans Ende des Namens
    "versions": 2,  # so viele Versionen je Bildqualitaet (4K, FHD, HD, SD) und Sender; 0 = nur die beste insgesamt
    "no_247": True,  # 24/7-Kanaele (Serien/Filme in Schleife) weglassen
    "no_replay": True,  # Wiederholungs-Kanaele ("Bundesliga Replay", "LaLiga Replay") weglassen
    "top_count": TOP_COUNT,  # so viele Sender der Rangliste kommen in "Top-Sender"
    "top_add": [], "top_del": [],  # eigene Top-Sender / aus den Top-Sendern genommen (Schluessel)
    "regions": [],  # Regionalsender nur dieser Regionen (lineup_rules.REGIONS); leer = alle
    "sport_only": [],  # Laender (nicht in "full"), die nur Sport bekommen - ohne Top-Sender-Gruppe
    "event_filter": True,  # beendete Events, leere Slots, Platzhalter und Events > 7 Tage voraus weglassen
    "proxy": True,  # Streams ueber Home Assistant durchreichen (Anbieter sieht nur HA, z. B. dessen VPN)
    "tmdb_key": "",  # eigener TMDB-Schluessel: Filme und Serien aus Sammelgruppen (4K, Bluray, allgemein) nach Dienst
    "hourly": True,  # stuendlich die Senderliste abgleichen (neue Events, umbenannte Slots), ohne EPG-Lauf
}
REMEASURE_AFTER = timedelta(days=1)  # fehlgeschlagene Messungen fruehestens dann wiederholen
MAX_NAME = 120
LOGO_INDEX_AGE = timedelta(days=7)  # Logo-Verzeichnisse so oft neu laden
LOGO_RETRY = timedelta(days=3)  # Sender ohne gefundenes Logo fruehestens dann erneut versuchen
LOGO_PARALLEL = 4
_LOGO_FILE = re.compile(r"^[0-9a-f]{24}\.png$")


def store_key(entry_id: str) -> str:
    return f"{DOMAIN}.{entry_id}.lineup"


def _read(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _write(path: str, data: Any) -> None:
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            dump_json(data, fh)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _write_bytes(path: str, data: bytes) -> None:
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _report_links(path: str) -> tuple[dict[str, str], set[str], dict[str, str], set[str], dict[str, str]]:
    """Stream-ID -> EPG-Kanal-ID, die EPG-Kanaele mit Sendungen, Stream-ID -> Name und die EPG-Kanaele mit Sendungen
    aus einer Quelle (nicht nur aus dem Event-Namen erzeugt), dazu Stream-ID -> "hd" fuer HD-Sender mit eigenem
    Programm - alles vom letzten Lauf."""
    report = _read(path) or {}
    items = [r for r in report.get("channels") or [] if isinstance(r, dict)]
    rows = {str(r.get("sid")): r.get("out") or "" for r in items}
    names = {str(r.get("sid")): r.get("name") or "" for r in items}
    has = {out for out, e in (report.get("epg") or {}).items()
           if isinstance(e, dict) and (sum((e.get("p") or {}).values()) > 0 or e.get("g"))}
    real = {out for out, e in (report.get("epg") or {}).items()
            if isinstance(e, dict) and sum((e.get("p") or {}).values()) > 0}
    return rows, has, names, real, {str(r.get("sid")): r["sep"] for r in items if r.get("sep")}


def _event_items(name: str, now: Any, tz: str) -> list[tuple]:
    """Sendungen aus dem Event-Namen; ohne Event ("NO EVENT STREAMING", beendet) ein Hinweis statt leerem EPG."""
    league, sport = league_from_text(name)
    return name_programmes(name, now, tz, sport or guess_sport(name), league) or idle_programmes(now)


def _merge_counts(*parts: dict[str, int]) -> dict[str, int]:
    """Titel je Sprache (Filme + Serien), haeufigste zuerst."""
    total: dict[str, int] = {}
    for part in parts:
        for k, n in part.items():
            total[k] = total.get(k, 0) + n
    return dict(sorted(total.items(), key=lambda kv: -kv[1]))


class Lineup:
    def __init__(self, coord: XtreamEpgCoordinator) -> None:
        self._coord = coord
        self._hass = coord.hass
        entry_id = coord.config_entry.entry_id
        self._store: Store = Store(coord.hass, 1, store_key(entry_id))
        base = coord.hass.config.path(DOMAIN)
        self.path = os.path.join(base, f"{entry_id}_lineup.json")
        self.vod_path = os.path.join(base, f"{entry_id}_vod.json")
        self.tmdb_path = os.path.join(base, f"{entry_id}_tmdb.json")
        self.tmdb_cache: dict[str, Any] = {}  # "Sprache|Titel" -> {"s": Dienst oder "", "t": Zeitpunkt}
        self._tmdb_services: dict[str, str] = {}  # frische Eintraege (Abbild fuer den Bau im Executor)
        self._tmdb_todo: list[tuple[str, ...]] = []
        self._tmdb_task: Any = None
        self._tmdb_rev = 0
        self._tmdb_pause = 0.0  # nach einem Fehler (Netz, Schluessel) erst nach einer Stunde wieder fragen
        self.tmdb_state: dict[str, Any] = {}
        self.epg_path = os.path.join(base, f"{entry_id}_playlist_epg.xml")  # nur die Playlist-Sender
        self.logo_dir = os.path.join(base, "logos")
        self.logo_index_path = os.path.join(base, "logo_index.json")
        self.logo_map_path = os.path.join(base, f"{entry_id}_logos.json")
        self.cfg: dict[str, Any] = dict(DEFAULTS)
        self.ids: dict[str, int] = {}
        self.cat_ids: dict[str, int] = {}
        self.username = ""
        self.password = ""
        self.provider: dict[str, Any] = {}  # Ablaufdatum und Verbindungen beim Anbieter (fuer user_info)
        # Abrufe durch Player: Zeitpunkt, Anzahl, letzte Adressen (zum Erkennen fremder Zugriffe)
        self.access: dict[str, Any] = {"last": None, "count": 0, "clients": {}}
        self.streams = StreamLog()  # laufende und letzte durchgereichte Streams (Debug-Report, Qualitaetspruefung)
        self.build_s: float | None = None
        self._access_pushed = -1e9
        self._summary: tuple[tuple, dict[str, Any]] | None = None  # Kennzahlen je Stand (Status kommt oft)
        self.data: dict[str, Any] = {}
        self.live_by_id: dict[int, dict[str, Any]] = {}
        self.vod_ids: set[str] = set()
        self.series_ids: set[str] = set()
        self.json_cache: dict[str, bytes] = {}
        self.gzip_cache: dict[str, tuple[bytes, bytes]] = {}  # Schluessel -> (Liste, gepackt)
        self._gzip_lock = asyncio.Lock()
        self._lock = asyncio.Lock()
        self._pending: asyncio.Task | None = None
        self.state: dict[str, Any] = {"rev": 0, "running": False, "error": None}
        self._excluded: set[str] = set()
        self._excluded_key: tuple | None = None
        self._vod_cache: tuple[tuple, tuple[dict[str, Any], dict[str, Any]]] | None = None
        self.epg_index: lineup_epg.Index = {}
        self._epg_sig: tuple | None = None
        self._counts: tuple[float | None, dict[str, dict[str, int]]] = (None, {})
        # Zuordnung aus dem letzten Lauf (Bericht ~10 MB): nur neu lesen, wenn es einen neuen Lauf gab
        self._links: tuple[float | None, tuple[dict[str, str], set[str], dict[str, str], set[str], dict[str, str]]] = \
            (None, ({}, set(), {}, set(), {}))
        # Sender-Schluessel -> {"c": Kandidaten-Adressen, "f": Datei, "t": letzter Versuch}
        self.logo_map: dict[str, dict[str, Any]] = {}
        self._logo_index: dict[str, Any] | None = None
        self._logo_task: asyncio.Task | None = None
        self._logo_again = False
        self.base_url = ""  # fuer Logo-Adressen im Playlist-EPG
        # fuer den Debug-Report
        self.vod_error: str | None = None
        self.build_error: str | None = None
        self.epg_stats: dict[str, Any] = {}
        self.event_drops: dict[str, int] = {}  # Events, die der Filter beim letzten Bau weggelassen hat
        self.logo_stats: dict[str, Any] = {}
        self.vod_failed: list[str] = []

    # ---------- Persistenz ----------
    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        cfg = stored.get("cfg") or {}
        self.cfg = {**DEFAULTS, **{k: v for k, v in cfg.items() if k in DEFAULTS}}  # ohne Reste entfernter Funktionen
        await self._hass.async_add_executor_job(_remove, self.path.replace("_lineup.json", "_audio.json"))  # aus 2.11.0
        if cfg and "vod_langs" not in cfg:  # Umstieg: bisherige Film-Laender als Sprachen, dazu Englisch
            old = [VOD_LANG.get(c, c.upper()) for c in cfg.get("countries") or [] if c in (cfg.get("vod") or [])]
            self.cfg["vod_langs"] = list(dict.fromkeys([*old, "EN"]))
        merge_old_genres(self.cfg)
        self.ids = stored.get("ids") or {}
        self.cat_ids = stored.get("cat_ids") or {}
        self.username = stored.get("username") or f"epghub-{secrets.token_hex(3)}"
        self.password = stored.get("password") or secrets.token_urlsafe(18)
        self.provider = stored.get("provider") or {}
        self.access = {"last": None, "count": 0, "clients": {}, **(stored.get("access") or {})}
        if not stored.get("password"):
            self._save()
        self.tmdb_cache = await self._hass.async_add_executor_job(_read, self.tmdb_path) or {}
        self._tmdb_snapshot()
        if self.cfg["enabled"]:
            self.logo_map = await self._hass.async_add_executor_job(_read, self.logo_map_path) or {}
            self.epg_index = await self._hass.async_add_executor_job(
                lineup_epg.read_index, self.epg_path + ".idx.json")
            data = await self._hass.async_add_executor_job(_read, self.path)
            if isinstance(data, dict):
                self._apply(data)
            await self.async_update_excluded()
            if not isinstance(data, dict) or data.get("rules") != RULES_VERSION:
                self._coord.config_entry.async_create_background_task(
                    self._hass, self.async_rebuild(), "xtream_epg_lineup_rules")

    def _snapshot(self) -> dict[str, Any]:
        # Kopien: ein Neubau im Executor ergaenzt ids/cat_ids, waehrend der Store sie serialisiert
        return {"cfg": self.cfg, "ids": dict(self.ids), "cat_ids": dict(self.cat_ids), "username": self.username,
                "password": self.password, "provider": self.provider,
                "access": {**self.access, "clients": dict(self.access["clients"])}}

    def _save(self) -> None:
        self._store.async_delay_save(self._snapshot, 2)

    async def async_flush(self) -> None:
        await self._store.async_save(self._snapshot())

    def _apply(self, data: dict[str, Any]) -> None:
        self.data = data
        self.live_by_id = {int(s["id"]): s for s in (data.get("live") or {}).get("streams", [])}
        self.vod_ids = {str(i.get("stream_id")) for i in (data.get("vod") or {}).get("items", [])}
        self.series_ids = {str(i.get("series_id")) for i in (data.get("series") or {}).get("items", [])}
        self.json_cache = {}
        self.gzip_cache = {}

    @callback
    def _push(self, **changes: Any) -> None:
        self.state = {**self.state, **changes}
        async_dispatcher_send(self._hass, self._coord.signal)

    # ---------- EPG nur fuer die gewaehlten Laender ----------
    def auto_excluded(self) -> set[str]:
        """Kategorien ohne Sender aus den gewaehlten Laendern: fuer sie wird kein EPG gesucht.
        Nur der zuletzt berechnete Stand - berechnet wird im Hintergrund (async_update_excluded)."""
        if not self.cfg["enabled"] or not self.cfg["countries"]:
            return set()
        return set(self._excluded)

    async def async_update_excluded(self) -> None:
        """Neu berechnen, wenn sich Kanalliste oder Laender geaendert haben (dauert bei 56.000 Sendern
        ein paar Sekunden - daher nicht im Event-Loop)."""
        coord = self._coord
        cfg = self.cfg
        key = (tuple(cfg["countries"]), tuple(cfg["full"]), cfg["no_247"], cfg["no_replay"])
        old = self._excluded_key
        # Listen selbst merken und mit "is" vergleichen: eine id() kann nach dem Freigeben neu vergeben werden
        if not cfg["enabled"] or old and old[0] is coord.channels and old[1] is coord.categories and old[2] == key:
            return
        channels, categories, countries = coord.channels, coord.categories, set(cfg["countries"])
        keep = await self._hass.async_add_executor_job(
            partial(country_categories, channels, categories, countries, full=set(cfg["full"]),
                    no_loop=cfg["no_247"], no_replay=cfg["no_replay"]))
        self._excluded = {str(cid) for cid, _ in categories} - keep
        self._excluded_key = (channels, categories, key)

    # ---------- Bauen ----------
    async def async_after_build(self, progress: Any = None) -> None:
        """Im Lauf nach dem EPG: Filme/Serien neu laden und die Playlist neu bauen.
        progress(Anteil, Text): Fortschritt fuer den Balken des Laufs."""
        if not self.cfg["enabled"]:
            return
        step = progress or (lambda *_: None)
        try:
            await self._fetch_provider()
            self.vod_error = None
        except Exception as err:  # noqa: BLE001 - z. B. Platte voll: mit der gespeicherten Liste weiterbauen
            self.vod_error = describe_error(err)
            _LOGGER.error("Filme/Serien nicht aktualisiert: %s", self.vod_error)
        step(0.6, "Playlist und Playlist-EPG bauen")
        await self.async_rebuild()
        step(1.0, "Logos im Hintergrund")

    async def _fetch_provider(self) -> None:
        client = self._coord.client
        await self._coord.fetch_account(max_age=1800)  # fuer user_info im Player; im Lauf gerade erst abgefragt
        if self._coord.account.get("exp_date") is not None or self._coord.account.get("max_connections") is not None:
            self.provider = {k: self._coord.account.get(k)
                             for k in ("exp_date", "max_connections", "created_at", "is_trial")}
            self._save()
        if not (self.cfg["movies"] or self.cfg["series"]):
            return
        raw = await self._hass.async_add_executor_job(_read, self.vod_path) or {}
        calls = []
        if self.cfg["movies"]:
            calls += [("vod_categories", "get_vod_categories"), ("vod", "get_vod_streams")]
        if self.cfg["series"]:
            calls += [("series_categories", "get_series_categories"), ("series", "get_series")]
        self._push(running=True, detail="Filme und Serien laden")
        failed: list[str] = []
        self.vod_failed = failed
        for key, action in calls:
            try:
                data = await client.call(action)
            except XtreamError as err:
                _LOGGER.warning("%s nicht abrufbar (%s) - nutze gespeicherte Liste", action, describe_error(err))
                failed.append(f"{action}: {describe_error(err)}")
                continue
            if isinstance(data, list) and not data and raw.get(key):
                failed.append(f"{action}: leere Antwort")  # Stoerung: gespeicherte Liste behalten
            elif isinstance(data, list) and key in ("vod", "series") \
                    and self._coord.list_shrunk(key, len(raw.get(key) or []), len(data)):
                failed.append(f"{action}: nur {len(data)} statt {len(raw[key])} Titel, gespeicherte Liste bleibt")
            elif isinstance(data, list):
                raw[key] = data
        await self._hass.async_add_executor_job(_write, self.vod_path, raw)

    def _update_base_url(self) -> None:
        """Adresse von Home Assistant fuer Logo-Links im Playlist-EPG (extern bevorzugt, sonst intern)."""
        from homeassistant.helpers.network import NoURLAvailableError, get_url

        try:
            self.base_url = get_url(self._hass, prefer_external=True, allow_cloud=False).rstrip("/")
        except NoURLAvailableError:
            self.base_url = ""

    async def async_rebuild(self) -> None:
        """Auswahl neu berechnen (nach Lauf oder Aenderung im Panel) - ohne neuen Download."""
        async with self._lock:
            self._push(running=True, detail="Playlist bauen", error=None)
            self._update_base_url()
            t0 = time.monotonic()
            try:
                data = await self._hass.async_add_executor_job(self._build)
            except Exception as err:  # noqa: BLE001 - Playlist ist optional, das EPG laeuft weiter
                _LOGGER.exception("Playlist konnte nicht gebaut werden")
                self.build_error = f"{type(err).__name__}: {describe_error(err)}"
                self._push(running=False, detail="", error=f"Playlist nicht gebaut: {type(err).__name__}")
                return
            if not self.cfg["enabled"]:  # waehrend des Bauens ausgeschaltet: nichts mehr bereitstellen
                self._push(running=False, detail="")
                return
            self._apply(data)
            self.build_error = None
            self._save()
            self.build_s = round(time.monotonic() - t0, 1)
            _LOGGER.debug("Playlist gebaut in %.1f s", self.build_s)
            self._coord.config_entry.async_create_background_task(
                self._hass, self._coord.async_update_storage(), "xtream_epg_storage")
            self._push(running=False, detail="", rev=self.state["rev"] + 1, generated=data["generated"])
            self.schedule_logos()
            self._schedule_tmdb()

    def _sport_counts(self) -> dict[str, dict[str, int]]:
        """Wettbewerbe je EPG-Kanal - nur nach einem neuen EPG neu zaehlen (nicht bei jedem Klick im Panel)."""
        if not self.cfg["favorites"]:
            return {}
        path = self._coord.epg_path
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return {}
        if self._counts[0] != mtime:
            t0 = time.monotonic()
            self._counts = (mtime, scan_epg(path, dt_util.utcnow()))
            _LOGGER.debug("Wettbewerbe im EPG gezaehlt in %.1f s", time.monotonic() - t0)
        return self._counts[1]

    def _build(self) -> dict[str, Any]:
        coord = self._coord
        try:
            r_mtime: float | None = os.path.getmtime(coord.report_path)
        except OSError:
            r_mtime = None
        if r_mtime is None or self._links[0] != r_mtime:
            self._links = (r_mtime, _report_links(coord.report_path))
        rows, has, run_names, real, separate = self._links[1]
        cfg = self.cfg  # "nicht ins EPG" im Tab Kanaele blendet keine Sender aus der Playlist aus
        live = build_live(coord.channels, coord.categories, rows=rows, epg_has=has, quality=coord.quality.results,
                          cfg=cfg, ids=self.ids, cat_ids=self.cat_ids, counts=self._sport_counts(),
                          now=dt_util.utcnow(), tz=self._hass.config.time_zone or "Europe/Berlin",
                          run_names=run_names, epg_real=real, separate=separate)
        self.event_drops = live["event_drops"]
        self._attach_logos(live)
        vod, series = self._build_vod()
        preview = {
            "countries": live["countries"],
            "groups": [{"label": g["label"], "hidden": g["hidden"], "auto": g["auto"], "channels": [
                {k: c[k] for k in ("key", "name", "auto_name", "q", "measured", "has_epg", "hidden", "moved",
                                   "ev", "logo", "top")} | {"n": len(c["src"]), "src_names": c["src_names"][:3],
                                          "vers": [{"q": v["q"], "m": v["measured"]} for v in c["versions"]]}
                for c in g["channels"]]} for g in live["groups"]],
            "vod": vod["preview"], "series": series["preview"],
            "vod_langs": _merge_counts(vod.get("available") or {}, series.get("available") or {}),
            "vod_lang_samples": {k: v for part in (series.get("samples") or {}, vod.get("samples") or {})
                                 for k, v in part.items()},
            "rights": live["rights"], "regions": live["regions"],
        }
        try:
            self._write_epg(live["streams"])
        except OSError as err:  # z. B. Platte voll: die Playlist selbst soll trotzdem aktuell werden
            _LOGGER.error("Playlist-EPG nicht geschrieben: %s", describe_error(err))
        data = {
            "generated": dt_util.utcnow().isoformat(timespec="seconds"),
            "rules": RULES_VERSION,
            "live": {"categories": live["categories"], "streams": live["streams"], "cat_cc": live["cat_cc"]},
            "vod": {"categories": vod["categories"], "items": vod["items"]},
            "series": {"categories": series["categories"], "items": series["items"]},
            "preview": preview,
        }
        _write(self.path, data)
        return data

    def _build_vod(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Filme/Serien nur neu aufbereiten, wenn sich Liste oder Einstellungen geaendert haben - Aenderungen an
        Live-Sendern im Panel lesen die (oft ueber 100 MB grosse) Liste sonst jedes Mal neu."""
        try:
            mtime = os.path.getmtime(self.vod_path)
        except OSError:
            mtime = None
        cfg = self.cfg
        langs = list(cfg["vod_langs"])
        services = self._tmdb_services if cfg["tmdb_key"] else None
        key = (mtime, tuple(langs), cfg["movies"], cfg["series"], tuple(cfg["vod_hidden"]),
               self._tmdb_rev if services is not None else -1)
        if self._vod_cache and self._vod_cache[0] == key:
            return self._vod_cache[1]
        raw = _read(self.vod_path) or {}
        hidden = set(cfg["vod_hidden"])
        empty = {"categories": [], "items": [], "preview": [], "ids": set(), "unresolved": []}
        vod = build_vod(raw.get("vod") or [], raw.get("vod_categories") or [], id_field="stream_id",
                        langs=langs, hidden_groups=hidden, cat_ids=self.cat_ids, prefix="m:", services=services) \
            if cfg["movies"] else empty
        series = build_vod(raw.get("series") or [], raw.get("series_categories") or [], id_field="series_id",
                           langs=langs, hidden_groups=hidden, cat_ids=self.cat_ids, prefix="s:",
                           services=services) \
            if cfg["series"] else empty
        # Serien zuerst (wenige, sichtbarer Effekt), dann Filme
        self._tmdb_todo = series["unresolved"] + vod["unresolved"] if services is not None else []
        self._vod_cache = (key, (vod, series))
        return vod, series

    # ---------- TMDB: Filme und Serien aus Sammelgruppen nach Streaming-Dienst ----------
    def _tmdb_snapshot(self) -> None:
        now = time.time()
        self._tmdb_services = {k: v.get("s") or "" for k, v in self.tmdb_cache.items() if tmdb.fresh(v, now)}
        self._tmdb_rev += 1

    @callback
    def _schedule_tmdb(self) -> None:
        if not self.cfg["tmdb_key"] or not self._tmdb_todo or (self._tmdb_task and not self._tmdb_task.done()) \
                or time.time() < self._tmdb_pause:
            return
        self._tmdb_task = self._coord.config_entry.async_create_background_task(
            self._hass, self._async_tmdb(), "xtream_epg_tmdb")

    async def _async_tmdb(self) -> None:
        todo, key = list(self._tmdb_todo), self.cfg["tmdb_key"]
        cache = dict(self.tmdb_cache)
        done, found, error = await tmdb.resolve(self._coord.session, key, todo, cache, _vod_brand)
        self.tmdb_state = {"time": dt_util.utcnow().isoformat(timespec="seconds"), "asked": done, "found": found,
                           "open": max(0, len(todo) - done), "error": error}
        if error:
            self._tmdb_pause = time.time() + 3600
        if not done:
            if error:
                _LOGGER.warning("TMDB: %s", error)
            return
        self.tmdb_cache = cache
        try:
            await self._hass.async_add_executor_job(_write, self.tmdb_path, cache)
        except OSError as err:
            _LOGGER.warning("TMDB-Zwischenspeicher nicht geschrieben: %s", describe_error(err))
        self._tmdb_snapshot()
        _LOGGER.info("TMDB: %d Titel abgefragt, %d einem Dienst zugeordnet", done, found)
        self.schedule_rebuild()  # neue Zuordnungen einsortieren; noch offene Titel folgen danach

    # ---------- Playlist-EPG ----------
    def _write_epg(self, streams: list[dict[str, Any]]) -> None:
        """Eigenes EPG nur fuer die Playlist-Sender: neu schreiben, wenn sich das grosse EPG, die Sender oder ihre
        Namen geaendert haben (Umbenennen im Panel), sonst nichts tun."""
        src = self._coord.epg_path
        try:
            mtime = os.path.getmtime(src)
        except OSError:
            mtime = None
        channels: dict[str, tuple[str, str, str]] = {}
        for s in streams:  # gleiche EPG-ID bei mehreren Sendern: Name des ersten
            epg = s.get("epg") or ""
            if epg and epg.lower() not in channels:
                icon = f"{self.base_url}/xtream_epg_logo/{s['logo']}" if self.base_url and s.get("logo") else ""
                channels[epg.lower()] = (epg, s["name"], icon)
        # Events ohne aktuelles EPG vom Lauf: Sendungen aus dem Namen (aendert sich stuendlich mit dem Abgleich)
        events = tuple(sorted({(s["epg"], s["raw"]) for s in streams
                               if s.get("ev") and s.get("raw") and str(s.get("epg") or "").startswith("ev.")}))
        hour = int(time.time() // 3600) if events else 0  # Events ohne Termin: Bloecke ab der vollen Stunde
        sig = (mtime, tuple(channels.values()), events, hour)
        if sig == self._epg_sig and os.path.isfile(self.epg_path):
            return
        t0 = time.monotonic()
        now, tz = dt_util.utcnow(), self._hass.config.time_zone or "Europe/Berlin"
        extra = {}
        for epg, raw in events:
            items = _event_items(raw, now, tz)
            if items:
                extra[epg] = items
        self.epg_index = lineup_epg.write(src, self.epg_path, list(channels.values()), extra)
        self._epg_sig = sig
        self.epg_stats = {"channels": len(channels), "events_named": len(extra), "with_programmes": len(self.epg_index),
                          "programmes": sum(len(v) // 4 for v in self.epg_index.values()),
                          "mb": round(os.path.getsize(self.epg_path) / 1048576, 1),
                          "written": dt_util.utcnow().isoformat(timespec="seconds")}
        _LOGGER.debug("Playlist-EPG geschrieben in %.1f s (%d Sender)", time.monotonic() - t0, len(channels))

    async def short_epg(self, stream: dict[str, Any], limit: int | None) -> list[dict[str, Any]] | None:
        """Kurz-EPG aus dem Playlist-EPG; None, wenn es fuer den Sender keins gibt (dann fragt der Server den
        Anbieter)."""
        epg = str(stream.get("epg") or "")
        flat = self.epg_index.get(epg.lower())
        if not epg or flat is None:
            return None
        tz = dt_util.get_time_zone(self._hass.config.time_zone)
        try:
            return await self._hass.async_add_executor_job(partial(
                lineup_epg.listings, self.epg_path, flat, now=time.time(), limit=limit, epg_id=epg,
                stream_id=int(stream["id"]), archive_days=int(stream.get("archd") or 0) if stream.get("arch") else 0,
                tz=tz))
        except OSError:
            return None

    # ---------- Logos ----------
    def _logo_index_data(self) -> dict[str, Any]:
        if self._logo_index is None:
            self._logo_index = _read(self.logo_index_path) or {}
        return self._logo_index

    def _attach_logos(self, live: dict[str, Any]) -> None:
        """Fertige Logos an die Sender haengen und fuer alle anderen die Kandidaten merken (der Hintergrund-Job
        holt sie danach). Eigene Logo-Adressen aus dem Panel gehen vor."""
        index = self._logo_index_data()
        own: dict[str, str] = self.cfg["logos"]
        style = self.cfg["logo_style"]
        by_key: dict[str, str] = {}
        for g in live["groups"]:
            label = g["label"].split(" | ", 1)[-1]
            for c in g["channels"]:
                if c["key"] in own:
                    cands = [own[c["key"]]]
                else:
                    fam = ""
                    if c["ev"]:  # Events wechseln taeglich den Namen: Logo des Pakets ("Events: DAZN" -> DAZN)
                        fam = label.removeprefix(EVENTS_PREFIX) if label.startswith(EVENTS_PREFIX) else family(c["text"])
                    cands = logos.candidates(index, g["cc"], c["auto_name"], c["epg"], c["icon"], event=c["ev"],
                                             family=fam)
                entry = self.logo_map.get(c["key"])
                if entry is None or entry.get("c") != cands or entry.get("s") != style:
                    entry = self.logo_map[c["key"]] = {"c": cands, "s": style, "f": None, "t": None,
                                                       "n": c["auto_name"]}
                c["logo"] = entry["f"] or ""
                by_key[c["key"]] = c["logo"]
        for s in live["streams"]:
            s["logo"] = by_key.get(s["key"], "")
        self.logo_map = {k: v for k, v in self.logo_map.items() if k in by_key}  # entfernte Sender vergessen

    def _logo_todo(self) -> list[tuple[str, dict[str, Any]]]:
        now = dt_util.utcnow()
        todo = []
        for key, entry in list(self.logo_map.items()):
            if entry.get("f") and not (entry.get("m") and entry.get("c")):
                continue  # fertig; ein Kuerzel nur, solange es gar keine Logo-Adresse gibt
            tried = dt_util.parse_datetime(str(entry.get("t") or ""))
            if tried is None or now - tried >= LOGO_RETRY:
                todo.append((key, entry))
        return todo

    @callback
    def schedule_logos(self) -> None:
        if not self.cfg["enabled"]:
            return
        if self._logo_task and not self._logo_task.done():
            self._logo_again = True
            return
        self._logo_task = self._coord.config_entry.async_create_background_task(
            self._hass, self._async_logos(), "xtream_epg_logos")

    async def _async_logos(self) -> None:
        """Fehlende Logos holen und quadratisch rendern; danach die Playlist mit den neuen Logos neu bauen."""
        try:
            if await self._refresh_logo_index():
                return  # neue Verzeichnisse: erst neu bauen (neue Kandidaten), der Bau startet diesen Job erneut
            todo = self._logo_todo()
            if not todo:
                return
            await self._hass.async_add_executor_job(partial(os.makedirs, self.logo_dir, exist_ok=True))
            sem = asyncio.Semaphore(LOGO_PARALLEL)
            done = 0

            async def one(entry: dict[str, Any]) -> None:
                nonlocal done
                async with sem:
                    before = entry.get("f")
                    entry["f"] = await self._fetch_logo(entry)
                    entry["t"] = dt_util.utcnow().isoformat(timespec="seconds")
                    done += bool(entry["f"]) and entry["f"] != before  # Kuerzel unveraendert: kein neuer Bau

            await asyncio.gather(*(one(e) for _, e in todo))
            await self._hass.async_add_executor_job(_write, self.logo_map_path, dict(self.logo_map))
            _LOGGER.debug("Logos: %d von %d fertig", done, len(todo))
            self.logo_stats = {"last_run": dt_util.utcnow().isoformat(timespec="seconds"), "tried": len(todo),
                               "done": done}
            if done:
                self.schedule_rebuild()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - Logos sind Zierde, die Playlist laeuft ohne
            _LOGGER.warning("Logos nicht aktualisiert: %s", describe_error(err))
            self.logo_stats = {**self.logo_stats, "error": describe_error(err)}
        finally:
            if self._logo_again:
                self._logo_again = False
                self._hass.loop.call_soon(self.schedule_logos)

    async def _get(self, url: str, limit: int, timeout: float) -> bytes | None:
        """Oeffentliche Adresse laden (nie ins Heimnetz), hoechstens `limit` Bytes; None bei jedem Fehler."""
        try:
            if is_internal_host(URL(url).host):
                return None
            resp = await get_safe(self._coord.session, url, same_host_only=False, headers=HTTP_HEADERS,
                                  timeout=aiohttp.ClientTimeout(total=timeout))
            async with resp:
                if resp.status != 200:
                    return None
                return await read_limited(resp, limit)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - Netz, Groesse, Weiterleitung: naechster Kandidat
            _LOGGER.debug("%s nicht ladbar: %s", url, describe_error(err))
            return None

    async def _refresh_logo_index(self) -> bool:
        """Verzeichnisse von tv-logos und iptv-org einmal pro Woche laden (zusammen ca. 8 MB, gespeichert ~5 MB).
        -> True, wenn es einen neuen Stand gibt."""
        def age() -> float | None:
            try:
                return time.time() - os.path.getmtime(self.logo_index_path)
            except OSError:
                return None
        old = await self._hass.async_add_executor_job(age)
        if old is not None and old < LOGO_INDEX_AGE.total_seconds():
            return False
        tree, chans, rows = await asyncio.gather(
            self._get(logos.TREE_URL, 30 << 20, 90), self._get(logos.IPTV_CHANNELS, 30 << 20, 90),
            self._get(logos.IPTV_LOGOS, 30 << 20, 90))
        if not tree and not rows:
            return False

        def build() -> dict[str, Any]:
            try:
                tree_data = json.loads(tree) if tree else None
            except ValueError:
                tree_data = None
            index = logos.build_index(tree_data, chans.decode("utf-8", "replace") if chans else "",
                                      rows.decode("utf-8", "replace") if rows else "")
            _write(self.logo_index_path, index)
            return index
        self._logo_index = await self._hass.async_add_executor_job(build)
        self.schedule_rebuild()
        return True

    async def _fetch_logo(self, entry: dict[str, Any]) -> str | None:
        """Erste ladbare Kandidaten-Adresse rendern; ohne jeden Treffer ein Kuerzel-Logo."""
        style = entry.get("s") or "tile"
        entry.pop("m", None)
        for url in entry.get("c") or []:
            name = logos.file_name(url, style)
            path = os.path.join(self.logo_dir, name)
            if await self._hass.async_add_executor_job(os.path.isfile, path):
                return name  # schon fuer einen anderen Sender gerendert (gleiches Logo)
            data = await self._get(url, logos.MAX_LOGO_BYTES, 20)
            if not data:
                continue
            try:
                png = await self._hass.async_add_executor_job(logos.render, data, style)
            except ValueError as err:
                _LOGGER.debug("Logo %s nicht nutzbar: %s", url, err)
                continue
            await self._hass.async_add_executor_job(_write_bytes, path, png)
            return name
        label = str(entry.get("n") or "TV")
        entry["m"] = True  # Kuerzel statt Logo (fuer den Debug-Report)
        name = logos.file_name("mono:" + label, style)
        path = os.path.join(self.logo_dir, name)
        if not await self._hass.async_add_executor_job(os.path.isfile, path):
            png = await self._hass.async_add_executor_job(logos.monogram, label, style)
            await self._hass.async_add_executor_job(_write_bytes, path, png)
        return name

    def logo_file(self, name: str) -> str | None:
        """Pfad eines fertigen Logos (nur Namen, wie dieser Job sie vergibt)."""
        return os.path.join(self.logo_dir, name) if _LOGO_FILE.match(name) else None

    @callback
    def schedule_rebuild(self) -> None:
        """Mehrere Aenderungen kurz hintereinander (Klicks im Panel) ergeben nur einen Neubau."""
        if self._pending and not self._pending.done():
            self._pending.cancel()

        async def later() -> None:
            await asyncio.sleep(1.0)
            # nur das Warten ist abbrechbar: ein laufender Bau im Executor liesse sich nicht stoppen, und ein
            # zweiter wuerde parallel dieselben ids vergeben
            await asyncio.shield(self.async_rebuild())

        self._pending = self._coord.config_entry.async_create_background_task(
            self._hass, later(), "xtream_epg_lineup")

    # ---------- Panel ----------
    def panel(self, preview: bool = True) -> dict[str, Any]:
        """preview=False: ohne Sender-Vorschau (mehrere MB) - fuer Antworten auf Einstellungen."""
        cfg = {k: v for k, v in self.cfg.items() if k != "tmdb_key"} | {"tmdb_set": bool(self.cfg["tmdb_key"])}
        tmdb_info = {**tmdb.cache_stats(self.tmdb_cache), "todo": len(self._tmdb_todo), **self.tmdb_state}
        return {"config": cfg, "tmdb": tmdb_info, "state": self.state, "username": self.username, "password": self.password,
                **({"preview": self.data.get("preview") or {}} if preview else {}),
                "generated": self.data.get("generated"),
                "counts": {"live": sum(not s.get("ver") for s in self.live_by_id.values()),
                           "versions": sum(bool(s.get("ver")) for s in self.live_by_id.values()), "vod": len(self.vod_ids), "series": len(self.series_ids)},
                "measure": self.measure_status(), "top_countries": sorted(TOP), "genres": list(GENRES),
                "catalog": [{"key": k, "name": n, "sport": sp} for k, n, _, sp in COMPETITIONS],
                "logo_styles": list(logos.STYLES),
                "regions": {cc: [{"key": k, "name": n} for k, n, _ in rules] for cc, rules in REGIONS.items()}}

    def sources(self, stream: dict[str, Any]) -> list[Any]:
        """Quellen eines Senders in Abspiel-Reihenfolge: solche, die zuletzt nur ein Standbild zeigten, ans Ende."""
        res = self._coord.quality.results
        return sorted(dict.fromkeys(stream["src"]), key=lambda s: (res.get(str(s)) or {}).get("err") == STILL)

    @callback
    def note_placeholder(self, sid: str) -> None:
        _LOGGER.info("Quelle %s zeigt nur ein Standbild - Ersatzquelle wird genommen", sid)
        self._coord.quality.mark_still(sid)

    # ---------- Bildqualitaet der Playlist ----------
    def _fixed(self, groups: set[str] | None = None) -> list[dict[str, Any]]:
        """Feste Sender (keine Events - die sind meist nur zur Sendezeit online), wahlweise nur dieser Gruppen."""
        live = self.data.get("live") or {}
        if groups is not None:
            cats = {c["category_id"] for c in live.get("categories", []) if c["category_name"] in groups}
        return [s for s in live.get("streams", []) if s.get("src") and not s.get("ev")
                and (groups is None or str(s["cat"]) in cats)]

    def _due(self, sid: str, now: Any) -> bool:
        """Noch nie gemessen, oder Fehlschlag laenger als einen Tag her."""
        r = self._coord.quality.results.get(sid)
        if not r:
            return True
        if r.get("q"):
            return False
        ts = dt_util.parse_datetime(str(r.get("ts") or ""))
        return not ts or now - ts >= REMEASURE_AFTER

    def measure_todo(self, groups: set[str] | None = None) -> list[str]:
        """Was sich zu messen lohnt: die beste Quelle jedes festen Senders; eine Ersatzquelle nur, wenn die
        beste nicht laeuft oder die Ersatzquelle laut Name mehr verspricht, als die beste gemessen liefert."""
        results, now = self._coord.quality.results, dt_util.utcnow()
        names = {str(c.get("id")): str(c.get("name") or "") for c in self._coord.channels}
        best, more = [], []
        for s in self._fixed(groups):
            src = [str(i) for i in s["src"]]
            if self._due(src[0], now):
                best.append(src[0])
                continue
            if s.get("ver"):  # faellt sie aus, rueckt beim naechsten Bau die naechste Quelle nach
                continue
            r = results.get(src[0]) or {}
            have = RANK.get(r.get("q") or "", -1)
            for alt in src[1:]:
                promise = claimed(names.get(alt, ""))
                if self._due(alt, now) and (have < 0 or (promise and RANK[promise] > have)):
                    more.append(alt)
                    break  # eine Ersatzquelle je Sender; ist sie besser, wird sie die beste
        return list(dict.fromkeys(best + more))

    def measure_status(self) -> dict[str, Any]:
        results = self._coord.quality.results
        best = [str(s["src"][0]) for s in self._fixed()]
        todo = len(self.measure_todo())
        times = [r["s"] for r in results.values() if isinstance(r.get("s"), (int, float))]
        per = (sum(times) / len(times) if times else 4.0) + PAUSE
        return {"total": len(best), "done": sum(bool((results.get(i) or {}).get("q")) for i in best),
                "failed": sum("err" in (results.get(i) or {}) for i in best), "todo": todo,
                "eta_min": round(todo * per / 60)}

    @callback
    def set_config(self, changes: dict[str, Any]) -> None:
        def snap() -> tuple:
            c = self.cfg
            return (c["enabled"], list(c["countries"]), c["movies"], c["series"], list(c["full"]), c["quality_tag"],
                    list(c["vod"]), c["no_247"], list(c["vod_langs"]), list(c["drop_genres"]), list(c["favorites"]),
                    c["logo_style"], c["no_replay"], c["top_count"], list(c["regions"]), c["event_filter"],
                    list(c["sport_only"]), c["versions"])
        old = snap()
        for key in ("enabled", "movies", "series", "quality_tag", "no_247", "no_replay", "event_filter", "hourly", "proxy"):
            if key in changes:
                self.cfg[key] = bool(changes[key])
        for key in ("countries", "full", "vod", "sport_only"):
            if key in changes:
                self.cfg[key] = [str(c).lower() for c in dict.fromkeys(changes[key])][:30]
        if "vod_langs" in changes:
            self.cfg["vod_langs"] = [str(c).upper() for c in dict.fromkeys(changes["vod_langs"])][:80]
        if "drop_genres" in changes:
            self.cfg["drop_genres"] = [g for g in dict.fromkeys(changes["drop_genres"]) if g in GENRES]
        if "favorites" in changes:
            self.cfg["favorites"] = [f for f in dict.fromkeys(changes["favorites"]) if f in NAMES][:MAX_FAVORITES]
        if "top_count" in changes:
            self.cfg["top_count"] = max(5, min(300, int(changes["top_count"])))
        if "versions" in changes:
            self.cfg["versions"] = max(0, min(3, int(changes["versions"])))
        if "regions" in changes:
            known = {"none"} | {k for rules in REGIONS.values() for k, _, _ in rules}  # "none": keine Region
            self.cfg["regions"] = [r for r in dict.fromkeys(changes["regions"]) if r in known]
        if "tmdb_key" in changes:
            new_key = str(changes["tmdb_key"] or "").strip()
            if new_key != self.cfg["tmdb_key"]:
                self.cfg["tmdb_key"] = new_key
                self.tmdb_state = {}
                self._tmdb_pause = 0.0
                self._vod_cache = None
                self.schedule_rebuild()  # baut neu und fragt danach TMDB
        if changes.get("logo_style") in logos.STYLES:
            self.cfg["logo_style"] = changes["logo_style"]
        self._save()
        new = snap()
        if new == old:
            return
        if new[:4] == old[:4]:
            # Umfang, 24/7 oder Replays: andere Kategorien brauchen ein EPG
            if new[4] != old[4] or new[7] != old[7] or new[12] != old[12]:
                self._coord.trigger_refresh()  # baut danach auch die Playlist
            else:  # Filme je Land, Namenszusatz: neu zusammenstellen, nichts laden
                self.schedule_rebuild()
            return
        if not self.cfg["enabled"]:
            self._apply({})
            self._vod_cache = None
            self._push()
            if self._excluded:  # EPG lief nur fuer die Playlist-Laender: wieder fuer alle bauen
                self._excluded, self._excluded_key = set(), None
                self._coord.trigger_refresh()
        elif new[:2] != old[:2]:
            self._coord.trigger_refresh()  # anderes EPG noetig (andere Kategorien); baut danach die Playlist
        else:
            self._coord.config_entry.async_create_background_task(
                self._hass, self.async_after_build(), "xtream_epg_lineup_vod")

    @callback
    def edit(self, op: str, key: str, value: Any) -> None:
        cfg = self.cfg
        text = str(value or "").strip()[:MAX_NAME]

        def toggle(name: str) -> None:
            items = set(cfg[name])
            items.add(key) if value else items.discard(key)
            cfg[name] = sorted(items)

        if op == "rename":
            cfg["renames"] = {k: v for k, v in cfg["renames"].items() if k != key} | ({key: text} if text else {})
        elif op == "move":
            cfg["moves"] = {k: v for k, v in cfg["moves"].items() if k != key} | ({key: text} if text else {})
        elif op == "hide":
            toggle("hidden")
        elif op == "hide_group":
            toggle("hidden_groups")
        elif op == "hide_vod":
            toggle("vod_hidden")
        elif op == "group_name":
            # key ist der angezeigte Name: der automatische oder ein frueher vergebener
            origin = next((k for k, v in cfg["group_names"].items() if v == key), key)
            names = {k: v for k, v in cfg["group_names"].items() if k != origin and k != key}
            if text and text != origin:
                names[origin] = text
            new = text or origin
            if new != key:  # Verschiebungen, Reihenfolge und Ausblenden folgen dem neuen Namen
                cfg["moves"] = {k: (new if v == key else v) for k, v in cfg["moves"].items()}
                cfg["group_order"] = [new if g == key else g for g in cfg["group_order"]]
                cfg["hidden_groups"] = sorted({new if g == key else g for g in cfg["hidden_groups"]})
            cfg["group_names"] = names
        elif op == "group_order":
            cfg["group_order"] = [str(v)[:MAX_NAME] for v in (value or [])][:2000]
        elif op == "top":  # in die Top-Sender aufnehmen (True) oder herausnehmen (False)
            add, rm = set(cfg["top_add"]), set(cfg["top_del"])
            if value:
                add.add(key)
                rm.discard(key)
            else:
                add.discard(key)
                rm.add(key)
            cfg["top_add"], cfg["top_del"] = sorted(add)[:2000], sorted(rm)[:2000]
        elif op == "logo":  # eigene Logo-Adresse, leer = automatisch
            raw = str(value or "").strip()[:300]
            url = raw if raw.lower().startswith(("http://", "https://")) else ""
            cfg["logos"] = {k: v for k, v in cfg["logos"].items() if k != key} | ({key: url} if url else {})
        elif op == "reset":
            for name in ("renames", "moves", "hidden", "group_names", "group_order", "hidden_groups", "vod_hidden",
                         "logos", "top_add", "top_del"):
                cfg[name] = type(DEFAULTS[name])()
        else:
            raise ValueError(op)
        self._save()
        self.schedule_rebuild()

    @callback
    def note_access(self, ip: str) -> None:
        """Ein Player hat die Playlist abgerufen (nur nach erfolgreicher Anmeldung)."""
        now = dt_util.utcnow().isoformat(timespec="seconds")
        clients = self.access["clients"]
        clients.pop(ip, None)
        clients[ip] = now
        while len(clients) > 10:
            clients.pop(next(iter(clients)))
        self.access.update(last=now, count=self.access["count"] + 1)
        self._store.async_delay_save(self._snapshot, 60)
        mono = time.monotonic()
        if mono - self._access_pushed > 60:  # Panel und Sensor hoechstens einmal pro Minute benachrichtigen
            self._access_pushed = mono
            async_dispatcher_send(self._hass, self._coord.signal)

    def summary(self) -> dict[str, Any]:
        """Kennzahlen fuer die Uebersicht."""
        if not self.cfg["enabled"]:
            return {"enabled": False}
        key = (id(self.data), self._coord.quality.state.get("rev"), self.access["count"], self.build_s)
        if self._summary is None or self._summary[0] != key:
            self._summary = (key, self._make_summary())
        return self._summary[1]

    def _make_summary(self) -> dict[str, Any]:
        live = self.data.get("live") or {}
        every = live.get("streams", [])
        streams = [s for s in every if not s.get("ver")]  # Sender zaehlen, nicht ihre weiteren Versionen
        cats = {str(c["category_id"]): c["category_name"] for c in live.get("categories", [])}
        countries: dict[str, int] = {}
        for s in streams:
            cc = cats.get(str(s["cat"]), "").split(" | ", 1)[0]
            countries[cc] = countries.get(cc, 0) + 1
        return {"enabled": True, "generated": self.data.get("generated"), "build_s": self.build_s,
                "live": len(streams), "versions": len(every) - len(streams), "events": sum(bool(s.get("ev")) for s in streams),
                "groups": len(live.get("categories", [])), "vod": len(self.vod_ids), "series": len(self.series_ids),
                # feste Sender mit EPG (Events haben fast nie eins und wuerden den Anteil verzerren)
                "with_epg": sum(c["has_epg"] for g in (self.data.get("preview") or {}).get("groups", [])
                                if not g.get("hidden") for c in g["channels"] if not c.get("hidden") and not c.get("ev")),
                "countries": countries,
                "measure": self.measure_status(), "access": {**self.access, "clients": dict(self.access["clients"])}}

    @callback
    def new_password(self) -> None:
        self.password = secrets.token_urlsafe(18)
        self._save()
        self._push()

    def _tmdb_text(self) -> str:
        if not self.cfg["tmdb_key"]:
            return "aus"
        hits = sum(bool(v) for v in self._tmdb_services.values())
        st = self.tmdb_state
        last = (f", zuletzt {st['time']}: {st['asked']} abgefragt, {st['found']} zugeordnet, {st['open']} offen"
                + (f", Fehler: {st['error']}" if st.get("error") else "")) if st else ""
        return f"{hits} Titel zugeordnet, {len(self._tmdb_todo)} noch offen{last}"

    # ---------- Debug-Report ----------
    def debug_text(self) -> str:
        """Playlist-Abschnitt fuer den Debug-Report (Markdown). Ohne Zugangsdaten und ohne IP-Adressen."""
        cfg = self.cfg
        out: list[str] = ["", "## Playlist", ""]
        if not cfg["enabled"]:
            out.append("Kuratierte Playlist ist ausgeschaltet.")
            return "\n".join(out) + "\n"
        st = self.state
        live = self.data.get("live") or {}
        streams = live.get("streams", [])
        preview = self.data.get("preview") or {}
        groups = preview.get("groups") or []
        out += [
            f"- Stand: {self.data.get('generated') or '–'} · Bau: {self.build_s if self.build_s is not None else '–'} s"
            f" · Regeln v{self.data.get('rules', '–')} · läuft: {'ja – ' + str(st.get('detail') or '') if st.get('running') else 'nein'}",
            f"- Fehler: {self.build_error or st.get('error') or 'keine'}",
            f"- Filme/Serien laden: {self.vod_error or ('; '.join(self.vod_failed) if self.vod_failed else 'ok')}",
            "",
            "### Einstellungen",
            f"- Länder: {', '.join(cfg['countries']) or '–'} · alle Sender: {', '.join(cfg['full']) or '–'}",
            f"- Filme: {'an' if cfg['movies'] else 'aus'} · Serien: {'an' if cfg['series'] else 'aus'}"
            f" · Sprachen: {', '.join(cfg['vod_langs']) or '–'}",
            f"- Weggelassene Gruppen: {', '.join(cfg['drop_genres']) or '–'} · 24/7 weglassen: {cfg['no_247']}"
            f" · Qualität im Namen: {cfg['quality_tag']} · Logo-Stil: {cfg['logo_style']}"
            f" · Versionen je Qualität: {cfg['versions'] or 'nur die beste'}",
            f"- Top-Sender: {cfg['top_count']} aus der Rangliste, {len(cfg['top_add'])} dazu, {len(cfg['top_del'])} "
            f"herausgenommen · Replays weglassen: {cfg['no_replay']} · Regionen: {', '.join(cfg['regions']) or 'alle'}"
            f" (gefunden: {', '.join(f'{k or 'ohne'} {n}' for k, n in sorted(preview.get('regions', {}).items())) or '–'})",
            f"- Event-Filter: {cfg['event_filter']} (weggelassen: "
            f"{', '.join(f'{k} {n}' for k, n in sorted(self.event_drops.items(), key=lambda kv: -kv[1])) or '–'})"
            f" · TMDB: {self._tmdb_text()}"
            f" · Streams über HA: {cfg['proxy']} · Anbieter über Proxy: {'ja' if self._coord.provider_proxy else 'nein'}"
            f" · stündlicher Abgleich: {cfg['hourly']} (zuletzt: {self._coord.light_info()})",
            f"- Lieblings-Sport: {', '.join(NAMES.get(f, f) for f in cfg['favorites']) or '–'}",
            f"- Anpassungen: {len(cfg['renames'])} umbenannt, {len(cfg['moves'])} verschoben, {len(cfg['hidden'])} "
            f"Sender und {len(cfg['hidden_groups'])} Gruppen ausgeblendet, {len(cfg['logos'])} eigene Logos, "
            f"{len(cfg['vod_hidden'])} Film-/Serienkategorien aus",
            "",
            "### Inhalt",
            f"- Sender: {sum(not s.get('ver') for s in streams)} (davon Events {sum(bool(s.get('ev')) for s in streams)}), "
            f"dazu {sum(bool(s.get('ver')) for s in streams)} weitere Versionen, in "
            f"{len(live.get('categories', []))} Gruppen · Filme: {len(self.vod_ids)} · Serien: {len(self.series_ids)}",
            "- Sender beim Anbieter je Land: " + ", ".join(
                f"{cc} {n}" for cc, n in sorted((preview.get("countries") or {}).items(), key=lambda kv: -kv[1])[:15]),
            "- Titel je Sprache beim Anbieter: " + ", ".join(
                f"{k} {n}" for k, n in list((preview.get("vod_langs") or {}).items())[:15]),
        ]
        fixed = [(g, c) for g in groups if not g.get("hidden") for c in g["channels"]
                 if not c.get("hidden") and not c.get("ev")]
        no_epg = [(g, c) for g, c in fixed if not c.get("has_epg")]
        e = self.epg_stats
        out += [
            "",
            "### EPG der Playlist",
            f"- Feste Sender mit EPG: {len(fixed) - len(no_epg)} von {len(fixed)}",
            f"- Playlist-EPG: {e.get('channels', '–')} Kanäle, {e.get('with_programmes', '–')} mit Sendungen "
            f"(davon {e.get('events_named', 0)} Events aus dem aktuellen Namen), "
            f"{e.get('programmes', '–')} Sendungen, {e.get('mb', '–')} MB (geschrieben {e.get('written', '–')})"
            if e else "- Playlist-EPG: in dieser Sitzung noch nicht geschrieben (unverändert oder erster Lauf)",
        ]
        if no_epg:
            out += ["", f"Feste Sender ohne EPG ({len(no_epg)}, höchstens 80):", ""]
            out += [f"- {c['name']} [{g['label']}] – {c.get('n', 1)} Quelle(n): {'; '.join(c.get('src_names') or [])}"
                    for g, c in no_epg[:80]]
        entries = list(self.logo_map.values())
        ls = self.logo_stats
        out += [
            "",
            "### Logos",
            f"- Fertig: {sum(bool(x.get('f')) and not x.get('m') for x in entries)} · Kürzel (kein Logo gefunden): "
            f"{sum(bool(x.get('m')) for x in entries)} · ausstehend: {sum(not x.get('f') for x in entries)} · "
            f"Verzeichnis geladen: {'ja' if self._logo_index else 'nein'}",
            f"- Letzter Logo-Job: {ls.get('last_run', '–')}, {ls.get('done', 0)} von {ls.get('tried', 0)} geholt"
            + (f", Fehler: {ls['error']}" if ls.get("error") else ""),
        ]
        mono = [x.get("n") for x in entries if x.get("m")]
        if mono:
            out.append(f"- Ohne Logo (Kürzel): {', '.join(str(n) for n in mono[:60])}")
        rights = preview.get("rights") or {}
        if cfg["favorites"]:
            out += ["", "### Lieblings-Sport: gefundene Rechteinhaber", ""]
            for cc, report in rights.items():
                for comp in cfg["favorites"]:
                    hits = report.get(comp) or []
                    found = ", ".join(f"{f} ({n}× im EPG)" if src == "epg" else f"{f} (Rechte-Liste)"
                                      for f, n, src in hits) or "nichts gefunden"
                    out.append(f"- {cc.upper()} · {NAMES.get(comp, comp)}: {found}")
            if not rights:
                out.append("- noch nicht ausgewertet (nach dem nächsten Lauf)")
        out += ["", "### Gruppen", ""]
        for g in groups:
            n = len(g["channels"])
            off = sum(bool(c.get("hidden")) for c in g["channels"])
            out.append(f"- {g['label']}: {n} Sender" + (f", {off} ausgeblendet" if off else "")
                       + (" (Gruppe ausgeblendet)" if g.get("hidden") else ""))
        acc = self.access
        out += ["", "### Player", f"- Abrufe: {acc.get('count', 0)} · zuletzt: {acc.get('last') or '–'} · "
                f"verschiedene Adressen: {len(acc.get('clients') or {})}"]
        out += ["", "### Streams über Home Assistant (neueste zuerst)", ""]
        if not cfg["proxy"]:
            out.append("- ausgeschaltet: der Player spielt direkt beim Anbieter, hier wird nichts gemessen")
        else:
            out += self.streams.lines() or ["- seit dem Start von Home Assistant noch keiner"]
        return "\n".join(out) + "\n"

    # ---------- Auslieferung ----------
    async def json_bytes(self, key: str, build: Any) -> bytes:
        """Grosse Listen nur einmal je Stand serialisieren."""
        cache = self.json_cache  # ein Neubau waehrend des Serialisierens tauscht den Cache aus
        # Schluessel enthaelt Adresse des Players und Zugang (je Land): begrenzt, damit der Cache nicht endlos waechst
        if key not in cache and len(cache) >= 48:
            cache.pop(next(iter(cache)))
        if key not in cache:
            cache[key] = await self._hass.async_add_executor_job(
                partial(lambda b: json.dumps(b(), ensure_ascii=False, separators=(",", ":")).encode(), build))
        return cache[key]

    async def json_gzip(self, key: str, body: bytes) -> bytes:
        """Dieselbe Liste gepackt (einmal je Stand, im Executor): 37 MB Filme und Serien werden etwa 5 MB - unterwegs
        ueber VPN oder Mobilfunk laedt der Player sie damit deutlich schneller."""
        cache = self.gzip_cache
        async with self._gzip_lock:  # zwei Anfragen zugleich packen nicht zweimal
            hit = cache.get(key)
            if hit is None or hit[0] is not body:
                packed = await self._hass.async_add_executor_job(partial(gzip.compress, body, compresslevel=4))
                while len(cache) >= 16:
                    cache.pop(next(iter(cache)))
                hit = cache[key] = (body, packed)
        return hit[1]
