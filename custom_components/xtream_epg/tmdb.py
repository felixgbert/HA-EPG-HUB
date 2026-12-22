"""Serien aus Sammelkategorien ("DE 4K") per TMDB ihrem Streaming-Dienst zuordnen (Netflix, Apple TV+ ...).

Mit eigenem TMDB-Schluessel (v3-API-Key oder v4-Lesetoken): Titel suchen, dann die Abo-Anbieter ("flatrate") im
Land der Sprache abfragen. Ergebnisse landen in einem Zwischenspeicher: Treffer 180 Tage, ohne Treffer 30 Tage.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)
API = "https://api.themoviedb.org/3"
HIT_DAYS = 180
MISS_DAYS = 30
MAX_PER_RUN = 600  # Abfragen je Lauf (je Titel 1-3) - der Rest folgt beim naechsten
PARALLEL = 4
REGION = {"DE": "DE", "EN": "US", "ES": "ES", "FR": "FR", "IT": "IT", "TR": "TR", "NL": "NL", "PT": "PT",
          "PL": "PL", "AR": "AE", "LATAM": "MX"}
LANGUAGE = {"DE": "de-DE", "ES": "es-ES", "FR": "fr-FR", "IT": "it-IT", "TR": "tr-TR"}


class TmdbAuthError(Exception):
    """Schluessel ungueltig (HTTP 401) - weitere Abfragen sinnlos."""


def auth(key: str) -> tuple[dict[str, str], dict[str, str]]:
    """-> (Header, Parameter): v4-Lesetoken (JWT) als Bearer, v3-Key als api_key."""
    key = key.strip()
    if key.startswith("eyJ"):
        return {"Authorization": f"Bearer {key}", "Accept": "application/json"}, {}
    return {"Accept": "application/json"}, {"api_key": key}


def fresh(entry: dict[str, Any] | None, now: float) -> bool:
    if not isinstance(entry, dict):
        return False
    days = HIT_DAYS if entry.get("s") else MISS_DAYS
    return now - float(entry.get("t") or 0) < days * 86400


def pick_service(providers: list[dict[str, Any]], brand) -> str:
    """Erster Abo-Anbieter (nach TMDB-Rangfolge), der einer bekannten Dienst-Gruppe entspricht. `brand(name)` ->
    (Gruppe, Rang) oder None (lineup._vod_brand); Sammelgruppen ("Sammlung", "Kino" ...) zaehlen nicht."""
    for p in sorted((p for p in providers if isinstance(p, dict)), key=lambda p: p.get("display_priority") or 999):
        hit = brand(str(p.get("provider_name") or ""))
        if hit and hit[0] not in GENERIC:
            return hit[0]
    return ""


GENERIC = {"Kino", "Sammlung", "Kinder", "Dokus", "Reality-TV", "Anime", "Filme", "Serien"}  # Gruppen nach Inhalt/Qualitaet, kein Dienst


async def lookup(session, key: str, title: str, year: str, lang: str, brand, kind: str = "tv") -> str:
    """Dienst-Gruppe einer Serie (kind="tv") bzw. eines Films ("movie") oder "" (nicht gefunden / kein Abo-Dienst)."""
    import aiohttp

    headers, base = auth(key)
    timeout = aiohttp.ClientTimeout(total=20)

    async def get(path: str, params: dict[str, str], retry: bool = True) -> dict[str, Any]:
        async with session.get(f"{API}{path}", params={**base, **params}, headers=headers, timeout=timeout) as resp:
            if resp.status == 401:
                raise TmdbAuthError
            if resp.status == 429 and retry:  # zu schnell: kurz warten, einmal wiederholen
                try:
                    wait = min(float(resp.headers.get("Retry-After") or 2), 10.0)
                except ValueError:
                    wait = 2.0
                await asyncio.sleep(wait)
                return await get(path, params, retry=False)
            if resp.status != 200:
                return {}
            data = await resp.json(content_type=None)
            return data if isinstance(data, dict) else {}

    params = {"query": title, "include_adult": "false", "language": LANGUAGE.get(lang, "en-US")}
    year_field = "first_air_date_year" if kind == "tv" else "year"
    results = (await get(f"/search/{kind}", {**params, year_field: year} if year else params)).get("results") or []
    if not results and year:
        results = (await get(f"/search/{kind}", params)).get("results") or []
    if not results or not isinstance(results[0], dict) or not results[0].get("id"):
        return ""
    region = REGION.get(lang, "DE")
    data = await get(f"/{kind}/{int(results[0]['id'])}/watch/providers", {})
    return pick_service(((data.get("results") or {}).get(region) or {}).get("flatrate") or [], brand)


async def resolve(session, key: str, todo: list[tuple[str, ...]], cache: dict[str, Any], brand,
                  limit: int = MAX_PER_RUN) -> tuple[int, int, str | None]:
    """todo: [(Cache-Schluessel, Titel, Jahr, Sprache[, "tv"|"movie"])] -> fuellt `cache`;
    -> (abgefragt, zugeordnet, Fehler)."""
    sem = asyncio.Semaphore(PARALLEL)
    now = time.time()
    done = found = 0
    error: str | None = None
    stop = asyncio.Event()

    async def one(ckey: str, title: str, year: str, lang: str, kind: str = "tv") -> None:
        nonlocal done, found, error
        if stop.is_set():
            return
        async with sem:
            if stop.is_set():
                return
            try:
                svc = await lookup(session, key, title, year, lang, brand, kind)
            except TmdbAuthError:
                error = "TMDB-Schlüssel ungültig"
                stop.set()
                return
            except Exception as err:  # noqa: BLE001 - Netzfehler: dieser Titel beim naechsten Mal
                error = error or type(err).__name__
                return
            cache[ckey] = {"s": svc, "t": int(now)}
            done += 1
            found += bool(svc)

    await asyncio.gather(*(one(*item) for item in todo[:limit]))
    return done, found, error
