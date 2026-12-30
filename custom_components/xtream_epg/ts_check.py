"""Platzhalterbild erkennen: Manche Anbieter senden fuer einen abgeschalteten Sender kein "nicht verfuegbar", sondern eine
Datei mit schwarzem oder stehendem Bild in Endlosschleife. Der Abruf gelingt, der Player zeigt aber nur Schwarz.

Erkennbar am Verhaeltnis von Spielzeit zu Datenmenge: gemessen 498 Sekunden in 12 MB, also 0,2 Mbit/s bei 1080p. Echte
Sender brauchen auch in SD mindestens das Dreifache. Keine HA-Imports, liest nur den Anfang des MPEG-TS.
"""
from __future__ import annotations

PACKET = 188
MAX_RATE = 300_000  # Bit/s: darunter ist es bei einem Sender mit Bild ein Platzhalter
MIN_SPAN = 8.0  # so viele Sekunden Spielzeit muessen fuer das Urteil vorliegen
ENOUGH = int(MAX_RATE * MIN_SPAN / 8)  # liegt bei dieser Datenmenge weniger Spielzeit vor, ist es ein echtes Bild
_VIDEO = {0x01, 0x02, 0x10, 0x1B, 0x24}  # MPEG-1/2, MPEG-4, H.264, HEVC


def is_placeholder(data: bytes) -> bool | None:
    """True = Platzhalterbild, False = echter Sender (oder nicht beurteilbar), None = mehr Daten noetig."""
    start = next((i for i in range(min(len(data), PACKET))
                  if data[i:i + 1] == b"\x47" and data[i + PACKET:i + PACKET + 1] in (b"\x47", b"")), None)
    if start is None:
        return False if data else None
    pmt = clock = None
    video: bool | None = None
    last, span = 0.0, 0.0
    for i in range(start, len(data) - PACKET + 1, PACKET):
        if data[i] != 0x47:
            return False  # kein sauberer TS: nicht einmischen
        pid = (data[i + 1] & 31) << 8 | data[i + 2]
        flags, pos = data[i + 3] >> 4 & 3, i + 4
        if flags & 2:
            size = data[pos]
            if size >= 7 and data[pos + 1] & 0x10 and clock in (None, pid):  # PCR = Uhr des Streams
                b = data[pos + 2:pos + 7]
                now = (int.from_bytes(b, "big") >> 7) / 90_000
                if clock is not None and 0 < now - last < 10:  # Spruenge (Schleife, Werbung) nicht mitzaehlen
                    span += now - last
                clock, last = pid, now
            pos += 1 + size
        if not flags & 1 or not data[i + 1] & 0x40 or video is not None:
            continue
        section = data[pos + 1 + data[pos]:i + PACKET] if pos < i + PACKET else b""
        if pid == 0 and len(section) >= 12:
            pmt = (section[10] & 31) << 8 | section[11]
        elif pid == pmt and len(section) >= 12:
            end = min(3 + ((section[1] & 15) << 8 | section[2]) - 4, len(section))
            at = 12 + ((section[10] & 15) << 8 | section[11])
            video = False
            while at + 5 <= end:
                video = video or section[at] in _VIDEO
                at += 5 + ((section[at + 3] & 15) << 8 | section[at + 4])
    if video is False:
        return False  # Radio: niedrige Datenrate ist normal
    if video and span >= MIN_SPAN:
        return (len(data) - start) * 8 / span < MAX_RATE
    return False if len(data) >= ENOUGH else None
