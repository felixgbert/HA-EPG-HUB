"""Streaming-XMLTV: Quellen indexieren und gefilterte/umgeschriebene Ausgabe bauen."""
from __future__ import annotations

import gzip
import logging
from bisect import bisect_left, insort
import os
import re
import uuid
from functools import lru_cache
import xml.etree.ElementTree as ET  # nur fuer Serialisierung/ParseError; Parsen laeuft ueber defusedxml
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring as safe_fromstring

from .matcher import OutChannel, SourceIndex, callsign_keys, display_country, name_keys_full
from .scan import (BlockChecker, ChannelFilter, Utf8Reader, clean_block, scan_channels, scan_programmes, set_attrs,
                   sub_title_of, tag_times, title_of)

_LOGGER = logging.getLogger(__name__)
MAX_XML_BYTES = 3 * 1024**3  # Schutz vor Dekompressionsbomben
READ_ERRORS = (ET.ParseError, DefusedXmlException, EOFError, OSError, gzip.BadGzipFile)
_TS = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?\s*(Z\b|[+-]\d{2}:?\d{2})?", re.I)


@lru_cache(maxsize=1 << 16)  # Zeitstempel wiederholen sich im Programmraster sehr oft
def _xmltv_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")


@lru_cache(maxsize=1 << 16)  # Programmraster: dieselben Zeitstempel kommen tausendfach vor
def parse_time(value: str | None) -> datetime | None:
    m = _TS.match(value or "")
    if not m:
        return None
    y, mo, d, h, mi, s, tz = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=timezone.utc)
    except ValueError:
        return None
    if tz and tz not in "Zz":
        off = timedelta(hours=int(tz[1:3]), minutes=int(tz[-2:]))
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


MAX_NAMES = 64  # Schutz vor Datenmuell (eine Quelle hat einen Kanal mit 672 Namen); echte Sender haben bis ~30
INTERLEAVE_PROBE = 5000  # so viele Programme nach dem letzten Kanal lesen, bevor "keine Kanaele mehr" gilt


def _read_channels(path: str, index: SourceIndex, stop_at_programme: bool) -> None:
    """Kanaele einlesen. Meist stehen alle Kanaele vor den Programmen -> frueh abbrechen. Manche Quellen
    (z. B. i.mjh.nz: Samsung TV Plus, Roku, Plex) schreiben aber Kanal, dessen Programme, naechster Kanal …
    - dann wird bis zum Ende gelesen. Sendungen werden dabei nur uebersprungen (Byte-Scanner), jeder
    <channel>-Block einzeln und sicher (defusedxml) geparst; ein kaputter Block kostet nur diesen Kanal."""
    with open_xml(path) as raw:
        for block in scan_channels(Utf8Reader(raw), INTERLEAVE_PROBE if stop_at_programme else None):
            try:
                elem = safe_fromstring(block)
            except READ_ERRORS:
                continue
            cid = (elem.get("id") or "").strip()
            if cid:
                repeat = cid.lower() in index.ids  # derselbe Kanal mehrfach in der Datei (selten)
                index.ids[cid.lower()] = cid
                names = [(d.text or "").strip() for d in elem.findall("display-name")]
                names = list(dict.fromkeys(n for n in names if n))[:MAX_NAMES]
                if names:
                    index.display[cid] = names[0]
                    cc = next((c for n in names if (c := display_country(n))), "")
                    if cc:
                        index.countries[cid] = cc
                extra = [cid.rsplit(".", 1)[0]] if "." in cid else [cid]
                cs = callsign_keys(cid) + [k for n in names for k in callsign_keys(n)]  # US-Rufzeichen
                strong: set[str] = set(cs)
                weak: set[str] = set()
                need: dict[str, str] = {}
                free: set[str] = set(cs)  # Schluessel, die ohne Abschneiden eines Laenderworts entstehen
                for n in names + extra:
                    keys, req, wk = name_keys_full(n)
                    need.update({k: cc for k, cc in req.items() if k not in need})
                    free.update(k for k in keys if k not in req)
                    weak |= wk
                    strong.update(k for k in keys if k not in wk)
                for k in strong | weak:
                    lst = index.names.setdefault(k, [])
                    if not repeat or cid not in lst:  # Listen werden lang - nur bei Wiederholung suchen
                        lst.append(cid)
                for k in weak - strong:  # "SPORT1+" unter "sport1" nur als Variante
                    index.weak.setdefault(k, set()).add(cid)
                for k, land in need.items():
                    if k not in free:  # "Sport1 Austria" unter "sport1" nur fuer Sender aus AT
                        index.need.setdefault(k, {})[cid] = land
                icon = elem.find("icon")
                if icon is not None and icon.get("src"):
                    index.icons[cid] = icon.get("src")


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


