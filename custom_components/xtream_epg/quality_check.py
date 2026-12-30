"""Bildqualitaets-Pruefung im Hintergrund: Sender nacheinander messen, Ergebnisse speichern, Fortschritt melden."""
from __future__ import annotations

import asyncio
import logging
import shutil
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .quality import STILL, QualityError, compare, measure, stream_url
from .util import describe_error
from .xtream import XtreamAuthError, XtreamError

if TYPE_CHECKING:
    from .coordinator import XtreamEpgCoordinator

_LOGGER = logging.getLogger(__name__)
MAX_CHECK = 500  # Sender pro Durchgang
MAX_PLAYLIST = 5000  # Sender pro Durchgang "Playlist messen" (laeuft im Hintergrund, jederzeit anhaltbar)
REBUILD_EVERY = 50  # nach so vielen Messungen die Playlist neu bauen (Qualitaet im Namen)
PAUSE = 1.5  # Sekunden zwischen zwei Sendern: der Anbieter gibt die Verbindung verzoegert frei
PLAY_POLL = 0.5  # Sekunden: so schnell weicht eine laufende Messung der Wiedergabe
MAX_BLOCKED = 5  # so viele Ablehnungen in Folge -> abbrechen, statt den Anbieter weiter anzufragen


def store_key(entry_id: str) -> str:
    return f"{DOMAIN}.{entry_id}.quality"


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class QualityChecker:
    def __init__(self, coord: XtreamEpgCoordinator) -> None:
        self._coord = coord
        self._hass = coord.hass
        self._store: Store = Store(coord.hass, 1, store_key(coord.config_entry.entry_id))
        self.results: dict[str, dict[str, Any]] = {}  # Stream-ID -> Messwerte oder {"err": Text}
        self._stop = False
        # rev zaehlt jedes Ergebnis; so merkt das Panel, ob ihm eines entgangen ist
        self.state: dict[str, Any] = {"running": False, "rev": 0}

    async def async_load(self) -> None:
        self.results = (await self._store.async_load() or {}).get("results", {})

    def _snapshot(self) -> dict[str, Any]:
        known = {str(c.get("id")) for c in self._coord.channels}
        if known:  # Ergebnisse geloeschter Sender nicht ewig mitschleppen
            self.results = {k: v for k, v in self.results.items() if k in known}
        return {"results": self.results}

    async def async_flush(self) -> None:
        await self._store.async_save(self._snapshot())

    def _names(self) -> dict[str, str]:
        return {str(c.get("id")): str(c.get("name") or "") for c in self._coord.channels}

    @staticmethod
    def _view(name: str, result: dict[str, Any]) -> dict[str, Any]:
        """Vergleich immer mit dem aktuellen Namen - der Anbieter kann Sender umbenennen."""
        return {**result, **compare(name, result["q"])} if result.get("q") else result

    def all_results(self) -> dict[str, dict[str, Any]]:
        names = self._names()
        return {sid: self._view(names[sid], r) for sid, r in self.results.items() if sid in names}

    @callback
    def _push(self, **changes: Any) -> None:
        self.state = {**self.state, **changes}
        async_dispatcher_send(self._hass, self._coord.signal)

    @callback
    def start(self, stream_ids: list[str], limit: int = MAX_CHECK) -> None:
        if self.state["running"]:
            raise QualityError("Es läuft bereits eine Prüfung")
        binary = shutil.which("ffprobe")
        if binary is None:
            raise QualityError("ffprobe nicht gefunden – in Home Assistant OS und Container ist es enthalten, "
                               "sonst bitte ffmpeg installieren")
        names = self._names()
        todo = [s for s in dict.fromkeys(stream_ids) if s in names][:limit]
        if not todo:
            raise QualityError("Keine passenden Sender")
        self._stop = False
        self._push(running=True, done=0, total=len(todo), current="", error=None, last=None)
        self._coord.config_entry.async_create_background_task(
            self._hass, self._run(todo, names, binary), "xtream_epg_quality")

    @callback
    def mark_still(self, sid: str) -> None:
        """Beim Abspielen bemerkt: diese Quelle zeigt nur ein Standbild. Beim naechsten Bau rutscht sie ans Ende."""
        self.results[sid] = {"err": STILL, "ts": dt_util.utcnow().isoformat(timespec="seconds")}
        self._store.async_delay_save(self._snapshot, 10)
        self._push(rev=self.state["rev"] + 1, last=[sid, self.results[sid]])

    @callback
    def stop(self) -> None:
        self._stop = True

    async def _free_connection(self) -> str | None:
        """Fehlertext, wenn alle erlaubten Verbindungen belegt sind (sonst wuerde die Pruefung jemanden stoeren)."""
        try:
            info = (await self._coord.client.authenticate())["user_info"]
        except XtreamAuthError:
            return "Der Anbieter hat die Anmeldung abgelehnt"
        except XtreamError as err:
            return f"Anbieter nicht erreichbar: {describe_error(err)}"
        limit, active = _int(info.get("max_connections")), _int(info.get("active_cons"))
        if limit and active >= limit:
            return f"Alle Verbindungen sind belegt ({active} von {limit}) – bitte zuerst die Wiedergabe beenden"
        return None

    def _playing(self) -> bool:
        lineup = getattr(self._coord, "lineup", None)
        return lineup is not None and lineup.streams.playing()

    async def _wait_idle(self) -> None:
        """Solange jemand ueber Home Assistant schaut, nicht messen: jede Messung belegt eine Verbindung beim
        Anbieter (oft die einzige) - die Wiedergabe wuerde abreissen."""
        if self._playing():
            self._push(current="Pausiert – Wiedergabe läuft", last=None)
        while self._playing() and not self._stop:
            await asyncio.sleep(2)

    async def _measure(self, url: str, binary: str) -> dict[str, Any] | None:
        """Messen; None, wenn waehrenddessen die Wiedergabe begonnen hat (Messung abgebrochen, spaeter erneut)."""
        task = asyncio.ensure_future(measure(self._coord.provider_session, url, binary))
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=PLAY_POLL)
                if not task.done() and self._playing():
                    return None
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.wait({task})

    async def _run(self, todo: list[str], names: dict[str, str], binary: str) -> None:
        coord, error, blocked = self._coord, None, 0
        try:
            if error := await self._free_connection():
                return
            for n, sid in enumerate(todo):
                if n:
                    await asyncio.sleep(PAUSE)
                await self._wait_idle()
                if self._stop:
                    return
                self._push(current=names[sid], last=None)
                url = stream_url(coord.client.server, coord.client.username, coord.client.password, sid)
                t0 = time.monotonic()
                try:
                    while (result := await self._measure(url, binary)) is None:
                        await self._wait_idle()
                        if self._stop:
                            return
                        self._push(current=names[sid], last=None)
                        t0 = time.monotonic()
                    blocked = 0
                except QualityError as err:
                    result = {"err": str(err)}
                    blocked = blocked + 1 if err.blocked else 0
                result["ts"] = dt_util.utcnow().isoformat(timespec="seconds")
                result["s"] = round(time.monotonic() - t0, 1)  # Dauer: fuer die Zeitschaetzung im Panel
                self.results[sid] = result
                self._store.async_delay_save(self._snapshot, 10)
                self._push(done=n + 1, rev=self.state["rev"] + 1, last=[sid, self._view(names[sid], result)])
                if (n + 1) % REBUILD_EVERY == 0:
                    self._rebuild_lineup()
                if blocked >= MAX_BLOCKED:
                    error = (f"Abgebrochen: Der Anbieter hat {blocked} Sender in Folge abgelehnt ({result['err']}) – "
                             "eventuell ist die Verbindung belegt oder gesperrt")
                    return
        except Exception as err:  # noqa: BLE001 - Pruefung ist optional, Fehler nur im Panel zeigen
            _LOGGER.error("Bildqualitäts-Prüfung fehlgeschlagen: %s", type(err).__name__)
            error = f"Unerwarteter Fehler: {type(err).__name__}"
        finally:
            self._push(running=False, current="", error=error, last=None)
            self._rebuild_lineup()

    @callback
    def _rebuild_lineup(self) -> None:
        """Neue Messwerte in die Playlist: beste Quelle und Qualitaet im Namen."""
        lineup = getattr(self._coord, "lineup", None)
        if lineup is not None and lineup.cfg.get("enabled"):
            lineup.schedule_rebuild()
