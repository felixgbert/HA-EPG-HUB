"""Serien aus Sammelkategorien ("DE 4K") per TMDB ihrem Streaming-Dienst zuordnen (Netflix, Apple TV+ ...).

Mit eigenem TMDB-Schluessel (v3-API-Key oder v4-Lesetoken): Titel suchen, dann die Abo-Anbieter ("flatrate") im
Land der Sprache abfragen. Ergebnisse landen in einem Zwischenspeicher: Treffer 180 Tage, ohne Treffer 30 Tage.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from typing import Any

_LOGGER = logging.getLogger(__name__)
API = "https://api.themoviedb.org/3"
HIT_DAYS = 180
MISS_DAYS = 30
MAX_PER_RUN = 600  # Abfragen je Lauf (je Titel 1-3) - der Rest folgt beim naechsten
PARALLEL = 4
REGION = {"DE": "DE", "EN": "US", "ES": "ES", "FR": "FR", "IT": "IT", "TR": "TR", "NL": "NL", "PT": "PT",
          "PL": "PL", "AR": "AE", "LATAM": "MX", "SE": "SE", "DK": "DK", "NO": "NO", "FI": "FI", "NORDIC": "SE",
          "GR": "GR", "IN": "IN", "RO": "RO", "BG": "BG", "HU": "HU", "BE": "BE", "BR": "BR", "IL": "IL",
          "PH": "PH", "RU": "RU", "CZ": "CZ", "SK": "SK", "HR": "HR", "QC": "CA", "JP": "JP", "IS": "IS"}
LANGUAGE = {"DE": "de-DE", "ES": "es-ES", "FR": "fr-FR", "IT": "it-IT", "TR": "tr-TR"}


class TmdbAuthError(Exception):
    """Schluessel ungueltig (HTTP 401) - weitere Abfragen sinnlos."""


class TmdbBusyError(Exception):
    """TMDB bremst (429) oder hat eine Stoerung (5xx): Titel nicht als "ohne Treffer" merken, spaeter erneut."""


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", text.replace("&", "and"))


def best_result(results: list[Any], title: str, year_checked: bool) -> dict[str, Any] | None:
    """Treffer, dessen Titel (uebersetzt oder Original) dem gesuchten entspricht - sonst falsche Dienste fuer
    gleichnamige Teil-Treffer ("Dark" -> "Dark Matter"). Ohne genauen Titel nur, wenn das Jahr schon geprueft ist."""
    items = [r for r in results[:8] if isinstance(r, dict) and r.get("id")]
    want = _norm(title)
    for r in items:
        if want and want in {_norm(r.get(k)) for k in ("name", "original_name", "title", "original_title")}:
            return r
    return items[0] if items and year_checked else None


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
            if resp.status == 429 or resp.status >= 500:
                raise TmdbBusyError(f"HTTP {resp.status}")
            if resp.status != 200:
                return {}
            data = await resp.json(content_type=None)
            return data if isinstance(data, dict) else {}

    params = {"query": title, "include_adult": "false", "language": LANGUAGE.get(lang, "en-US")}
    year_field = "first_air_date_year" if kind == "tv" else "year"
    results = (await get(f"/search/{kind}", {**params, year_field: year} if year else params)).get("results") or []
    hit = best_result(results, title, bool(year))
    if hit is None and year:
        hit = best_result((await get(f"/search/{kind}", params)).get("results") or [], title, False)
    if hit is None:
        return ""
    region = REGION.get(lang, "US")
    data = await get(f"/{kind}/{int(hit['id'])}/watch/providers", {})
    return pick_service(((data.get("results") or {}).get(region) or {}).get("flatrate") or [], brand)


def cache_stats(cache: dict[str, Any], now: float | None = None) -> dict[str, int]:
    """Fuer das Panel, auch nach einem Neustart: geprueft / einem Dienst zugeordnet (nur frische Eintraege)."""
    now = time.time() if now is None else now
    fresh_items = [v for v in cache.values() if fresh(v, now)]
    return {"cached": len(fresh_items), "cached_found": sum(bool(v.get("s")) for v in fresh_items)}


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
            except TmdbBusyError as err:
                error = error or f"TMDB ausgelastet ({err}) – später weiter"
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
