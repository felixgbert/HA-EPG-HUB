"""Schneller Stream-Scanner fuer XMLTV-Programme.

Warum kein XML-Parser? Eine grosse Quelle hat Millionen <programme>-Eintraege, von denen meist nur ein kleiner Teil
gebraucht wird. Ein Parser baut fuer jeden Eintrag einen Objektbaum (~30-50 us), der Scanner sucht nur nach
`<programme` / `</programme>` (C-Geschwindigkeit) und liest die Attribute des oeffnenden Tags. Nicht benoetigte
Eintraege kosten damit fast nichts, benoetigte werden als Bytes weitergereicht.

Sicherheit: Der Scanner wertet keine DTD und keine Entities aus. Bloecke, die ins Ausgabe-EPG geschrieben werden,
prueft `BlockChecker` mit expat - als Fragmente nach einem eigenen <tv>-Starttag. Eine DOCTYPE-Deklaration ist
dort syntaktisch unmoeglich, also gibt es weder Entity-Expansion (Billion Laughs) noch externe Entities.
Kaputte Bloecke werden einzeln uebersprungen statt die ganze Quelle abzubrechen.
"""
from __future__ import annotations

import codecs
import html
import re
from collections.abc import Callable, Iterator
from xml.parsers import expat

CHUNK = 4 << 20  # Lesegroesse
MAX_TAG = 64 << 10  # laengeres oeffnendes Tag = kaputt
MAX_BLOCK = 4 << 20  # laengerer Programm-Eintrag = kaputt (schuetzt den Speicher)
JUMP_WINDOW = 32 << 10  # so weit wird hinter einer fremden Sendung nach dem Ende ihres Kanal-Blocks gesucht
_START = b"<programme"
_END = b"</programme>"
# Oeffnendes Tag; '>' in Attributwerten ist erlaubt, daher Werte in Anfuehrungszeichen als Ganzes
# possessiv (++ / *+): kein Zurueckverfolgen, auch nicht bei kaputten Tags
_OPEN = re.compile(rb"<programme(?=[\s/>])(?:[^>\"']++|\"[^\"]*+\"|'[^']*+')*+>")
_ATTR = re.compile(rb"(?<![\w.:-])(channel|start|stop)\s*=\s*(?:\"[^\"]*\"|'[^']*')")
_DECL = re.compile(rb"^\s*<\?xml[^>]*?encoding\s*=\s*[\"']([A-Za-z0-9._-]+)")
_UTF8 = {"utf-8", "utf8", "us-ascii", "ascii"}


class Utf8Reader:
    """Liefert den Dateiinhalt immer als UTF-8 (Quellen mit encoding="ISO-8859-1" o. ae. werden umkodiert)."""

    def __init__(self, raw) -> None:
        self._raw = raw
        first = raw.read(CHUNK)
        self.encoding = _detect(first)
        self._dec = None
        if self.encoding not in _UTF8:
            try:
                self._dec = codecs.getincrementaldecoder(self.encoding)("replace")
            except LookupError:
                self.encoding = "utf-8"
        self._pending: bytes | None = self._convert(first, not first)

    def _convert(self, data: bytes, final: bool) -> bytes:
        if self._dec is None:
            return data
        return self._dec.decode(data, final).encode("utf-8")

    def read(self, n: int = CHUNK) -> bytes:
        if self._pending is not None:
            data, self._pending = self._pending, None
            return data
        data = self._raw.read(n)
        return self._convert(data, not data)

    def position(self) -> int:
        return self._raw.position() if hasattr(self._raw, "position") else 0


def _detect(head: bytes) -> str:
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8"
    m = _DECL.match(head[:512])
    return m.group(1).decode("ascii").lower() if m else "utf-8"