def _channel_xml(oc: OutChannel) -> str:
    parts = [f"<channel id={quoteattr(xml_text(oc.id))}>"]
    parts += [f"<display-name>{escape(xml_text(n))}</display-name>" for n in oc.names or [oc.id]]
    if oc.icon and oc.icon.lower().startswith(("http://", "https://")):
        parts.append(f"<icon src={quoteattr(xml_text(oc.icon))}/>")
    parts.append("</channel>\n")
    return "".join(parts)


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
    shifts: dict[str, int] | None = None,
    compact: bool = True,
) -> dict:
    """Zweiter Durchlauf: Programme streamen, Kanal-ID umschreiben, Luecken mit Folge-Quellen fuellen.

    `transform(elem, start, stop)`: optionaler Hook, der ein Programm vor dem Schreiben veraendert
    (z. B. Sport-Paarungen ergaenzen). Hat er eine Methode `wants(title, sub_title)`, bekommen nur Sendungen,
    fuer die sie True liefert, ein XML-Element - alle anderen werden als Bytes kopiert (schnell).
    `extra`: selbst erzeugte Programme je Ausgabe-ID [(start, stop, titel, untertitel, beschreibung)].
    `shifts`: Ausgabe-ID -> Sekunden; zeitversetzte Sender bekommen das Programm entsprechend verschoben.
    `compact`: Einrueckungen und doppelte Altersfreigaben weglassen (gleicher Inhalt, kleinere Datei).
    epg.xml und epg.xml.gz entstehen im selben Durchlauf (kein zweites Lesen zum Komprimieren)."""
    lo = now - timedelta(days=days_past)
    hi = now + timedelta(days=days_ahead)
    covered: dict[str, datetime] = {}
    per_source: dict[int, int] = {}
    per_channel: dict[str, dict[int, int]] = {}  # Kanal -> {Quelle: Anzahl Programme}
    enriched: dict[str, list[list]] = {}  # Kanal -> [[Start-ts, neuer Titel], ...] (Anzeige im Panel)
    stats = {"invalid": 0}
    prog = progress or (lambda *a: None)
    todo = [si for si in sorted(source_files) if wanted.get(si)]
    # eindeutige Temp-Namen: ein noch laufender alter Build (z. B. nach Reload) kann nicht dazwischenfunken
    suffix = f".{uuid.uuid4().hex[:8]}.tmp"
    tmp, gz_tmp = out_path + suffix, gz_path + suffix
    try:
        with _DualWriter(tmp, gz_tmp) as out:
            total = _write_programmes(out, out_channels, source_files, wanted, todo, lo, hi, prog, labels,
                                      covered, per_source, per_channel, transform, enriched, extra, shifts or {},
                                      compact, stats)
        if total == 0 and out_channels and os.path.isfile(out_path):
            # Alle Quellen lieferten nichts (Ausfall, falsches Zeitfenster): das letzte gute EPG behalten
            raise EmptyEpg("Neues EPG enthält keine Sendungen – das bisherige EPG bleibt erhalten")
        prog("compress", 0, "epg.xml.gz", {"xml_mb": round(os.path.getsize(tmp) / 1048576, 1),
                                           "run": {"programmes": total}})
        os.replace(gz_tmp, gz_path)
        os.replace(tmp, out_path)
    finally:
        for leftover in (tmp, gz_tmp):
            try:
                os.remove(leftover)
            except OSError:
                pass
    return {"programmes": total, "per_source": per_source, "per_channel": per_channel, "with_epg": set(covered),
            "enriched": enriched, "invalid": stats["invalid"]}


