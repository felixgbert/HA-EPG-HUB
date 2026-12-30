"""Sicherheits-Helfer (keine Home-Assistant-Imports)."""
from __future__ import annotations

import hmac
import json
import re
from itertools import islice
from typing import Any, TextIO
from urllib.parse import urlparse

_SECRET_QS = re.compile(r"(?i)\b(username|user|password|pass|pwd|token|key|api_key|apikey|secret)=[^&\s'\"<>]+")
_USERINFO = re.compile(r"(?i)(https?://)[^/\s@]+@")


_JSON_CHUNK = 2000


def dump_json(data: Any, fh: TextIO) -> None:
    """Grosse Listen und Woerterbuecher in Stuecken schreiben. json.dump() laeuft komplett in Python (rund viermal
    langsamer), json.dumps() auf einmal braeuchte den ganzen Text im Speicher."""
    if isinstance(data, dict) and len(data) <= 64:
        fh.write("{")
        for n, (key, value) in enumerate(data.items()):
            fh.write(("," if n else "") + _dumps({key: 0})[1:-2])
            dump_json(value, fh)
        fh.write("}")
    elif isinstance(data, (dict, list)) and len(data) > _JSON_CHUNK:
        is_dict = isinstance(data, dict)
        items = iter(data.items() if is_dict else data)
        fh.write("{" if is_dict else "[")
        first = True
        while part := list(islice(items, _JSON_CHUNK)):
            fh.write(("" if first else ",") + _dumps(dict(part) if is_dict else part)[1:-1])
            first = False
        fh.write("}" if is_dict else "]")
    else:
        fh.write(_dumps(data))


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def redact_text(text: str) -> str:
    """Zugangsdaten aus beliebigem Text entfernen (Fehlermeldungen, Logs)."""
    return _SECRET_QS.sub(r"\1=***", _USERINFO.sub(r"\1***@", str(text)))


def redact_url(url: str) -> str:
    """URL als Label: nur Schema, Host, Port, Pfad - nie Query oder Userinfo."""
    if url.startswith("/"):
        return url
    try:
        p = urlparse(url)
        port = f":{p.port}" if p.port else ""
        return f"{p.scheme}://{p.hostname or '?'}{port}{p.path}" + ("?***" if p.query else "")
    except ValueError:
        return "<ungueltige-url>"


def describe_error(err: BaseException) -> str:
    """Fehlertext ohne URL. aiohttp-Fehler enthalten sonst die komplette URL inkl. Passwort."""
    status = getattr(err, "status", None)
    if isinstance(status, int):
        return f"HTTP {status}"
    return redact_text(f"{type(err).__name__}: {err}")


def token_matches(expected: str, given: str) -> bool:
    """Zeitkonstanter Vergleich, auch fuer Nicht-ASCII-Eingaben (compare_digest(str) wuerde dort crashen)."""
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8", "replace"))


def is_proxy_url(url: str) -> bool:
    """HTTP-Proxy "http://host:port" (optional mit Benutzer:Passwort@) - aiohttp kann nur HTTP-Proxys."""
    try:
        p = urlparse(url)
        return p.scheme == "http" and bool(p.hostname) and p.port is not None and p.path in ("", "/")
    except ValueError:
        return False


def is_valid_source(line: str) -> bool:
    if line.startswith("/"):
        return True
    try:
        p = urlparse(line)
        return p.scheme in ("http", "https") and bool(p.hostname)
    except ValueError:
        return False
