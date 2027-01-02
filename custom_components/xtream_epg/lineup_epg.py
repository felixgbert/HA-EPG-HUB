"""EPG nur fuer die Sender der kuratierten Playlist (keine Home-Assistant-Imports).

Das grosse EPG enthaelt jeden Sender der gewaehlten Laender-Kategorien - auch Doppelte aus anderen Paketen und Sender,
die gar nicht in der Playlist stehen. Der Player bekommt stattdessen eine eigene Datei: genau ein <channel> je
Playlist-Sender (mit dem Namen aus der Playlist) und nur dessen Sendungen. Dazu ein kleiner Index
(Start, Ende, Position in der Datei), aus dem Home Assistant das Kurz-EPG (get_short_epg) selbst beantwortet,
statt den Anbieter zu fragen - der kennt das zugeordnete EPG nicht.
"""
from __future__ import annotations

import base64
import json
import os
import uuid
from array import array
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from defusedxml import ElementTree as DET

from .scan import ChannelFilter, Utf8Reader, scan_programmes, tag_times
from .util import dump_json
from .xmltv import _DualWriter, _xmltv_time, open_xml, parse_time, xml_text

_HEAD = b'<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Xtream IPTV Hub (Playlist)">\n'
DESC_MAX = 2000


Index = dict[str, array]  # EPG-ID (klein) -> flach [Start, Ende, Position, Laenge, Start, ...] (wenig Speicher)


def _programme(cid: str, item: tuple) -> bytes:
    """Selbst erzeugte Sendung (Event-Name): (start, stop, titel, untertitel, beschreibung[, kategorie])."""
    start, stop, title, sub, desc, *rest = item
    parts = [f'<programme start="{_xmltv_time(start)}" stop="{_xmltv_time(stop)}" channel={quoteattr(xml_text(cid))}>',
             f'<title lang="de">{escape(xml_text(title))}</title>']
    if sub:
        parts.append(f'<sub-title lang="de">{escape(xml_text(sub))}</sub-title>')
    if desc:
        parts.append(f'<desc lang="de">{escape(xml_text(desc))}</desc>')
    if rest and rest[0]:
        parts.append(f'<category lang="de">{escape(xml_text(rest[0]))}</category>')
    return ("".join(parts) + "</programme>").encode()


def write(src: str, dst: str, channels: list[tuple[str, str, str]],
          extra: dict[str, list[tuple]] | None = None) -> Index:
    """channels: [(EPG-Kanal-ID, Name, Logo-URL)] in Playlist-Reihenfolge, jede ID einmal.
    extra: EPG-Kanal-ID -> selbst erzeugte Sendungen (Events aus dem aktuellen Namen).
    Schreibt dst und dst.gz (aiohttp liefert die .gz-Datei aus, wenn der Player gzip versteht) und gibt den Index
    zurueck (Zeiten als Unix-Sekunden)."""
    ids = {cid.lower(): cid for cid, _, _ in channels}
    rows: dict[str, list[tuple[int, int, int, int]]] = {}
    suffix = f".{uuid.uuid4().hex[:8]}.tmp"
    tmp, gz_tmp = dst + suffix, dst + ".gz" + suffix
    try:
        with _DualWriter(tmp, gz_tmp) as both:
            pos = 0

            def out(data: bytes) -> None:
                nonlocal pos
                both.write(data)
                pos += len(data)

            out(_HEAD)
            for cid, name, icon in channels:
                parts = [f"<channel id={quoteattr(xml_text(cid))}><display-name>{escape(xml_text(name))}</display-name>"]
                if icon.lower().startswith(("http://", "https://")):
                    parts.append(f"<icon src={quoteattr(xml_text(icon))}/>")
                out(("".join(parts) + "</channel>\n").encode())
            if os.path.isfile(src):
                with open_xml(src) as fh:
                    for key, tag, block in scan_programmes(Utf8Reader(fh), ChannelFilter(ids)):
                        start_b, stop_b = tag_times(tag)
                        start = parse_time(start_b.decode() if start_b else None)
                        stop = parse_time(stop_b.decode() if stop_b else None)
                        if start is None:
                            continue
                        rows.setdefault(key, []).append(
                            (int(start.timestamp()), int((stop or start).timestamp()), pos, len(block)))
                        out(block + b"\n")
            for cid, items in (extra or {}).items():
                for item in items:
                    block = _programme(cid, item)
                    rows.setdefault(cid.lower(), []).append(
                        (int(item[0].timestamp()), int(item[1].timestamp()), pos, len(block)))
                    out(block + b"\n")
            out(b"</tv>\n")
        os.replace(gz_tmp, dst + ".gz")
        os.replace(tmp, dst)
    finally:
        for leftover in (tmp, gz_tmp):
            if os.path.exists(leftover):
                os.remove(leftover)
    index = {k: array("q", [n for r in sorted(v) for n in r]) for k, v in rows.items()}
    write_index(dst + ".idx.json", index)
    return index


def write_index(path: str, index: Index) -> None:
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        dump_json({k: v.tolist() for k, v in index.items()}, fh)
    os.replace(tmp, path)


def read_index(path: str) -> Index:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    try:
        return {str(k): array("q", v) for k, v in data.items() if isinstance(v, list) and len(v) % 4 == 0}
    except (TypeError, OverflowError):
        return {}


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def listings(path: str, flat: array, *, now: float, limit: int | None, epg_id: str, stream_id: int,
             archive_days: int, tz: Any) -> list[dict[str, Any]]:
    """Antwort im Format des Xtream-Kurz-EPG: limit=None -> alle Sendungen (get_simple_data_table),
    sonst die naechsten `limit` ab jetzt (get_short_epg). Titel und Beschreibung sind Base64 wie beim Anbieter."""
    rows = [tuple(flat[i:i + 4]) for i in range(0, len(flat), 4)]
    pick = rows if limit is None else [r for r in rows if r[1] > now][:limit]
    result: list[dict[str, Any]] = []
    if not pick:
        return result
    with open(path, "rb") as fh:
        for start, stop, off, length in pick:
            fh.seek(off)
            try:
                elem = DET.fromstring(fh.read(length))
            except Exception:  # noqa: BLE001 - Datei wurde zwischendurch neu geschrieben
                continue
            if (elem.get("channel") or "").strip().lower() != xml_text(epg_id).strip().lower():
                continue  # Datei gerade ersetzt, der Index zeigt noch auf die alte: nie das Programm eines anderen
            title = (elem.findtext("title") or "").strip()
            desc = (elem.findtext("desc") or "").strip()[:DESC_MAX]
            s_local = datetime.fromtimestamp(start, tz or timezone.utc)
            e_local = datetime.fromtimestamp(stop, tz or timezone.utc)
            item = {
                "id": f"{stream_id}{start}", "epg_id": epg_id, "title": _b64(title), "lang": elem.get("lang", "") or "",
                "start": s_local.strftime("%Y-%m-%d %H:%M:%S"), "end": e_local.strftime("%Y-%m-%d %H:%M:%S"),
                "description": _b64(desc), "channel_id": epg_id, "start_timestamp": str(start),
                "stop_timestamp": str(stop), "stream_id": str(stream_id),
            }
            if limit is None:
                item["now_playing"] = int(start <= now < stop)
                item["has_archive"] = int(bool(archive_days) and stop <= now and now - start <= archive_days * 86400)
            result.append(item)
    return result