_CHANNEL = re.compile(rb"(?<![\w.:-])channel\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_MISS = object()


class ChannelFilter:
    """Rohwert des channel-Attributs -> Kanal-ID in Kleinbuchstaben, wenn sie in `ids` steht, sonst None.
    Jeder Rohwert wird nur einmal dekodiert (eine Quelle hat ~100 Sendungen je Kanal)."""

    def __init__(self, ids) -> None:
        self.ids = ids
        self.memo: dict[bytes, str | None] = {}

    def resolve(self, raw: bytes) -> str | None:
        text = raw.decode("utf-8", "replace").strip()
        key = (html.unescape(text) if "&" in text else text).lower()
        hit = self.memo[raw] = key if key in self.ids else None
        return hit


def scan_programmes(fh, wanted: ChannelFilter,
                    progress: Callable[[int], None] | None = None) -> Iterator[tuple[str, bytes, bytes]]:
    """-> (Kanal-ID, oeffnendes Tag, kompletter Block) fuer jedes <programme> eines gesuchten Kanals, in
    Datei-Reihenfolge. Alle anderen werden nur uebersprungen (kein Kopieren, kein Dekodieren).
    `progress(n)`: nach jedem gelesenen Block der Datei, n = bisher gesehene Sendungen (auch fremde)."""
    buf = b""
    pos = 0
    eof = False
    seen = 0
    start_len = len(_START)
    memo_get = wanted.memo.get
    channel_search = _CHANNEL.search
    open_match = _OPEN.match
    jump = True  # Spruenge ueber ganze Bloecke fremder Kanaele (Quellen sind fast immer nach Kanal sortiert)
    jumps = misses = 0
    while True:
        i = buf.find(_START, pos)
        if i < 0:
            if eof:
                return
            buf, pos = buf[max(pos, len(buf) - start_len):], 0  # angeschnittenes "<progr" behalten
        else:
            m = open_match(buf, i)
            if m is None:
                if eof or len(buf) - i > MAX_TAG or (len(buf) > i + start_len and buf[i + start_len] not in
                                                     b" \t\r\n/>"):
                    pos = i + start_len  # "<programmes" o. ae. oder kaputtes Tag
                    continue
                buf, pos = buf[i:], 0  # Tag geht ueber das Puffer-Ende: nachladen
            else:
                tag_end = m.end()
                seen += 1
                c = channel_search(buf, i, tag_end)
                if c is None:
                    pos = tag_end
                    continue
                raw = c.group(1) if c.group(1) is not None else c.group(2)
                key = memo_get(raw, _MISS)
                if key is _MISS:
                    key = wanted.resolve(raw)
                if key is None:
                    pos = tag_end  # fremder Kanal: bis zum naechsten "<programme" springen
                    if jump:
                        skip = _run_end(buf, tag_end, c.group(0))
                        if skip is None:
                            misses += 1
                            if misses > 20 and misses > jumps:
                                jump = False  # nach Zeit sortierte Datei: Springen lohnt nicht
                        elif skip[1]:
                            pos = skip[0]
                            seen += skip[1]
                            jumps += 1
                    continue
                tag = m.group(0)
                if tag.endswith(b"/>"):  # <programme ... /> ohne Inhalt
                    pos = tag_end
                    yield key, tag, tag
                    continue
                j = buf.find(_END, tag_end)
                if j >= 0:
                    pos = j + len(_END)
                    yield key, tag, buf[i:pos]
                    continue
                if eof or len(buf) - i > MAX_BLOCK:
                    pos = tag_end  # unvollstaendig oder riesig: ueberspringen
                    continue
                buf, pos = buf[i:], 0  # Block geht ueber das Puffer-Ende: nachladen
        chunk = fh.read(CHUNK)
        if chunk:
            buf += chunk
        else:
            eof = True
        if progress is not None:
            progress(seen)


def _run_end(buf: bytes, frm: int, needle: bytes) -> tuple[int, int] | None:
    """Ende des Blocks aufeinanderfolgender Sendungen mit demselben channel-Attribut `needle` ab `frm`.

    Sucht das letzte Vorkommen von `needle` in einem kleinen Fenster (gemessen schneller als grosse oder
    wachsende Fenster: lange Bloecke werden in mehreren Spruengen genommen). Gueltig nur, wenn dazwischen
    ausschliesslich Sendungen dieses Kanals liegen: Anzahl "<programme" == Anzahl `needle`.
    -> (Position hinter dem letzten Vorkommen, Anzahl uebersprungener Sendungen); (frm, 0), wenn im Fenster
    keine weitere Sendung dieses Kanals liegt; None, wenn die Probe nicht aufgeht (andere Kanaele dazwischen)."""
    last = buf.rfind(needle, frm, min(len(buf), frm + JUMP_WINDOW))
    if last < 0:
        return frm, 0
    n = buf.count(_START, frm, last)
    if not n or buf.count(needle, frm, last + len(needle)) != n:
        return None
    return last + len(needle), n


_CH_START = b"<channel"
_CH_END = b"</channel>"
_CH_OPEN = re.compile(rb"<channel(?=[\s/>])(?:[^>\"']++|\"[^\"]*+\"|'[^']*+')*+>")


def scan_channels(fh, stop_after: int | None = None) -> Iterator[bytes]:
    """-> kompletter <channel>-Block, in Datei-Reihenfolge. Sendungen werden nur gezaehlt.

    `stop_after`: Folgen nach dem letzten Kanal mehr als so viele Sendungen, ist die Kanalliste zu Ende (meist
    stehen alle Kanaele vorn). Stand vor einem Kanal schon eine Sendung, ist die Datei verschachtelt (Kanal,
    dessen Sendungen, naechster Kanal …) - dann wird bis zum Ende gelesen."""
    buf = b""
    pos = 0
    eof = False
    since = 0  # Sendungen seit dem letzten Kanal
    interleaved = False
    found = False
    keep = len(_CH_START)
    while True:
        i = buf.find(_CH_START, pos)
        if i < 0:
            cut = max(pos, len(buf) - keep)
            since += buf.count(_START, pos, cut)
            if eof or (stop_after is not None and found and not interleaved and since > stop_after):
                return
            buf, pos = buf[cut:], 0
        else:
            since += buf.count(_START, pos, i)
            m = _CH_OPEN.match(buf, i)
            if m is None:
                if eof or len(buf) - i > MAX_TAG or (len(buf) > i + keep and buf[i + keep] not in b" \t\r\n/>"):
                    pos = i + keep
                    continue
                buf, pos = buf[i:], 0
            else:
                if m.group(0).endswith(b"/>"):
                    end = m.end()
                else:
                    j = buf.find(_CH_END, m.end())
                    end = j + len(_CH_END) if j >= 0 else -1
                if end >= 0:
                    if since:
                        interleaved = True  # Kanal nach Sendungen
                    since = 0
                    found = True
                    pos = end
                    yield buf[i:end]
                    continue
                if eof or len(buf) - i > MAX_BLOCK:
                    pos = m.end()
                    continue
                buf, pos = buf[i:], 0
        chunk = fh.read(CHUNK)
        if chunk:
            buf += chunk
        else:
            eof = True


_START_ATTR = re.compile(rb"(?<![\w.:-])start\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_STOP_ATTR = re.compile(rb"(?<![\w.:-])stop\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


# uebliche Schreibweise - eine Suche statt zwei (wird fuer jede Sendung jeder Quelle gebraucht)
_BOTH = re.compile(rb"^<programme\s+(?:channel=\"[^\"]*\"\s+)?start=\"([^\"]*)\"\s+stop=\"([^\"]*)\"")


def tag_times(tag: bytes) -> tuple[bytes | None, bytes | None]:
    """-> (start, stop) als Rohwerte aus dem oeffnenden Tag."""
    m = _BOTH.match(tag)
    if m:
        return m.groups()
    m = _START_ATTR.search(tag)
    start = (m.group(1) if m.group(1) is not None else m.group(2)) if m else None
    m = _STOP_ATTR.search(tag)
    stop = (m.group(1) if m.group(1) is not None else m.group(2)) if m else None
    return start, stop


def _text_re(tag: str) -> re.Pattern:
    return re.compile(rb"<" + tag.encode() + rb"(?=[\s>])[^>]*(?<!/)>(.*?)</" + tag.encode() + rb">", re.S)


_TITLE = _text_re("title")
_SUB = _text_re("sub-title")


def _text(rx: re.Pattern, block: bytes) -> str:
    m = rx.search(block)
    if not m:
        return ""
    raw = m.group(1)
    if raw.startswith(b"<![CDATA[") and raw.endswith(b"]]>"):
        return raw[9:-3].decode("utf-8", "replace").strip()
    text = raw.decode("utf-8", "replace")
    return (html.unescape(text) if "&" in text else text).strip()


def title_of(block: bytes) -> str:
    return _text(_TITLE, block)


def sub_title_of(block: bytes) -> str:
    return _text(_SUB, block)


# ---------- Ausgabe: Block bereinigen, verkleinern, pruefen ----------
_WS = re.compile(rb">\s+<")
# in XML 1.0 verboten: Steuerzeichen (ausser Tab/LF/CR) und U+FFFE/U+FFFF
_CTRL = bytes(c for c in range(32) if c not in (9, 10, 13))
_NONCHAR = re.compile(rb"\xef\xbf[\xbe\xbf]")
_BAD_AMP = re.compile(rb"&(?!(?:amp|lt|gt|quot|apos|#[0-9]{1,7}|#x[0-9a-fA-F]{1,6});)")
# Player zeigen nur eine Altersfreigabe - US-Quellen liefern 10+ je Film (ein Fuenftel der EPG-Groesse).
# (Bilder bleiben unangetastet: <icon> kann auch in <rating>/<actor> stecken, das Poster darf nie wegfallen.)
_RATING = re.compile(rb"<rating(?=[\s/>])[^>]*?(?:/>|>.*?</rating>)", re.S)


def clean_block(block: bytes, compact: bool) -> bytes:
    """Verbotene Zeichen entfernen, undefinierte Entities ('&nbsp;') maskieren; `compact`: Einrueckungen und
    weitere Altersfreigaben weglassen (inhaltlich gleich, deutlich kleiner)."""
    block = block.translate(None, _CTRL)  # C-Schleife, deutlich schneller als eine Regex-Suche
    if b"\xef\xbf" in block:
        block = _NONCHAR.sub(b"", block)
    if b"&" in block:
        block = _BAD_AMP.sub(b"&amp;", block)
    if compact and (b"\n" in block or b"> " in block):
        block = _WS.sub(b"><", block)
        if block.count(b"<rating") > 1:
            found = list(_RATING.finditer(block))
            for m in reversed(found[1:]):
                block = block[:m.start()] + block[m.end():]
    return block


def set_attrs(tag: bytes, values: dict[bytes, bytes]) -> bytes:
    """Attribute channel/start/stop im oeffnenden Tag ersetzen (Werte bereits XML-maskiert)."""
    def rep(m: re.Match) -> bytes:
        v = values.get(m.group(1))
        return m.group(1) + b'="' + v + b'"' if v is not None else m.group(0)
    return _ATTR.sub(rep, tag)


class BlockChecker:
    """Prueft Bloecke mit expat auf Wohlgeformtheit, bevor sie ins EPG kommen (ein kaputter Eintrag wuerde sonst
    das ganze EPG im Player unbrauchbar machen)."""

    def __init__(self) -> None:
        self.bad = 0
        self._new()

    def _new(self) -> None:
        self._p = expat.ParserCreate("UTF-8")
        if hasattr(self._p, "SetReparseDeferralEnabled"):  # Fehler sofort melden, nicht erst beim naechsten Block
            self._p.SetReparseDeferralEnabled(False)
        self._p.Parse(b"<tv>", False)

    def ok(self, block: bytes) -> bool:
        try:
            self._p.Parse(block, False)
            return True
        except expat.ExpatError:
            self.bad += 1
            self._new()
            return False
