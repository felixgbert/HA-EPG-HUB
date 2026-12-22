"""Sicherheits-Helfer (keine Home-Assistant-Imports)."""
from __future__ import annotations

import hmac
import re
from urllib.parse import urlparse

_SECRET_QS = re.compile(r"(?i)\b(username|user|password|pass|pwd|token|key|api_key|apikey|secret)=[^&\s'\"<>]+")
_USERINFO = re.compile(r"(?i)(https?://)[^/\s@]+@")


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