GZIP_LEVEL = 5  # kaum groesser als 6/9, aber spuerbar schneller
_FLUSH = 1 << 20


class _DualWriter:
    """Schreibt epg.xml und epg.xml.gz gleichzeitig; gepuffert, damit gzip grosse Bloecke bekommt."""

    def __init__(self, path: str, gz_path: str) -> None:
        self._raw = open(path, "wb")  # noqa: SIM115 - Kontextmanager dieser Klasse schliesst
        try:
            self._gz = gzip.open(gz_path, "wb", compresslevel=GZIP_LEVEL)
        except OSError:
            self._raw.close()
            raise
        self._buf: list[bytes] = []
        self._size = 0

    def write(self, data: bytes) -> None:
        self._buf.append(data)
        self._size += len(data)
        if self._size >= _FLUSH:
            self.flush()

    def flush(self) -> None:
        if self._buf:
            chunk = b"".join(self._buf)
            self._buf, self._size = [], 0
            self._raw.write(chunk)
            self._gz.write(chunk)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *exc) -> None:
        try:
            if exc_type is None:
                self.flush()
        finally:
            try:
                self._gz.close()
            finally:
                self._raw.close()


def _shift_attrs(elem: ET.Element, seconds: int) -> None:
    for attr in ("start", "stop"):
        t = parse_time(elem.get(attr))
        if t is not None:
            elem.set(attr, _xmltv_time(t + timedelta(seconds=seconds)))


class EmptyEpg(RuntimeError):
    """Der neue Lauf hat keine einzige Sendung ergeben."""


DUP_MINUTES = 5  # gleicher Titel innerhalb weniger Minuten = Doppel-Eintrag der Quelle


def _title_key(title: str | None) -> str:
    return re.sub(r"[\W_]+", "", (title or "").lower())[:60]


def _is_duplicate(seen: dict[int, str], minute: int, title_key: str) -> bool:
    if minute in seen:
        return True  # gleiche Startzeit: nur ein Programm je Kanal
    for m in range(minute - DUP_MINUTES, minute + DUP_MINUTES + 1):  # Schleife statt any(): laeuft je Sendung einmal
        if seen.get(m) == title_key:
            return True
    return False


MIN_GAP = 1800  # Sekunden: kleinere Luecken einer Quelle bleiben (Sendepause, gerundete Zeiten)
OVERLAP_TOLERANCE = 300  # Sekunden: kleine Ueberschneidungen (gerundete Zeiten) sind normal


def _overlaps(taken: list[tuple[float, float]], start: float, stop: float) -> bool:
    """Ragt [start, stop) deutlich in eine schon geschriebene Sendung (sortierte Liste)?"""
    i = bisect_left(taken, (start, stop))
    if i and taken[i - 1][1] > start + OVERLAP_TOLERANCE:
        return True
    return i < len(taken) and taken[i][0] < stop - OVERLAP_TOLERANCE


