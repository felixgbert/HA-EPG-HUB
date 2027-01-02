"""Xtream-kompatibler Zugang zur kuratierten Playlist: der Player meldet sich bei Home Assistant an wie bei einem
Anbieter. Listen kommen aus Home Assistant. Streams reicht Home Assistant standardmaessig durch (stream_proxy) -
der Anbieter sieht dann nur Home Assistant (z. B. dessen VPN); ausgeschaltet gibt es eine Weiterleitung, und der
Player spielt direkt beim Anbieter.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any
from urllib.parse import quote

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.ban import process_wrong_login
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import stream_proxy
from .const import DOMAIN
from .lineup import slim_item
from .util import describe_error, token_matches
from .xtream import XtreamError

# Browser-Player (z. B. IPTV Deck) laden die Listen von einer anderen Adresse: ohne CORS blockiert der Browser.
# Geschuetzt ist der Zugang durch Benutzer und Passwort, nicht durch die Herkunft. Nur einfache GET-Abrufe,
# daher keine Vorab-Anfrage (OPTIONS) noetig.
_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
_FILE_RE = re.compile(r"^(\d{1,12})(?:\.([A-Za-z0-9]{1,5}))?$")
_NUM_RE = re.compile(r"^\d{1,12}$")
_TS_RE = re.compile(r"^[\d:-]{1,20}$")  # Startzeit im Timeshift-Format 2026-12-22:20-15
_EXT_RE = re.compile(r"^[A-Za-z0-9]{1,5}$")
_LINE_RE = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]+")  # Zeilenumbrueche und Steuerzeichen


def _lineups(hass: HomeAssistant) -> list[Any]:
    return [c.lineup for c in hass.data.get(DOMAIN, {}).get("coordinators", {}).values() if c.lineup.cfg["enabled"]]


def find(hass: HomeAssistant, username: str, password: str) -> Any | None:
    hit = None
    for lu in _lineups(hass):  # alle vergleichen (zeitkonstant), nicht beim ersten Treffer abbrechen
        if token_matches(lu.username, username or "") & token_matches(lu.password, password or ""):
            hit = lu
    return hit





def _json(body: bytes | Any, status: int = 200) -> web.Response:
    if not isinstance(body, bytes):
        return web.json_response(body, status=status, headers=_HEADERS)
    return web.Response(body=body, status=status, content_type="application/json", headers=_HEADERS)


MAX_ALTERNATIVES = 4  # so viele Ersatzquellen beim Start eines Senders hoechstens versuchen
GZIP_MIN = 64 * 1024  # kleinere Antworten lohnen sich nicht


async def _packed(request: web.Request, lu: Any, key: str, build: Any) -> web.Response:
    """Liste ausliefern - gepackt, wenn der Player gzip versteht."""
    body = await lu.json_bytes(key, build)
    accept = [p.strip().replace(" ", "") for p in request.headers.get("Accept-Encoding", "").lower().split(",")]
    if len(body) < GZIP_MIN or not any(p.split(";")[0] == "gzip" and not re.search(r";q=0(?:\.0*)?$", p) for p in accept):
        resp = _json(body)
    else:
        resp = _json(await lu.json_gzip(key, body))
        resp.headers["Content-Encoding"] = "gzip"
    resp.headers["Vary"] = "Accept-Encoding"
    return resp


def _redirect(url: str) -> web.Response:
    return web.Response(status=302, headers={**_HEADERS, "Location": url})


def _base(request: web.Request) -> tuple[str, str, int]:
    """Adresse, ueber die der Player Home Assistant erreicht hat (mit VPN meist die externe)."""
    url = request.url
    port = url.port or (443 if url.scheme == "https" else 80)
    return url.scheme, url.host or "", port


def _base_url(request: web.Request) -> str:
    scheme, host, port = _base(request)
    return f"{scheme}://{f'[{host}]' if ':' in host else host}:{port}"  # IPv6 nur in Klammern gueltig


def logo_url(base: str, s: dict[str, Any]) -> str:
    """Quadratisches Logo von Home Assistant, solange es noch nicht fertig ist das des Anbieters."""
    return f"{base}/xtream_epg_logo/{s['logo']}" if s.get("logo") else s.get("icon") or ""


def _provider_path(lu: Any, kind: str, *parts: str) -> str:
    c = lu._coord.client  # noqa: SLF001
    creds = "/".join(quote(str(p), safe="") for p in (c.username, c.password))
    return f"{c.server}/{kind}/{creds}/" + "/".join(parts)


async def _play(request: web.Request, lu: Any, url: str, label: str = "", live: bool = False,
                **kw: Any) -> web.StreamResponse:
    """Weiterleitung zum Anbieter oder (Standard) ueber Home Assistant durchreichen."""
    if not lu.cfg.get("proxy", True):
        return _redirect(url)
    if request.method == "HEAD":
        if request.path.startswith("/live/"):  # Live: nur pruefen, ob es den Sender gibt - keine Verbindung belegen
            return web.Response(status=200, headers=_HEADERS)
        return await stream_proxy.head(lu._coord.provider_session, request, url)  # noqa: SLF001
    return await stream_proxy.relay(request, lu._coord.provider_session, url, _base_url(request),  # noqa: SLF001
                                    stream_proxy.link_key(lu.password), lu.streams, label, live, **kw)


class _Base(HomeAssistantView):
    requires_auth = False  # Player koennen keinen HA-Login; Schutz = eigene Zugangsdaten je Playlist

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def _login(self, request: web.Request, username: str, password: str) -> Any | None:
        lu = find(self.hass, username, password)
        if lu is None and _lineups(self.hass):
            await process_wrong_login(request)  # bei eingeschalteter IP-Sperre zaehlt das als Fehlversuch
        elif lu is not None:
            lu.note_access(request.remote or "?")
        return lu


class PlayerApiView(_Base):
    url = "/player_api.php"
    name = "xtream_epg:player_api"

    async def get(self, request: web.Request) -> web.Response:
        q = request.query
        lu = await self._login(request, q.get("username", ""), q.get("password", ""))
        if lu is None:
            return _json({"user_info": {"auth": 0}}, status=401)
        action = q.get("action", "")
        data = lu.data
        if not action:
            return _json(self._info(request, lu, q.get("username", "")))
        if action == "get_live_categories":
            return await _packed(request, lu, action, lambda: (data.get("live") or {}).get("categories", []))
        if action in ("get_vod_categories", "get_series_categories"):
            part = "vod" if action == "get_vod_categories" else "series"
            return await _packed(request, lu, action, lambda: (data.get(part) or {}).get("categories", []))
        if action == "get_live_streams":
            cat = q.get("category_id")
            base = _base_url(request)  # Logos liegen bei Home Assistant: Adresse, ueber die der Player kommt
            return await _packed(request, lu, f"{action}:{cat or ''}:{base}", lambda: [
                self._live(s, base) for s in (data.get("live") or {}).get("streams", [])
                if not cat or str(s["cat"]) == cat])
        if action in ("get_vod_streams", "get_series"):
            part = "vod" if action == "get_vod_streams" else "series"
            cat = q.get("category_id")
            return await _packed(request, lu, f"{action}:{cat or ''}", lambda: [
                slim_item(i) for i in (data.get(part) or {}).get("items", []) if not cat or str(i.get("category_id")) == cat])
        if action in ("get_vod_info", "get_series_info"):
            field, allowed = ("vod_id", lu.vod_ids) if action == "get_vod_info" else ("series_id", lu.series_ids)
            item = q.get(field, "")
            if item not in allowed:
                return _json({}, status=404)
            return await self._proxy(lu, action, **{field: item})
        if action in ("get_short_epg", "get_simple_data_table"):
            stream = lu.live_by_id.get(int(q["stream_id"])) if _NUM_RE.match(q.get("stream_id", "")) else None
            if stream is None:
                return _json({"epg_listings": []})
            extra = {"limit": q["limit"]} if _NUM_RE.match(q.get("limit", "")) and int(q["limit"]) else {}
            # das zugeordnete EPG kennt nur Home Assistant - der Anbieter liefert hoechstens sein eigenes
            local = await lu.short_epg(stream, None if action == "get_simple_data_table"
                                       else min(int(extra.get("limit") or 4), 100))
            if local is not None:
                return _json({"epg_listings": local})
            return await self._proxy(lu, action, stream_id=str(stream["src"][0]), **extra)
        return _json([])

    async def _proxy(self, lu: Any, action: str, **params: str) -> web.Response:
        """Infos zu Film/Serie/Sendungen holt Home Assistant beim Anbieter (von zu Hause, nicht ueber das VPN)."""
        try:
            return _json(await lu._coord.client.call(action, **params))  # noqa: SLF001
        except XtreamError as err:
            return _json({"error": describe_error(err)}, status=502)

    def _info(self, request: web.Request, lu: Any, username: str) -> dict[str, Any]:
        scheme, host, port = _base(request)
        p = lu.provider
        now = dt_util.now()
        return {
            "user_info": {
                "username": username or lu.username, "password": lu.password, "message": "Xtream IPTV Hub", "auth": 1,
                "status": "Active", "exp_date": p.get("exp_date"), "is_trial": str(p.get("is_trial") or "0"),
                "active_cons": "0", "created_at": p.get("created_at"),
                "max_connections": str(p.get("max_connections") or "1"),
                "allowed_output_formats": ["m3u8", "ts"],
            },
            "server_info": {
                "url": host, "port": str(port), "https_port": str(port), "server_protocol": scheme,
                "rtmp_port": "0", "timezone": str(self.hass.config.time_zone), "timestamp_now": int(time.time()),
                "time_now": now.strftime("%Y-%m-%d %H:%M:%S"), "xui": False,
            },
        }

    @staticmethod
    def _live(s: dict[str, Any], base: str) -> dict[str, Any]:
        return {"num": s["num"], "name": s["name"], "stream_type": "live", "stream_id": s["id"],
                "stream_icon": logo_url(base, s), "epg_channel_id": s["epg"] or None, "added": "0",
                "category_id": str(s["cat"]), "category_ids": [s["cat"]], "custom_sid": "",
                "tv_archive": s["arch"], "direct_source": "", "tv_archive_duration": s["archd"]}


class XmltvView(_Base):
    url = "/xmltv.php"
    name = "xtream_epg:xmltv"

    async def get(self, request: web.Request) -> web.StreamResponse:
        q = request.query
        lu = await self._login(request, q.get("username", ""), q.get("password", ""))
        if lu is None:
            return web.Response(status=401, headers=_HEADERS)
        # nur die Sender der Playlist; gibt es das noch nicht (erster Lauf), das grosse EPG
        path = lu.epg_path
        if not await self.hass.async_add_executor_job(os.path.isfile, path):
            path = lu._coord.epg_path  # noqa: SLF001
        if not await self.hass.async_add_executor_job(os.path.isfile, path):
            return web.Response(status=503, text="EPG wird noch erstellt.", headers=_HEADERS)
        return web.FileResponse(path, headers={**_HEADERS, "Content-Type": "application/xml; charset=utf-8"})


class M3uView(_Base):
    """get.php?type=m3u_plus: dieselbe Auswahl als M3U (Live und Filme; Serien gibt es nur per Xtream-Login)."""
    url = "/get.php"
    name = "xtream_epg:get"

    async def get(self, request: web.Request) -> web.Response:
        q = request.query
        lu = await self._login(request, q.get("username", ""), q.get("password", ""))
        if lu is None:
            return web.Response(status=401, headers=_HEADERS)
        ext = "m3u8" if q.get("output") in ("m3u8", "hls") else "ts"
        base = _base_url(request)
        creds = f"{quote(lu.username, safe='')}/{quote(lu.password, safe='')}"

        def build() -> str:
            # Namen kommen vom Anbieter: ein Zeilenumbruch darin koennte eine eigene Stream-Zeile einschleusen
            def text(v: Any) -> str:
                return _LINE_RE.sub(" ", str(v or "")).strip()

            def attr(v: Any) -> str:
                return text(v).replace('"', "'")
            data = lu.data
            cats = {c["category_id"]: c["category_name"] for part in ("live", "vod")
                    for c in (data.get(part) or {}).get("categories", [])}
            lines = [f'#EXTM3U x-tvg-url="{base}/xmltv.php?username={quote(lu.username)}&password={quote(lu.password)}"']
            for s in (data.get("live") or {}).get("streams", []):
                lines.append(f'#EXTINF:-1 tvg-id="{attr(s["epg"])}" tvg-name="{attr(s["name"])}" '
                             f'tvg-logo="{attr(logo_url(base, s))}" group-title="{attr(cats.get(str(s["cat"])))}",'
                             f'{text(s["name"])}')
                lines.append(f"{base}/live/{creds}/{s['id']}.{ext}")
            for m in (data.get("vod") or {}).get("items", []):
                sid, cext = str(m.get("stream_id") or ""), str(m.get("container_extension") or "")
                if not _NUM_RE.match(sid):
                    continue
                lines.append(f'#EXTINF:-1 tvg-name="{attr(m.get("name"))}" tvg-logo="{attr(m.get("stream_icon"))}" '
                             f'group-title="{attr(cats.get(str(m.get("category_id"))))}",{text(m.get("name"))}')
                lines.append(f"{base}/movie/{creds}/{sid}.{cext if _EXT_RE.match(cext) else 'mp4'}")
            return "\n".join(lines) + "\n"

        text = await self.hass.async_add_executor_job(build)
        return web.Response(text=text, content_type="audio/x-mpegurl", headers={
            **_HEADERS, "Content-Disposition": 'attachment; filename="playlist.m3u"'})


class StreamView(_Base):
    """/live|movie|series/<benutzer>/<passwort>/<id>.<ext> -> Weiterleitung zum Anbieter."""
    url = "/live/{username}/{password}/{file}"
    extra_urls = ["/movie/{username}/{password}/{file}", "/series/{username}/{password}/{file}"]
    name = "xtream_epg:stream"

    async def get(self, request: web.Request, username: str, password: str, file: str) -> web.Response:
        lu = await self._login(request, username, password)
        m = _FILE_RE.match(file)
        if lu is None or not m:
            return web.Response(status=401 if lu is None else 404, headers=_HEADERS)
        kind = request.path.split("/")[1]
        sid, ext = m.group(1), (m.group(2) or "").lower()
        if kind == "live":
            stream = lu.live_by_id.get(int(sid))
            if stream is None:
                return web.Response(status=404, headers=_HEADERS)
            ids = {_provider_path(lu, "live", f"{s}.{ext or 'ts'}"): str(s) for s in lu.sources(stream)}
            first, *more = ids
            return await _play(request, lu, first, str(stream.get("name") or sid), live=ext in ("", "ts"),
                               alternatives=more[:MAX_ALTERNATIVES], on_placeholder=lambda u: lu.note_placeholder(ids[u]))
        if kind == "movie" and sid not in lu.vod_ids:
            return web.Response(status=404, headers=_HEADERS)
        # Folgen-IDs stehen nur in den Serien-Infos des Anbieters - angemeldete Player duerfen jede Folge abrufen
        return await _play(request, lu, _provider_path(lu, kind, f"{sid}.{ext or 'mp4'}"),
                           "Film" if kind == "movie" else "Serie")

    head = get


class TimeshiftView(_Base):
    """Aufnahmen/Catch-up: /timeshift/<benutzer>/<passwort>/<dauer>/<start>/<id>.<ext>"""
    url = "/timeshift/{username}/{password}/{duration}/{start}/{file}"
    name = "xtream_epg:timeshift"

    async def get(self, request: web.Request, username: str, password: str, duration: str, start: str,
                  file: str) -> web.Response:
        lu = await self._login(request, username, password)
        m = _FILE_RE.match(file)
        if lu is None:
            return web.Response(status=401, headers=_HEADERS)
        stream = lu.live_by_id.get(int(m.group(1))) if m else None
        if stream is None or not _NUM_RE.match(duration) or not _TS_RE.match(start):
            return web.Response(status=404, headers=_HEADERS)
        return await _play(request, lu, _provider_path(lu, "timeshift", duration, start,
                                                     f"{stream['src'][0]}.{m.group(2) or 'ts'}"),
                           f"{stream.get('name') or ''} (Aufnahme)")

    head = get


class LogoView(_Base):
    """Fertige Senderlogos (PNG). Ohne Anmeldung: Logos sind oeffentlich, und es gibt nur Dateien, die Home Assistant
    selbst erzeugt hat - eine Anfrage loest nie einen Download aus."""
    url = "/xtream_epg_logo/{name}"
    name = "xtream_epg:logo"

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        for lu in _lineups(self.hass):
            path = lu.logo_file(name)
            if path and await self.hass.async_add_executor_job(os.path.isfile, path):
                return web.FileResponse(path, headers={
                    "Access-Control-Allow-Origin": "*", "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "public, max-age=604800, immutable", "Content-Type": "image/png"})
        return web.Response(status=404, headers=_HEADERS)


class HlsView(_Base):
    """Segmente und Unterlisten einer durchgereichten HLS-Liste: nur signierte, befristete Adressen."""
    url = stream_proxy.HLS_PATH + "/{exp}/{sig}/{enc}"
    name = "xtream_epg:hls"

    async def get(self, request: web.Request, exp: str, sig: str, enc: str) -> web.StreamResponse:
        lineups = [lu for lu in _lineups(self.hass) if lu.cfg.get("proxy", True)]
        hit = stream_proxy.open_link([stream_proxy.link_key(lu.password) for lu in lineups], exp, sig, enc)
        if hit is None:
            return web.Response(status=403, headers=_HEADERS)
        lu = lineups[hit[0]]
        if not stream_proxy.allowed_target(hit[1], lu._coord.client.server):  # noqa: SLF001
            return web.Response(status=403, headers=_HEADERS)
        return await stream_proxy.relay(request, lu._coord.provider_session, hit[1], _base_url(request),  # noqa: SLF001
                                        stream_proxy.link_key(lu.password), lu.streams, segment=True)


VIEWS = (PlayerApiView, XmltvView, M3uView, StreamView, TimeshiftView, LogoView, HlsView)
