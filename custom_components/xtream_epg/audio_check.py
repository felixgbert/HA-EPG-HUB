"""Hintergrund-Pruefung: Filme und Serien nicht gewaehlter Sprachen auf gewuenschte Tonspuren durchsehen.

Schalter statt Startknopf: eingeschaltet laeuft sie nach jedem Bau der Playlist weiter, wo sie aufgehoert hat (auch nach
einem Neustart), und nimmt neue Titel mit. Sie nutzt eine Verbindung beim Anbieter und weicht deshalb jeder Wiedergabe.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import audio
from .quality import QualityError
from .quality_check import MAX_BLOCKED, PLAY_POLL
from .util import describe_error
from .xtream import XtreamAuthError, XtreamError

if TYPE_CHECKING:
    from .lineup_manager import Lineup

_LOGGER = logging.getLogger(__name__)
PAUSE = 1.5  # Sekunden zwischen zwei Titeln: der Anbieter gibt die Verbindung verzoegert frei
IDLE_POLL = 2.0
BUSY_WAIT = 600.0  # alle Verbindungen belegt: so lange spaeter wieder nachsehen
CHECK_EVERY = 20  # nach so vielen Titeln pruefen, ob eine Verbindung frei ist (jemand schaut direkt beim Anbieter)
SAVE_EVERY = 600.0  # selten schreiben (SD-Karte)
REBUILD_EVERY = 1800.0  # Playlist wegen neuer Funde hoechstens so oft neu bauen
BLOCK_PAUSE = 3600.0


class AudioChecker:
    def __init__(self, lineup: Lineup, path: str, read: Any, write: Any) -> None:
        self._lineup = lineup
        self._coord = lineup._coord  # noqa: SLF001 - Teil der Playlist
        self._hass = lineup._coord.hass  # noqa: SLF001
        self._path, self._read_file, self._write_file = path, read, write
        self.results: dict[str, dict[str, Any]] = {}  # "m:<ID>" / "s:<ID>" -> {"a": Sprachen} oder {"e": Fehler, "t": Zeit}
        self.rows: list[audio.Row] = []
        self.hits = 0  # Titel mit gewuenschter Tonspur; aendert er sich, lohnt ein Neubau
        self._task: Any = None
        self._stop = False
        self._dirty = False
        self._pause_until = 0.0
        self._built = (float("-inf"), 0)  # letzter Neubau wegen neuer Funde: (Zeitpunkt, Anzahl Funde)
        self._survey: list[dict[str, Any]] = []
        self.state: dict[str, Any] = {"running": False, "current": "", "error": None}

    @property
    def want(self) -> list[str]:
        """Gesuchte Tonsprachen: nur solche, deren Filme auch in der Playlist sind."""
        cfg = self._lineup.cfg
        return [x for x in cfg["audio_langs"] if x in cfg["vod_langs"]]

    @property
    def active(self) -> bool:
        cfg = self._lineup.cfg
        return bool(cfg["enabled"] and cfg["audio_check"] and (cfg["movies"] or cfg["series"]) and self.want)

    async def async_load(self) -> None:
        data = await self._hass.async_add_executor_job(self._read_file, self._path)
        self.results = data if isinstance(data, dict) else {}

    async def async_flush(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        try:
            await self._hass.async_add_executor_job(self._write_file, self._path, dict(self.results))
        except OSError as err:
            self._dirty = True
            _LOGGER.warning("Tonspuren nicht gespeichert: %s", describe_error(err))

    def found(self) -> dict[str, list[str]]:
        """Fuer den Bau der Playlist: Titel -> gewuenschte Tonsprachen, die er hat (Reihenfolge wie gewaehlt)."""
        want = self.want
        out = {}
        for key, r in list(self.results.items()):
            if langs := [x for x in want if x in r.get("a", ())]:
                out[key] = langs
        return out

    # ---------- Ablauf ----------
    async def async_update(self, rows: list[audio.Row], ids: set[str]) -> None:
        """Nach jedem Bau: aktuelle Titel uebernehmen, Ergebnisse geloeschter Titel vergessen."""
        kinds = {i[0] for i in ids}  # Filme ausgeschaltet oder Liste leer: deren Ergebnisse behalten
        gone = [k for k in list(self.results) if k[0] in kinds and k not in ids]
        for k in gone:
            self.results.pop(k, None)
            self._dirty = True
        self.rows = rows
        await self._refresh()
        self.schedule()

    async def _refresh(self) -> None:
        # im Executor: bei zehntausenden Titeln auf einem Raspberry Pi zu lang fuer den Event-Loop
        self._survey = await self._hass.async_add_executor_job(
            audio.survey, self.rows, self.results, set(self.want), time.time())
        self.hits = sum(r["found"] for r in self._survey)

    @callback
    def schedule(self) -> None:
        if not self.active:
            self.stop()
            return
        self._stop = False
        if self.rows and not (self._task and not self._task.done()) and time.time() >= self._pause_until:
            self._task = self._coord.config_entry.async_create_background_task(
                self._hass, self._run(), "xtream_epg_audio")

    @callback
    def stop(self) -> None:
        self._stop = True

    @callback
    def resume(self) -> None:
        """Im Panel eingeschaltet: eine Wartezeit nach Ablehnungen gilt nicht mehr."""
        self._pause_until = 0.0

    @callback
    def _push(self, **changes: Any) -> None:
        self.state = {**self.state, **changes}
        async_dispatcher_send(self._hass, self._coord.signal)

    def status(self) -> dict[str, Any]:
        return {**self.state, "on": self.active, "langs": self._survey, **audio.totals(self._survey)}

    def _busy(self) -> bool:
        return self._lineup.streams.playing() or self._coord.quality.state["running"]

    async def _wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self._stop and (left := end - time.monotonic()) > 0:
            await asyncio.sleep(min(left, IDLE_POLL))

    async def _wait_idle(self) -> None:
        if self._busy():
            self._push(current="Pausiert – Wiedergabe oder Bildmessung läuft")
        while self._busy() and not self._stop:
            await asyncio.sleep(IDLE_POLL)

    async def _wait_free(self) -> None:
        """Warten, bis beim Anbieter eine Verbindung frei ist."""
        tries = 0
        while not self._stop and (why := await self._coord.quality.free_connection()):
            tries += 1
            if tries <= 3:  # oft zaehlt der Anbieter die eigene, gerade beendete Abfrage noch mit
                await self._wait(5)
                continue
            self._push(current=f"Wartet – {why}")
            await self._wait(BUSY_WAIT)

    async def _languages(self, row: audio.Row) -> list[str]:
        client = self._coord.client
        kind, item_id = ("movie" if row[0][0] == "m" else "series"), row[0][2:]
        ext = row[1]
        if kind == "series":  # alle Folgen einer Serie haben praktisch immer dieselben Sprachen: die erste genuegt
            try:
                episode = audio.first_episode(await client.call("get_series_info", series_id=item_id))
            except XtreamError as err:
                raise QualityError(describe_error(err), isinstance(err, XtreamAuthError)) from None
            if episode is None:
                raise QualityError("Serie ohne Folgen")
            item_id, ext = episode
        url = audio.media_url(client.server, client.username, client.password, kind, item_id, ext)
        return await audio.read_languages(self._coord.provider_session, url)

    async def _check(self, row: audio.Row) -> list[str] | None:
        """None: unterbrochen, weil jemand schaut (Titel kommt spaeter wieder dran)."""
        task = asyncio.ensure_future(self._languages(row))
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=PLAY_POLL)
                if not task.done() and (self._busy() or self._stop):
                    return None
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.wait({task})

    async def _run(self) -> None:
        self._built = (float("-inf"), self.hits)
        self._push(running=True, error=None, current="")
        try:
            error = await self._loop()
        except Exception as err:  # noqa: BLE001 - Pruefung ist optional, Fehler nur im Panel zeigen
            _LOGGER.error("Tonspur-Prüfung fehlgeschlagen: %s", type(err).__name__)
            error = f"Unerwarteter Fehler: {type(err).__name__}"
            self._pause_until = time.time() + BLOCK_PAUSE
        await self._refresh()
        self._push(running=False, current="", error=error)
        if self.hits != self._built[1] and self.active:
            self._lineup.schedule_rebuild()
        await self.async_flush()

    async def _loop(self) -> str | None:
        """Bis nichts mehr offen ist; -> Fehlertext, wenn der Anbieter ablehnt."""
        blocked, count, saved = 0, 0, time.monotonic()
        while not self._stop:
            batch = await self._hass.async_add_executor_job(
                audio.next_batch, self.rows, self.results, set(self.want), time.time())
            if not batch:
                break
            for row in batch:
                await self._wait_idle()
                if count % CHECK_EVERY == 0:
                    await self._wait_free()
                if self._stop:
                    return None
                count += 1
                try:
                    langs = await self._check(row)
                    if langs is None:
                        continue
                    self.results[row[0]] = {"a": langs}
                    blocked = 0
                except QualityError as err:
                    if err.blocked:  # liegt am Zugang, nicht am Titel: spaeter erneut
                        blocked += 1
                        if blocked >= MAX_BLOCKED:
                            self._pause_until = time.time() + BLOCK_PAUSE
                            return f"Der Anbieter lehnt Abrufe gerade ab ({err}) – nächster Versuch frühestens in einer Stunde"
                    else:
                        blocked = 0
                        self.results[row[0]] = {"e": str(err)[:80], "t": int(time.time())}
                self._dirty = True
                if count % 10 == 1:
                    await self._refresh()
                    self._push(current=row[3])
                if time.monotonic() - saved > SAVE_EVERY:
                    saved = time.monotonic()
                    await self.async_flush()
                await self._wait(PAUSE)
            await self._refresh()
            if self.hits != self._built[1] and time.monotonic() - self._built[0] > REBUILD_EVERY:
                self._built = (time.monotonic(), self.hits)
                self._lineup.schedule_rebuild()
        return None

    def debug_lines(self) -> list[str]:
        if not self._lineup.cfg["audio_check"]:
            return ["- Tonspuren suchen: aus"]
        t = audio.totals(self._survey)
        out = [f"- Tonspuren suchen ({', '.join(self.want) or '–'}): {t.get('done', 0)} von {t.get('total', 0)} Titeln "
               f"geprüft, {t.get('found', 0)} gefunden, {t.get('failed', 0)} nicht lesbar, {t.get('blank', 0)} ohne "
               f"Sprachangabe" + (f" – {self.state['error']}" if self.state.get("error") else "")]
        out += [f"  - {'Filme' if r['kind'] == 'm' else 'Serien'} {r['lang']}: {r['done']}/{r['total']}, {r['found']} Funde "
                f"({r['state']})" for r in self._survey[:20]]
        errors: dict[str, int] = {}
        for r in self.results.values():
            if "e" in r:
                errors[r["e"]] = errors.get(r["e"], 0) + 1
        if errors:
            out.append("  - Fehler: " + ", ".join(f"{k} {n}" for k, n in sorted(errors.items(), key=lambda kv: -kv[1])[:8]))
        return out
