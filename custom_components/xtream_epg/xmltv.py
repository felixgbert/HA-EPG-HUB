"""Streaming-XMLTV: Quellen indexieren und gefilterte/umgeschriebene Ausgabe bauen."""
from __future__ import annotations

import gzip
import logging
import os
import re
import shutil
import uuid
from functools import lru_cache
import xml.etree.ElementTree as ET  # nur fuer Serialisierung/ParseError; Parsen laeuft ueber defusedxml
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse as safe_iterparse

from .matcher import OutChannel, SourceIndex, callsign_keys, display_country, name_keys

_LOGGER = logging.getLogger(__name__)
MAX_XML_BYTES = 3 * 1024**3  # Schutz vor Dekompressionsbomben
READ_ERRORS = (ET.ParseError, DefusedXmlException, EOFError, OSError, gzip.BadGzipFile)
_TS = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?\s*([+-]\d{4})?")


@lru_cache(maxsize=1 << 16)  # Zeitstempel wiederholen sich im Programmraster sehr oft
def _xmltv_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def parse_time(value: str | None) -> datetime | None:
    m = _TS.match(value or "")
    if not m:
        return None
    y, mo, d, h, mi, s, tz = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=timezone.utc)
    except ValueError:
        return None
    if tz:
        off = timedelta(hours=int(tz[1:3]), minutes=int(tz[3:5]))
        dt = dt - off if tz[0] == "+" else dt + off
    return dt


class _Limited:
    """Dateiobjekt mit Obergrenze fuer gelesene (ggf. dekomprimierte) Bytes."""

    def __init__(self, fh, limit: int) -> None:
        self._fh, self._left = fh, limit

    def read(self, n: int = -1) -> bytes:
        data = self._fh.read(n)
        self._left -= len(data)
        if self._left < 0:
            raise OSError("XML-Quelle ueberschreitet das Groessenlimit")
        return data

    def position(self) -> int:
        """Position in der (ggf. komprimierten) Datei auf der Platte - fuer Fortschrittsanzeigen."""
        raw = getattr(self._fh, "fileobj", None) or self._fh
        try:
            return raw.tell()
        except (OSError, ValueError, AttributeError):
            return 0

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self._fh.close()


def open_xml(path: str):
    with open(path, "rb") as fh:
        magic = fh.read(2)
    raw = gzip.open(path, "rb") if magic == b"\x1f\x8b" else open(path, "rb")
    return _Limited(raw, MAX_XML_BYTES)


INTERLEAVE_PROBE = 5000  # so viele Programme nach dem letzten Kanal lesen, bevor "keine Kanaele mehr" gilt


def _read_channels(path: str, index: SourceIndex, stop_at_programme: bool) -> None:
    """Kanaele einlesen. Meist stehen alle Kanaele vor den Programmen -> frueh abbrechen. Manche Quellen
    (z. B. i.mjh.nz: Samsung TV Plus, Roku, Plex) schreiben aber Kanal, dessen Programme, naechster Kanal …
    - dann wird bis zum Ende gelesen."""
    root = None
    since_channel = 0  # Programme seit dem letzten Kanal
    interleaved = False
    with open_xml(path) as fh:
        for event, elem in safe_iterparse(fh, events=("start", "end")):
            if root is None:
                root = elem
            tag = elem.tag
            if event == "start":
                if tag == "channel" and since_channel:
                    interleaved = True  # Kanal nach Programmen -> verschachtelte Datei
                    since_channel = 0
                elif tag == "programme" and stop_at_programme and not interleaved:
                    since_channel += 1
                    if since_channel > INTERLEAVE_PROBE:
                        break
                continue
            if tag == "channel":
                cid = (elem.get("id") or "").strip()
                if cid:
                    index.ids[cid.lower()] = cid
                    names = [(d.text or "").strip() for d in elem.findall("display-name")]
                    names = [n for n in names if n]
                    if names:
                        index.display[cid] = names[0]
                        cc = next((c for n in names if (c := display_country(n))), "")
                        if cc:
                            index.countries[cid] = cc
                    extra = [cid.rsplit(".", 1)[0]] if "." in cid else [cid]
                    cs = callsign_keys(cid) + [k for n in names for k in callsign_keys(n)]  # US-Rufzeichen
                    for n in names + extra + [None]:
                        for k in (name_keys(n) if n is not None else cs):
                            lst = index.names.setdefault(k, [])
                            if cid not in lst:
                                lst.append(cid)
                    icon = elem.find("icon")
                    if icon is not None and icon.get("src"):
                        index.icons[cid] = icon.get("src")
                elem.clear()
            elif tag == "programme":
                elem.clear()
                if root is not None:
                    root.clear()


