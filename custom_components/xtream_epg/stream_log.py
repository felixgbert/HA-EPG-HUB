"""Messwerte der durchgereichten Streams: Wo haengt es - Anbieter/VPN oder Player/WLAN? (keine HA-Imports)

Enthaelt nur Sendernamen und Zahlen, keine Adressen und keine Zugangsdaten.
"""
from __future__ import annotations

import time
from collections import deque
from statistics import median
from dataclasses import dataclass, field

HLS_IDLE = 30.0  # so lange nach dem letzten HLS-Abruf gilt der Sender noch als laufend
SLOW_GAP = 4.0  # Sekunden ohne Daten, ab denen ein Player sichtbar nachladen muss


@dataclass
class Entry:
    label: str
    kind: str  # "TS" | "HLS" | "Datei"
    wall: float = field(default_factory=time.time)
    t0: float = field(default_factory=time.monotonic)
    end: float | None = None
    first: float | None = None  # Sekunden bis zu den ersten Daten
    size: int = 0
    gap: float = 0.0  # laengste Pause ohne Daten vom Anbieter
    gaps: list[float] = field(default_factory=list)  # Pausen ab SLOW_GAP (hoechstens 1000)
    blocked: float = 0.0  # laengste Zeit, die der Player keine Daten abgenommen hat
    reconnects: int = 0
    skipped: int = 0  # Quellen, die nicht liefen oder nur ein Standbild zeigten
    error: str = ""
    segments: int = 0
    slow_segments: int = 0  # Laden dauerte laenger als das Segment spielt
    load: float = 0.0  # Ladezeit aller Segmente
    target: float = 0.0  # Segmentdauer laut Liste

    def note_gap(self, seconds: float) -> None:
        self.gap = max(self.gap, seconds)
        if seconds >= SLOW_GAP and len(self.gaps) < 1000:
            self.gaps.append(seconds)

    def _seconds(self) -> float:
        return max((self.end if self.end is not None else time.monotonic()) - self.t0, 0.001)

    def bursty(self) -> bool:
        """Regelmaessige Schuebe statt einzelner Aussetzer: die Pausen fuellen den Grossteil der Laufzeit."""
        return len(self.gaps) >= 3 and sum(self.gaps) >= 0.5 * self._seconds()

    def verdict(self) -> str:
        if self.error:
            return self.error
        if self.kind == "HLS":
            if self.slow_segments * 20 >= max(self.segments, 1):  # ab 5 % - ein einzelnes faengt der Puffer ab
                return "Anbieter/VPN zu langsam"
            return "ok" if self.segments else "keine Segmente abgerufen"
        if self.first is None:
            return "keine Daten vom Anbieter"
        if self.bursty() and not self.reconnects:
            return (f"Anbieter sendet in Schüben (etwa alle {median(self.gaps):.0f} s) – Puffer im Player auf "
                    f"mindestens {self.gap + 5:.0f} s stellen")
        if self.kind == "TS" and self.blocked >= SLOW_GAP and self.blocked > self.gap:
            return "Player hat keine Daten mehr abgenommen (Pause, hängt oder WLAN)"
        if self.kind == "Datei" and self.reconnects and self.gap < SLOW_GAP:
            return "ok, nach Abriss beim Anbieter fortgesetzt"
        if self.gap >= SLOW_GAP or self.reconnects:
            return "Aussetzer bei Anbieter/VPN"
        return "ok"

    def text(self) -> str:
        secs = self._seconds()
        parts = [time.strftime("%d.%m. %H:%M:%S", time.localtime(self.wall)), self.label, self.kind,
                 f"{secs:.0f} s{'' if self.end is not None else ' (läuft)'}", f"{self.size / 1e6:.1f} MB"]
        if self.first is not None:
            parts.append(f"Start nach {self.first:.1f} s")
        if self.kind == "HLS":
            if self.load:
                parts.append(f"Tempo beim Laden {self.size * 8 / 1e6 / self.load:.1f} Mbit/s")
            parts.append(f"{self.segments} Segmente, zu langsam: {self.slow_segments}")
        else:
            parts.append(f"{self.size * 8 / 1e6 / secs:.1f} Mbit/s")
            parts.append(f"längste Lücke {self.gap:.1f} s")
            if self.gaps:
                parts.append(f"Lücken ab {SLOW_GAP:.0f} s: {len(self.gaps)} (typisch {median(self.gaps):.1f} s)")
            parts.append(f"Player blockiert {self.blocked:.1f} s")
            parts.append(f"neu verbunden: {self.reconnects}")
            if self.skipped:
                parts.append(f"Ersatzquelle {self.skipped} (vorher Standbild oder Fehler)")
        return " · ".join(parts) + f" → **{self.verdict()}**"


class StreamLog:
    def __init__(self) -> None:
        self.entries: deque[Entry] = deque(maxlen=30)
        self._active: set[int] = set()
        self._hls: dict[str, Entry] = {}  # je Sender die laufende HLS-Wiedergabe
        self._last: Entry | None = None  # zuletzt abgerufene HLS-Liste: ihr werden die Segmente zugerechnet

    def start(self, label: str, kind: str, show: bool = True) -> Entry:
        """show=False: noch nicht anzeigen (erst die Antwort zeigt, ob es eine HLS-Liste ist) -> show()."""
        e = Entry(label, kind)
        self._active.add(id(e))
        if show:
            self.show(e)
        return e

    def show(self, e: Entry) -> None:
        if not any(x is e for x in self.entries):
            self.entries.append(e)

    def finish(self, e: Entry) -> None:
        e.end = time.monotonic()
        self._active.discard(id(e))

    def hls(self, label: str = "") -> Entry:
        """Ein Eintrag je HLS-Wiedergabe statt je Segment. label nur beim Abruf der Senderliste."""
        now = time.monotonic()
        self._hls = {k: v for k, v in self._hls.items() if now - (v.end or v.t0) <= HLS_IDLE}
        e = self._hls.get(label) if label else self._last
        if e is None or now - (e.end or e.t0) > HLS_IDLE:
            e = self._hls[label or "HLS"] = Entry(label or "HLS", "HLS")
            self.show(e)
        e.end = now
        self._last = e
        return e

    def playing(self) -> bool:
        if self._active:
            return True
        return self._last is not None and time.monotonic() - (self._last.end or 0) < HLS_IDLE

    def lines(self) -> list[str]:
        return [f"- {e.text()}" for e in reversed(self.entries)]
