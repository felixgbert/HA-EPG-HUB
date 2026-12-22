"""Eigene Player-Zugaenge je Land bzw. nur fuer Filme und Serien (ohne Home Assistant, testbar)."""
from __future__ import annotations

from typing import Any

VOD_SCOPE = "vod"


def split_user(username: str, countries: list[str]) -> tuple[str, str]:
    """Eigener Zugang je Land: "epghub-ab12cd-de" -> ("epghub-ab12cd", "de"), "...-vod" -> nur Filme und Serien.
    Viele Player zeigen je Zugang eine eigene (aufklappbare) Ueberschrift - so steht jedes Land fuer sich."""
    base, sep, suffix = username.rpartition("-")
    if sep and base and (suffix == VOD_SCOPE or suffix in countries):
        return base, suffix
    return username, ""


def live_categories(data: dict[str, Any], scope: str) -> list[dict[str, Any]]:
    live = data.get("live") or {}
    if scope == VOD_SCOPE:
        return []
    cats = live.get("categories", [])
    if not scope:
        return cats
    cat_cc = live.get("cat_cc") or {}
    return [c for c in cats if cat_cc.get(str(c["category_id"])) == scope]


def live_streams(data: dict[str, Any], scope: str) -> list[dict[str, Any]]:
    live = data.get("live") or {}
    if scope == VOD_SCOPE:
        return []
    if not scope:
        return live.get("streams", [])
    allowed = {str(c["category_id"]) for c in live_categories(data, scope)}
    return [s for s in live.get("streams", []) if str(s["cat"]) in allowed]


def with_vod(scope: str) -> bool:
    return scope in ("", VOD_SCOPE)