def _gaps_after(old: list[tuple[float, float]] | None, spans: list[tuple[float, float]], begin: float,
                end: float) -> list[tuple[float, float]]:
    """Luecken nach einer Quelle. old: bisherige Luecken (None = erste Quelle, alles offen); spans: sortiert, was sie
    geschrieben hat; begin/end: davor bzw. danach ist ohnehin offen (davor nur bei der ersten Quelle)."""
    todo = [(begin, end)] if old is None else [*old, (begin, end)]
    out: list[tuple[float, float]] = []
    for lo_, hi_ in todo:
        at = lo_
        for a, b in spans[max(0, bisect_left(spans, (lo_, lo_)) - 1):]:
            if a >= hi_:
                break
            if a - at >= MIN_GAP:
                out.append((at, a))
            at = max(at, b)
        if hi_ - at >= MIN_GAP:
            out.append((at, hi_))
    return out


def _in_gap(gaps: list[tuple[float, float]] | None, start: float, stop: float) -> bool:
    return any(a - OVERLAP_TOLERANCE <= start and stop <= b + OVERLAP_TOLERANCE for a, b in gaps or ())


def _attr(value: str) -> bytes:
    return escape(xml_text(value), {'"': "&quot;"}).encode("utf-8")


def _ts(value: bytes | None) -> datetime | None:
    return parse_time(value.decode("ascii", "replace")) if value else None


OPEN_END = timedelta(minutes=30)  # Dauer einer Sendung ohne Ende, auf die nichts mehr folgt
MAX_INFERRED = timedelta(hours=12)  # naechste Sendung erst viel spaeter: Luecke der Quelle, keine lange Sendung


def timed(items):
    """(Kanal, Tag, Block) -> (Kanal, Tag, Block, Start, Ende) mit gueltigem Ende.

    Manche Quellen lassen `stop` weg (laut XMLTV erlaubt) oder setzen es auf den Start. Solche Sendungen warten auf die
    naechste desselben Kanals und enden, wenn diese beginnt - sonst haetten sie keine Dauer: das EPG zeigte nie etwas
    Laufendes, und andere Quellen fuellten die vermeintlichen Luecken mit einem zweiten Programm.
    Zeitzonen mit Doppelpunkt ("+01:00") werden in die uebliche Schreibweise gebracht, Player lesen nur diese."""
    held: dict[str, list[tuple]] = {}

    def release(cid: str, following: datetime | None):
        rows = sorted(held.pop(cid), key=lambda r: r[3])
        for i, (key, tag, block, start) in enumerate(rows):
            nxt = next((r[3] for r in rows[i + 1:] if r[3] > start), following)
            stop = nxt if nxt is not None and nxt - start <= MAX_INFERRED else start + OPEN_END
            yield _retime(key, tag, block, start, stop)

    for cid, tag, block in items:
        start_b, stop_b = tag_times(tag)
        start = _ts(start_b)
        if start is None:
            continue
        waiting = held.get(cid)
        if waiting and start > max(r[3] for r in waiting):
            yield from release(cid, start)
        stop = _ts(stop_b)
        if stop is None or stop <= start:
            held.setdefault(cid, []).append((cid, tag, block, start))
        elif b":" in start_b or b":" in stop_b:
            yield _retime(cid, tag, block, start, stop)
        else:
            yield cid, tag, block, start, stop
    for cid in list(held):
        yield from release(cid, None)


def _retime(cid: str, tag: bytes, block: bytes, start: datetime, stop: datetime) -> tuple:
    new = set_attrs(tag, {b"start": _xmltv_time(start).encode(), b"stop": _xmltv_time(stop).encode()})
    if tag_times(new)[1] is None:
        new = b'<programme stop="' + _xmltv_time(stop).encode() + b'"' + new[len(b"<programme"):]
    return cid, new, new + block[len(tag):], start, stop


def _checked(block: bytes, checker: BlockChecker, compact: bool) -> bytes | None:
    """Bereinigter, wohlgeformter Block oder None (wird uebersprungen)."""
    block = clean_block(block, compact)
    if checker.ok(block):
        return block
    # zweiter Versuch: ungueltige UTF-8-Bytes ersetzen (sonst lehnt expat den ganzen Block ab)
    fixed = block.decode("utf-8", "replace").encode("utf-8")
    if fixed != block and checker.ok(fixed):
        checker.bad -= 1
        return fixed
    return None