def index_source(path: str, idx: int, label: str) -> SourceIndex:
    """Kanalliste einer Quelle lesen. Kanaele stehen meist vor den Programmen -> frueh abbrechen."""
    index = SourceIndex(idx=idx, label=label)
    for stop in (True, False):
        index = SourceIndex(idx=idx, label=label)
        try:
            _read_channels(path, index, stop)
        except READ_ERRORS as err:
            _LOGGER.warning("Quelle %s: Lesefehler (%s) - nutze %d Kanaele", label, err, len(index.ids))
        if index.ids:
            break
    return index


_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def xml_text(value: str) -> str:
    """In XML 1.0 verbotene Zeichen entfernen (Provider-Namen enthalten manchmal Steuerzeichen)."""
    return _INVALID_XML.sub("", str(value))


def _write_channel(out, oc: OutChannel) -> None:
    out.write(f"<channel id={quoteattr(xml_text(oc.id))}>")
    for n in oc.names or [oc.id]:
        out.write(f"<display-name>{escape(xml_text(n))}</display-name>")
    if oc.icon and oc.icon.lower().startswith(("http://", "https://")):
        out.write(f"<icon src={quoteattr(xml_text(oc.icon))}/>")
    out.write("</channel>\n")


def build_xmltv(
    out_path: str,
    gz_path: str,
    out_channels: list[OutChannel],
    source_files: dict[int, str],
    wanted: dict[int, dict[str, list[str]]],
    now: datetime,
    days_past: int,
    days_ahead: int,
    progress=None,
    labels: dict[int, str] | None = None,
    transform=None,
    extra: dict[str, list[tuple]] | None = None,
) -> dict:
    """Zweiter Durchlauf: Programme streamen, Kanal-ID umschreiben, Luecken mit Folge-Quellen fuellen.

    `transform(elem, start, stop)`: optionaler Hook, der ein Programm vor dem Schreiben veraendert
    (z. B. Sport-Paarungen ergaenzen).
    `extra`: selbst erzeugte Programme je Ausgabe-ID [(start, stop, titel, untertitel, beschreibung)]."""
    lo = now - timedelta(days=days_past)
    hi = now + timedelta(days=days_ahead)
    covered: dict[str, datetime] = {}
    per_source: dict[int, int] = {}
    per_channel: dict[str, dict[int, int]] = {}  # Kanal -> {Quelle: Anzahl Programme}
    enriched: dict[str, list[list]] = {}  # Kanal -> [[Start-ts, neuer Titel], ...] (Anzeige im Panel)
    prog = progress or (lambda *a: None)
    todo = [si for si in sorted(source_files) if wanted.get(si)]
    # eindeutige Temp-Namen: ein noch laufender alter Build (z. B. nach Reload) kann nicht dazwischenfunken
    suffix = f".{uuid.uuid4().hex[:8]}.tmp"
    tmp, gz_tmp = out_path + suffix, gz_path + suffix
    try:
        total = _write_programmes(tmp, out_channels, source_files, wanted, todo, lo, hi, prog, labels,
                                  covered, per_source, per_channel, transform, enriched, extra)
        if total == 0 and out_channels and os.path.isfile(out_path):
            # Alle Quellen lieferten nichts (Ausfall, falsches Zeitfenster): das letzte gute EPG behalten
            raise EmptyEpg("Neues EPG enthält keine Sendungen – das bisherige EPG bleibt erhalten")
        os.replace(tmp, out_path)
        prog("compress", 0, "epg.xml.gz", {"xml_mb": round(os.path.getsize(out_path) / 1048576, 1),
                                           "run": {"programmes": total}})
        with open(out_path, "rb") as src, gzip.open(gz_tmp, "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        os.replace(gz_tmp, gz_path)
    finally:
        for leftover in (tmp, gz_tmp):
            try:
                os.remove(leftover)
            except OSError:
                pass
    return {"programmes": total, "per_source": per_source, "per_channel": per_channel, "with_epg": set(covered),
            "enriched": enriched}


class EmptyEpg(RuntimeError):
    """Der neue Lauf hat keine einzige Sendung ergeben."""


DUP_MINUTES = 5  # gleicher Titel innerhalb weniger Minuten = Doppel-Eintrag der Quelle


def _title_key(title: str | None) -> str:
    return re.sub(r"[\W_]+", "", (title or "").lower())[:60]


def _is_duplicate(seen: dict[int, str], minute: int, title_key: str) -> bool:
    if minute in seen:
        return True  # gleiche Startzeit: nur ein Programm je Kanal
    return any(seen.get(minute + d) == title_key for d in range(-DUP_MINUTES, DUP_MINUTES + 1) if d)


def _write_programmes(tmp, out_channels, source_files, wanted, todo, lo, hi, prog, labels,
                      covered, per_source, per_channel, transform=None, enriched=None, extra=None) -> int:
    total = 0
    scanned = 0
    with open(tmp, "w", encoding="utf-8") as out:
        out.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Xtream EPG Hub">\n')
        for oc in out_channels:
            _write_channel(out, oc)
        for step, si in enumerate(todo):
            wmap = wanted[si]
            snapshot = dict(covered)  # Abdeckung durch hoeher priorisierte Quellen
            starts: dict[str, dict[int, str]] = {}  # Kanal -> {Startminute: Titel} (Doppel-Eintraege der Quelle)
            written = 0
            seen = 0
            root = None
            label = (labels or {}).get(si, f"#{si}")
            prog("build", step / len(todo), label,
                 {"step": [step + 1, len(todo)], "scanned": scanned, "written": total, "out_channels": len(out_channels)})
            try:
                size = max(os.path.getsize(source_files[si]), 1)
                with open_xml(source_files[si]) as fh:
                    for event, elem in safe_iterparse(fh, events=("start", "end")):
                        if root is None:
                            root = elem
                        if event == "start" or elem.tag != "programme":
                            continue
                        seen += 1
                        if seen % 20000 == 0:
                            prog("build", (step + min(fh.position() / size, 1.0)) / len(todo), label,
                                 {"scanned": scanned + seen, "written": total + written})
                        targets = wmap.get((elem.get("channel") or "").lower())
                        if targets:
                            start = parse_time(elem.get("start"))
                            stop = parse_time(elem.get("stop"))
                            if start and start < hi and (stop or start) > lo:
                                elem.tail = None
                                transformed = False
                                shown = None
                                pieces = [elem]
                                minute = int(start.timestamp()) // 60
                                title_key = _title_key(elem.findtext("title"))
                                for oid in targets:
                                    prev = snapshot.get(oid)
                                    if prev is not None and start < prev:
                                        continue
                                    seen_starts = starts.setdefault(oid, {})
                                    if _is_duplicate(seen_starts, minute, title_key):
                                        continue  # "14:29 The Iris Affair" zweimal + "14:30 The Iris Affair"
                                    seen_starts[minute] = title_key
                                    if transform is not None and not transformed:
                                        transformed = True
                                        try:
                                            shown = transform(elem, start, stop)
                                            pieces = getattr(transform, "pieces", None) or [elem]
                                        except Exception:  # noqa: BLE001 - Anreicherung darf nie stoeren
                                            _LOGGER.exception("Programm-Anreicherung fehlgeschlagen - deaktiviert")
                                            transform = None
                                    if shown and enriched is not None:
                                        lst = enriched.setdefault(oid, [])
                                        if len(lst) < 60:
                                            lst.append([int(start.timestamp()), str(shown)[:120]])
                                    for piece in pieces:  # Darts-Session: eine Sendung je Partie
                                        piece.set("channel", oid)
                                        text = ET.tostring(piece, encoding="unicode")
                                        # angereicherte Titel (Spielplan-API) koennen verbotene Zeichen enthalten
                                        out.write(xml_text(text) if transformed else text)
                                        out.write("\n")
                                    written += len(pieces)
                                    pc = per_channel.setdefault(oid, {})
                                    pc[si] = pc.get(si, 0) + len(pieces)
                                    end = stop or start
                                    if covered.get(oid, end) <= end:
                                        covered[oid] = end
                        elem.clear()
                        root.clear()
            except READ_ERRORS as err:
                _LOGGER.warning("Quelle #%s abgebrochen (%s) - bisherige Programme bleiben erhalten", si, err)
            per_source[si] = written
            total += written
            scanned += seen
        for oid, items in (extra or {}).items():  # z. B. EPG aus Event-Namen
            for start, stop, title, sub, desc, *rest in items:
                elem = ET.Element("programme", start=_xmltv_time(start), stop=_xmltv_time(stop), channel=oid)
                ET.SubElement(elem, "title", lang="de").text = title
                if sub:
                    ET.SubElement(elem, "sub-title", lang="de").text = sub
                if desc:
                    ET.SubElement(elem, "desc", lang="de").text = desc
                if rest and rest[0]:
                    ET.SubElement(elem, "category", lang="de").text = rest[0]  # Sportart
                out.write(xml_text(ET.tostring(elem, encoding="unicode")))  # Texte stammen aus Kanalnamen
                out.write("\n")
                total += 1
                if covered.get(oid, stop) <= stop:
                    covered[oid] = stop
        out.write("</tv>\n")
    return total
