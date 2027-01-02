"""Schutz vor Teil-Listen: liefert der Anbieter ploetzlich nur einen Bruchteil, bleibt der gespeicherte Stand.
(keine HA-Imports)

Bleibt es dabei, gilt die kleinere Liste nach HOLD Sekunden trotzdem - dann hat der Anbieter wirklich aufgeraeumt.
"""
from __future__ import annotations

import hashlib
from typing import Any

MIN_BEFORE = 200  # kleinere Listen schwanken stark
MIN_SHARE = 0.5  # weniger als die Haelfte gilt als Stoerung
HOLD = 24 * 3600


def account_key(server: str, username: str) -> str:
    """Kennung des Kontos ohne Klartext: nach einem Anbieterwechsel ist eine andere Groesse normal."""
    return hashlib.sha256(f"{server}|{username}".encode()).hexdigest()[:16]


def keep_old(state: dict[str, Any], key: str, account: str, before: int, now_count: int, now: float) -> bool:
    """True = neue Liste verwerfen. state (speicherbar) merkt sich je Liste Konto und Beginn der Stoerung."""
    old = state.get(key) or {}
    same = old.get("account", account) == account
    if same and before >= MIN_BEFORE and now_count < before * MIN_SHARE:
        since = old.get("since")
        since = now if since is None or since > now else since
        if now - since < HOLD:
            state[key] = {"account": account, "since": since}
            return True
    state[key] = {"account": account}
    return False