def _write_programmes(out, out_channels, source_files, wanted, todo, lo, hi, prog, labels,
                      covered, per_source, per_channel, transform=None, enriched=None, extra=None,
                      shifts=None, compact=True, stats=None) -> int:
    shifts = shifts or {}
    stats = stats if stats is not None else {}
    max_shift = timedelta(seconds=max(shifts.values(), default=0))
    total = 0
    scanned = 0
    out.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Xtream IPTV Hub">\n')
    for oc in out_channels:
        out.write(_channel_xml(oc).encode("utf-8"))
    checker = BlockChecker()
    gaps: dict[str, list[tuple[float, float]]] = {}  # Kanal -> Luecken mitten im Programm der bisherigen Quellen
    for step, si in enumerate(todo):
        # Kanaele, die bessere Quellen schon lueckenlos bis zum Ende des Zeitfensters versorgen, gar nicht erst lesen
        wmap = {cid: left for cid, oids in wanted[si].items()
                if (left := [o for o in oids if o not in covered or covered[o] < hi or gaps.get(o)])}
        if not wmap:
            per_source[si] = 0
            continue
        snapshot = dict(covered)  # Abdeckung durch hoeher priorisierte Quellen
        starts: dict[str, dict[int, str]] = {}  # Kanal -> {Startminute: Titel} (Doppel-Eintraege der Quelle)
        # Kanal -> geschriebene Zeitraeume dieser Quelle: manche Quellen (auch Anbieter-EPGs) fuehren zwei versetzte
        # Fassungen desselben Programms - sonst stuenden zwei Sendungen gleichzeitig im EPG
        taken: dict[str, list[tuple[float, float]]] = {}
        written = 0
        seen = [0]
        label = (labels or {}).get(si, f"#{si}")
        prog("build", step / len(todo), label,
             {"step": [step + 1, len(todo)], "scanned": scanned, "written": total, "out_channels": len(out_channels)})
        try:
            size = max(os.path.getsize(source_files[si]), 1)
            with open_xml(source_files[si]) as raw:
                fh = Utf8Reader(raw)

                def read_progress(n: int, step=step, label=label, fh=fh, size=size) -> None:
                    seen[0] = n
                    prog("build", (step + min(fh.position() / size, 1.0)) / len(todo), label,
                         {"scanned": scanned + n, "written": total + written})
                for cid, tag, block, start, stop in timed(scan_programmes(fh, ChannelFilter(wmap), read_progress)):
                    targets = wmap[cid]
                    if start >= hi or stop + max_shift <= lo:
                        continue
                    title: str | None = None  # erst lesen, wenn die Sendung eine Luecke fuellt (meist nicht)
                    prepared = False
                    body: bytes | None = None  # bereinigter Block (Byte-Weg)
                    pieces: list[ET.Element] = []  # angereicherte Elemente (XML-Weg)
                    shown = None
                    for oid in targets:
                        shift = shifts.get(oid, 0)
                        o_start = start + timedelta(seconds=shift) if shift else start
                        o_stop = stop + timedelta(seconds=shift) if shift and stop else stop
                        if (o_stop or o_start) <= lo or o_start >= hi:
                            continue
                        prev = snapshot.get(oid)
                        if prev is not None and o_start < prev and not (o_stop and _in_gap(
                                gaps.get(oid), o_start.timestamp(), o_stop.timestamp())):
                            continue
                        if title is None:
                            title = title_of(block)
                            minute = int(start.timestamp()) // 60
                            title_key = _title_key(title)
                        seen_starts = starts.setdefault(oid, {})
                        if _is_duplicate(seen_starts, minute, title_key):
                            continue  # "14:29 The Iris Affair" zweimal + "14:30 The Iris Affair"
                        span = (o_start.timestamp(), (o_stop or o_start).timestamp())
                        oid_taken = taken.setdefault(oid, [])
                        if _overlaps(oid_taken, *span):
                            continue
                        if not prepared:
                            prepared = True
                            body = _checked(block, checker, compact)
                            if body is None:
                                break  # kaputter Eintrag: fuer keinen Kanal schreiben
                            if transform is not None and _wants(transform, title, block):
                                try:
                                    elem = safe_fromstring(body)
                                    shown = transform(elem, start, stop)
                                    pieces = getattr(transform, "pieces", None) or [elem]
                                    if shown is None and len(pieces) == 1:
                                        pieces = []  # nichts geaendert: Byte-Weg
                                except READ_ERRORS:
                                    pieces = []
                                except Exception:  # noqa: BLE001 - Anreicherung darf nie stoeren
                                    _LOGGER.exception("Programm-Anreicherung fehlgeschlagen - deaktiviert")
                                    transform = None
                                    pieces = []
                        seen_starts[minute] = title_key
                        if shown and enriched is not None:
                            lst = enriched.setdefault(oid, [])
                            if len(lst) < 60:
                                lst.append([int(o_start.timestamp()), str(shown)[:120]])
                        if pieces:
                            for piece in pieces:  # Darts-Session: eine Sendung je Partie
                                piece.set("channel", oid)
                                orig = (piece.get("start"), piece.get("stop")) if shift else None
                                if orig:
                                    _shift_attrs(piece, shift)
                                piece.tail = None
                                # angereicherte Titel (Spielplan-API) koennen verbotene Zeichen enthalten
                                out.write(xml_text(ET.tostring(piece, encoding="unicode")).encode("utf-8"))
                                out.write(b"\n")
                                if orig:
                                    piece.set("start", orig[0])
                                    if orig[1] is not None:
                                        piece.set("stop", orig[1])
                            count = len(pieces)
                        else:
                            values = {b"channel": _attr(oid)}
                            if shift:
                                values[b"start"] = _xmltv_time(o_start).encode()
                                if o_stop:
                                    values[b"stop"] = _xmltv_time(o_stop).encode()
                            head = set_attrs(tag, values)
                            out.write(head)
                            out.write(body[len(tag):] if body.startswith(tag) else body[body.index(b">") + 1:])
                            out.write(b"\n")
                            count = 1
                        written += count
                        pc = per_channel.setdefault(oid, {})
                        pc[si] = pc.get(si, 0) + count
                        insort(oid_taken, span)
                        end = o_stop or o_start
                        if covered.get(oid, end) <= end:
                            covered[oid] = end
        except READ_ERRORS as err:
            _LOGGER.warning("Quelle #%s abgebrochen (%s) - bisherige Programme bleiben erhalten", si, err)
        if step + 1 < len(todo):
            for oid, spans in taken.items():
                prev = snapshot.get(oid)
                begin = prev.timestamp() if prev is not None else lo.timestamp()
                gaps[oid] = _gaps_after(gaps.get(oid) if prev is not None else None, spans, begin,
                                        covered[oid].timestamp())
        per_source[si] = written
        total += written
        scanned += seen[0]
    stats["invalid"] = stats.get("invalid", 0) + checker.bad
    if checker.bad:
        _LOGGER.info("%d fehlerhafte Sendungen in Quellen übersprungen", checker.bad)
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
            out.write(xml_text(ET.tostring(elem, encoding="unicode")).encode("utf-8"))  # Texte aus Kanalnamen
            out.write(b"\n")
            total += 1
            if covered.get(oid, stop) <= stop:
                covered[oid] = stop
    out.write(b"</tv>\n")
    return total


def _wants(transform, title: str, block: bytes) -> bool:
    """Braucht die Anreicherung diese Sendung? Ohne `wants`-Methode: jede (langsamer XML-Weg)."""
    wants = getattr(transform, "wants", None)
    if wants is None:
        return True
    return bool(wants(title, sub_title_of(block)))
