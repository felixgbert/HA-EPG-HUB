"""Senderlogos fuer die Playlist: quadratisch, einheitlich, sauber (keine Home-Assistant-Imports).

Quellen, in dieser Reihenfolge:
  1. tv-logos (github.com/tv-logo/tv-logos): moderne, einheitlich freigestellte Logos je Land
  2. iptv-org (github.com/iptv-org/database): sehr viele Sender, gesucht ueber die EPG-ID oder den Namen
  3. tv-logos ohne Nummer ("Sky Sport 15" -> Sky Sport), bei Events das Logo des Pakets ("DAZN PPV 3" -> DAZN)
  4. das Logo des Anbieters
  5. ein schlichtes Kuerzel-Logo ("SPORT1" -> "S1"), damit jeder Sender ein Bild hat
Jedes Logo wird auf eine quadratische Kachel gesetzt: freigestellt, mittig, mit Rand. Helle Logos bekommen eine dunkle
Kachel, alle anderen eine helle; Logos mit eigener Hintergrundfarbe behalten sie.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from typing import Any

from .lineup import dedupe_key, match_text, tidy

TREE_URL = "https://api.github.com/repos/tv-logo/tv-logos/git/trees/main?recursive=1"
RAW_URL = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/"
IPTV_CHANNELS = "https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv"
IPTV_LOGOS = "https://raw.githubusercontent.com/iptv-org/database/master/data/logos.csv"
SIZE = 256
RENDER_VERSION = 1  # hochzaehlen, wenn sich das Aussehen aendert (alle Logos werden neu gerendert)
MAX_LOGO_BYTES = 3 * 1024 * 1024
STYLES = ("tile", "transparent")

# Land der Playlist -> Ordner bei tv-logos (in dieser Reihenfolge durchsucht)
FOLDERS: dict[str, list[str]] = {
    "de": ["germany", "austria", "switzerland"], "at": ["austria", "germany", "switzerland"],
    "ch": ["switzerland", "germany", "austria"],
    "uk": ["united-kingdom"], "ie": ["ireland", "united-kingdom"], "us": ["united-states"], "ca": ["canada"],
    "es": ["spain"], "fr": ["france"], "it": ["italy"], "nl": ["netherlands"], "be": ["belgium"],
    "pt": ["portugal"], "pl": ["poland"], "tr": ["turkey"], "gr": ["greece"], "au": ["australia"],
    "nz": ["new-zealand"], "br": ["brazil"], "mx": ["mexico"], "ar": ["argentina"], "se": ["nordic"],
    "dk": ["nordic"], "no": ["nordic"], "fi": ["nordic"], "ro": ["romania"], "bg": ["bulgaria"], "hu": ["hungary"],
    "cz": ["czech-republic"], "sk": ["slovakia"], "hr": ["croatia"], "rs": ["serbia"], "si": ["slovenia"],
    "ru": ["russia"], "ua": ["ukraine"], "in": ["india"], "il": ["israel"], "za": ["south-africa"],
    "lu": ["luxembourg"], "mt": ["malta"], "lt": ["lithuania"], "al": ["albania"],
}
_IPTV_CC = {"uk": ["UK", "GB"]}
# Varianten-Woerter in tv-logos-Dateinamen: je spaeter in der Liste, desto weniger bevorzugt
_VARIANTS = ["hd", "uhd", "alt", "alt2", "alt3", "hz", "custom", "light", "dark", "old"]
_CC_TAIL = re.compile(r"-[a-z]{2,3}$")
_PALETTE = ["#1f6feb", "#8250df", "#bf3989", "#cf222e", "#bc4c00", "#4d7c0f", "#0f766e", "#334155"]


def norm_key(name: str) -> str:
    """Vergleichsschluessel wie in der Playlist: "Sky Sport Bundesliga 1 HD" -> "skysportbundesliga1"."""
    return dedupe_key(match_text(tidy(name)))


def _tv_entry(path: str) -> tuple[str, str, int] | None:
    """countries/germany/sky-sport/hd/sky-sport-1-hd-de.png -> (Ordner, Schluessel, Rang der Variante)."""
    parts = path.split("/")
    if len(parts) < 3 or parts[0] != "countries" or not path.endswith(".png"):
        return None
    stem = _CC_TAIL.sub("", parts[-1][:-4])
    words = stem.split("-")
    variant = 0
    while len(words) > 1 and words[-1] in _VARIANTS:
        variant = max(variant, _VARIANTS.index(words.pop()) + 1)
    for folder in parts[2:-1]:  # Unterordner "hd", "custom", "old" (veraltete Logos)
        if folder in _VARIANTS:
            variant = max(variant, _VARIANTS.index(folder) + 1)
    key = re.sub(r"[^a-z0-9]", "", "".join(words))
    return (parts[1], key, variant) if key else None


def build_index(tree: dict[str, Any] | None, channels_csv: str | None, logos_csv: str | None) -> dict[str, Any]:
    """Kompakter Index aus den Rohdaten der beiden Quellen (einmal pro Woche neu)."""
    tv: dict[str, dict[str, tuple[int, str]]] = {}
    for item in (tree or {}).get("tree") or []:
        path = str(item.get("path") or "") if isinstance(item, dict) else ""
        entry = _tv_entry(path)
        if not entry:
            continue
        folder, key, variant = entry
        old = tv.setdefault(folder, {}).get(key)
        if old is None or variant < old[0]:
            tv[folder][key] = (variant, path)
    best: dict[str, tuple[tuple, str]] = {}
    for row in csv.DictReader(io.StringIO(logos_csv or "")):
        fmt = (row.get("format") or "").upper()
        if fmt not in ("PNG", "JPEG", "JPG", "WEBP") or not (row.get("url") or "").startswith("https://"):
            continue
        try:
            w, h = int(row.get("width") or 0), int(row.get("height") or 0)
        except ValueError:
            w = h = 0
        tags = row.get("tags") or ""
        score = (row.get("in_use") == "TRUE", not row.get("feed"), "white" not in tags, min(max(w, h), 800))
        cid = str(row.get("channel") or "")
        if cid and (cid not in best or score > best[cid][0]):
            best[cid] = (score, row["url"])
    ids = {cid.lower(): url for cid, (_, url) in best.items()}
    names: dict[str, dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(channels_csv or "")):
        cid = str(row.get("id") or "")
        if cid not in best or row.get("closed") or row.get("is_nsfw") == "TRUE":
            continue
        cc = str(row.get("country") or "").upper()
        for n in [row.get("name") or "", *(row.get("alt_names") or "").split(";")]:
            key = norm_key(n) if n.strip() else ""
            if key:
                names.setdefault(cc, {}).setdefault(key, best[cid][1])
    return {"tv": {f: {k: p for k, (_, p) in keys.items()} for f, keys in tv.items()}, "ids": ids, "names": names}


def candidates(index: dict[str, Any], cc: str, name: str, epg_id: str, provider_icon: str, *,
               event: bool = False, family: str = "") -> list[str]:
    """Logo-Adressen fuer einen Sender, beste zuerst (siehe Modul-Beschreibung)."""
    tv, ids, names = index.get("tv") or {}, index.get("ids") or {}, index.get("names") or {}
    folders = [*FOLDERS.get(cc, []), "international"]
    key = norm_key(name)
    out: list[str] = []

    def tv_hit(k: str) -> None:
        for f in folders:
            if k and (p := (tv.get(f) or {}).get(k)):
                out.append(RAW_URL + p)
                return

    if not event:
        tv_hit(key)
        if epg_id and (url := ids.get(epg_id.lower())):
            out.append(url)
        for code in _IPTV_CC.get(cc, [cc.upper()]):
            if url := (names.get(code) or {}).get(key):
                out.append(url)
    stripped = re.sub(r"\d+$", "", key)
    if stripped != key:
        tv_hit(stripped)
    if family:
        tv_hit(re.sub(r"[^a-z0-9]", "", family.lower()))
    if provider_icon.startswith(("http://", "https://")):
        out.append(provider_icon)
    return list(dict.fromkeys(out))


def file_name(source: str, style: str) -> str:
    return hashlib.sha1(f"{RENDER_VERSION}|{style}|{source}".encode()).hexdigest()[:24] + ".png"


def _hex(color: str) -> tuple[int, int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16), 255


def render(data: bytes, style: str = "tile", size: int = SIZE) -> bytes:
    """Bild (PNG, JPEG, WebP ...) -> quadratisches PNG. Wirft ValueError bei kaputten oder zu grossen Bildern."""
    from PIL import Image, ImageChops, ImageDraw, UnidentifiedImageError

    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 25_000_000:
            raise ValueError("Bild zu gross")
        im.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as err:
        raise ValueError(str(err)) from None
    im = im.convert("RGBA")
    alpha = im.getchannel("A")
    bbox = alpha.point(lambda a: 255 if a > 10 else 0).getbbox()
    if not bbox:
        raise ValueError("leeres Bild")
    im = im.crop(bbox)
    bg: tuple[int, int, int, int] | None = None
    if im.getchannel("A").getextrema()[0] > 245:  # undurchsichtig: Hintergrundfarbe aus den Ecken
        rgb = im.convert("RGB")
        corners = [rgb.getpixel(p) for p in ((0, 0), (rgb.width - 1, 0), (0, rgb.height - 1),
                                              (rgb.width - 1, rgb.height - 1))]
        if max(max(c) - min(c) for c in zip(*corners)) < 24:  # alle Ecken gleich: das ist der Hintergrund
            bg = (*(sum(c) // 4 for c in zip(*corners)), 255)
            diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg[:3])).convert("L")
            inner = diff.point(lambda v: 255 if v > 28 else 0).getbbox()
            if inner:
                im = im.crop(inner)
    if style == "transparent":
        fill = (0, 0, 0, 0)
    elif bg is not None:
        fill = bg
    else:  # freigestellt: helle Logos (weisse Schrift) auf dunkel, alle anderen auf hell
        small = im.resize((32, max(1, round(32 * im.height / im.width))))
        px = [p for p in small.getdata() if p[3] > 128]
        lum = sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b, _ in px) / (255 * len(px)) if px else 0
        fill = _hex("#1b2230") if lum > 0.78 else (255, 255, 255, 255)
    canvas = Image.new("RGBA", (size, size), fill)
    # breite Logos duerfen breiter werden als hohe hoch - sonst wirken Schriftzuege ("sky sport 1") winzig
    wide, high = (0.84, 0.74) if style == "tile" else (0.96, 0.9)
    scale = min(size * wide / im.width, size * high / im.height)
    logo = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    if style == "tile":
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=round(size * 0.16), fill=255)
        canvas.putalpha(ImageChops.multiply(canvas.getchannel("A"), mask))
    buf = io.BytesIO()
    canvas.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def initials(name: str) -> str:
    """"Das Erste" -> "DE", "SPORT1" -> "SPORT1", "Sky Sport Bundesliga 1" -> "SSB1"."""
    words = [w for w in re.split(r"[\s\-_.:|/]+", name) if w and re.search(r"\w", w)]
    if len(words) == 1 or len(name) <= 6:
        return name.replace(" ", "")[:6].upper()
    out = "".join(w if w.isdigit() else w[0] for w in words[:4])
    return out[:5].upper()


def monogram(name: str, style: str = "tile", size: int = SIZE) -> bytes:
    """Schlichte Kachel mit Kuerzel fuer Sender ohne jedes Logo."""
    from PIL import Image, ImageChops, ImageDraw, ImageFont

    color = _hex(_PALETTE[int(hashlib.sha1(name.encode()).hexdigest(), 16) % len(_PALETTE)])
    canvas = Image.new("RGBA", (size, size), color)
    draw = ImageDraw.Draw(canvas)
    text = initials(name) or "TV"
    for frac in (0.4, 0.32, 0.26, 0.2, 0.16):
        try:
            font = ImageFont.load_default(size=round(size * frac))
        except TypeError:  # sehr altes Pillow: nur die kleine Bitmap-Schrift
            font = ImageFont.load_default()
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        if right - left <= size * 0.82:
            break
    draw.text(((size - (right - left)) / 2 - left, (size - (bottom - top)) / 2 - top), text, font=font,
              fill=(255, 255, 255, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=round(size * 0.16), fill=255)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel("A"), mask))
    buf = io.BytesIO()
    canvas.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def dump(index: dict[str, Any]) -> str:
    return json.dumps(index, separators=(",", ":"), ensure_ascii=False)
