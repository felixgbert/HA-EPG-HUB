"""Automatische EPG-Quellen: nach jedem Lauf freie Quellen fuer die groessten Luecken testen.

Ablauf je Lauf (rein, ohne Home Assistant - der Coordinator speichert den Zustand):
1. Testquellen des letzten Laufs bewerten: versorgt eine Quelle mindestens MIN_KEEP Sender, die sonst keine
   Quelle hat, bleibt sie; sonst wird sie entfernt und fuer BLOCK_DAYS gesperrt. Nicht ladbar: nach MAX_FAILS
   Laeufen entfernt und FAIL_BLOCK_DAYS gesperrt.
2. Behaltene automatische Quellen, die IDLE_RUNS Laeufe in Folge nichts Eigenes mehr liefern, fallen wieder weg.
3. Neue Testquellen: aus den Vorschlaegen fuer fehlende Quellen (Land/Dienst mit den meisten Sendern ohne EPG),
   hoechstens TRIALS_PER_RUN je Lauf und MAX_AUTO insgesamt.
Vom Benutzer deaktivierte oder geloeschte automatische Quellen fasst die Automatik nicht mehr an.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

MIN_KEEP = 5  # so viele Sender muss eine Testquelle allein mit EPG versorgen
MAX_AUTO = 8  # hoechstens so viele automatisch hinzugefuegte Quellen
TRIALS_PER_RUN = 2
BLOCK_DAYS = 30  # zu wenig gebracht: so lange nicht erneut testen
FAIL_BLOCK_DAYS = 7  # nicht ladbar
USER_BLOCK_DAYS = 3650  # vom Benutzer geloescht: nie wieder
MAX_FAILS = 2
IDLE_RUNS = 3
LOG_MAX = 40


def empty_state() -> dict[str, Any]:
    return {"trials": {}, "blocked": {}, "idle": {}, "log": []}


def _same(url: str) -> str:
    u = str(url).strip().lower()
    return u[:-3] if u.endswith(".gz") else u


def preferred(gap: dict[str, Any], prefer: set[str]) -> bool:
    """Luecke in einem bevorzugten Land (komplett uebernommene Playlist-Laender): Land selbst oder ein Dienst,
    dessen Quellen das Land nennen ("zattoo_de_epg", "SamsungTVPlus/de.xml.gz")."""
    if gap.get("key") in prefer:
        return True
    urls = " ".join(str(u.get("url") or "").lower() for u in gap.get("urls") or [])
    return any(m in urls for cc in prefer for m in (f"/{cc}.", f"_{cc}_", f"-{cc}.", f"_{cc}1."))


def step(state: dict[str, Any] | None, sources: list[dict[str, Any]], stats: dict[str, Any], now: datetime,
         max_sources: int, new_id: Callable[[], str],
         prefer: set[str] | frozenset[str] = frozenset()) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """-> (neuer Zustand, neue Quellenliste, Quellen geaendert?). `stats`: Ergebnis des gerade beendeten Laufs;
    `prefer`: Laender, deren Luecken zuerst getestet werden (dort kommen alle Sender in die Playlist)."""
    st = {**empty_state(), **(state or {})}
    trials: dict[str, dict] = dict(st["trials"])
    idle: dict[str, int] = dict(st["idle"])
    log: list[dict] = list(st["log"])
    now_s = now.isoformat(timespec="seconds")
    blocked = {u: t for u, t in st["blocked"].items() if str(t) > now_s}  # abgelaufene Sperren vergessen
    by_id = {s.get("id"): s for s in stats.get("sources") or [] if isinstance(s, dict)}
    result: list[dict[str, Any]] = []
    changed = False

    def note(action: str, url: str, why: str) -> None:
        log.append({"time": now_s, "action": action, "url": url, "why": why})

    def block(url: str, days: int) -> None:
        blocked[url] = (now + timedelta(days=days)).isoformat(timespec="seconds")

    present = {s.get("url") for s in sources if s.get("url")}
    for url in list(trials):  # Testquelle vom Benutzer geloescht
        if url not in present:
            trials.pop(url)
            block(url, USER_BLOCK_DAYS)
            note("vom Benutzer entfernt", url, "wird nicht mehr automatisch getestet")
    for src in sources:
        url = src.get("url") or ""
        if not src.get("auto") or not url:
            result.append(src)
            continue
        if not src.get("enabled", True):  # Benutzer hat uebernommen: so lassen
            trials.pop(url, None)
            idle.pop(url, None)
            result.append({k: v for k, v in src.items() if k != "auto"})
            changed = True
            note("vom Benutzer übernommen", url, "deaktiviert – wird nicht mehr automatisch verwaltet")
            continue
        info = by_id.get(src.get("id")) or {}
        ok = info.get("status") not in (None, "failed")  # "cached": Download gescheitert, alter Stand genutzt
        own = int(info.get("exclusive") or 0)
        if url in trials:
            t = dict(trials[url])
            if not ok:
                t["fails"] = int(t.get("fails", 0)) + 1
                if t["fails"] >= MAX_FAILS:
                    trials.pop(url)
                    block(url, FAIL_BLOCK_DAYS)
                    changed = True
                    note("entfernt", url, f"nicht ladbar ({info.get('error') or 'kein Download'})")
                    continue
                trials[url] = t
                result.append(src)
                continue
            trials.pop(url)
            if own >= MIN_KEEP:
                note("behalten", url, f"{own} Sender bekommen nur hieraus EPG ({t.get('gap', '?')})")
                result.append(src)
            else:
                block(url, BLOCK_DAYS)
                changed = True
                note("entfernt", url, f"nur {own} Sender neu mit EPG (mindestens {MIN_KEEP} nötig)")
            continue
        # behaltene automatische Quelle: faellt weg, wenn sie mehrere Laeufe nichts Eigenes mehr bringt
        if ok and own == 0:
            idle[url] = idle.get(url, 0) + 1
            if idle[url] >= IDLE_RUNS:
                idle.pop(url)
                block(url, BLOCK_DAYS)
                changed = True
                note("entfernt", url, f"{IDLE_RUNS} Läufe ohne eigenen Beitrag")
                continue
        elif ok:
            idle.pop(url, None)
        result.append(src)

    # neue Testquellen fuer die groessten Luecken
    have = {_same(s.get("url") or "") for s in result if s.get("url")}
    gone = {_same(u) for u in blocked}
    auto = sum(bool(s.get("auto")) for s in result)
    added = 0
    gaps = sorted(stats.get("missing_sources") or [],
                  key=lambda g: (not preferred(g, set(prefer)), -int(g.get("missing") or 0)))
    for gap in gaps:
        if added >= TRIALS_PER_RUN or auto >= MAX_AUTO or len(result) >= max_sources:
            break
        for entry in gap.get("urls") or []:
            url = str(entry.get("url") or "")
            if entry.get("configured") or not url.startswith("https://") or _same(url) in have | gone:
                continue
            label = f"{gap.get('label') or gap.get('key')}: {gap.get('missing')} von {gap.get('total')} ohne EPG"
            result.append({"id": new_id(), "url": url, "enabled": True, "auto": True})
            trials[url] = {"since": now_s, "gap": label, "fails": 0}
            have.add(_same(url))
            auto += 1
            added += 1
            changed = True
            note("Test", url, label)
            break
    st.update(trials=trials, blocked=blocked, idle=idle, log=log[-LOG_MAX:])
    return st, result, changed
