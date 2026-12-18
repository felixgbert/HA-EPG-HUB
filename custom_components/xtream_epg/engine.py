"""Orchestrierung: indexieren -> zuordnen -> XMLTV bauen -> Report (blockierend, im Executor ausfuehren)."""
from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from .matcher import ProviderChannel, match_channels
from .xmltv import build_xmltv, index_source

Progress = Callable[[str, float, str], None]


def run_build(
    *,
    channels: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    overrides: dict[str, str],
    opts: dict[str, Any],
    out_path: str,
    gz_path: str,
    report_path: str,
    categories: list[list[str]] | None = None,
    progress: Progress | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """`sources`: Dicts mit mindestens `path` und `name`; alle weiteren Schluessel landen in den Quellen-Statistiken."""
    now = now or datetime.now(timezone.utc)
    prog: Progress = progress or (lambda *a: None)
    indexes, src_stats = [], []
    for i, src in enumerate(sources):
        prog("index", i / len(sources), src["name"])
        idx = index_source(src["path"], i, src["name"])
        indexes.append(idx)
        src_stats.append({**{k: v for k, v in src.items() if k != "path"}, "channels": len(idx.ids)})

    prog("match", 0, f"{len(channels)} Kanäle")
    provider = [
        ProviderChannel(c.get("id"), c.get("name") or "", c.get("epg") or "", c.get("icon") or "")
        for c in channels
    ]
    out_channels, mstats = match_channels(
        provider, indexes, overrides, bool(opts.get("fuzzy", True)), float(opts.get("fuzzy_threshold", 0.9))
    )

    wanted: dict[int, dict[str, list[str]]] = {}
    for oc in out_channels:
        for c in oc.cands:
            wanted.setdefault(c.source_idx, {}).setdefault(c.src_id.lower(), []).append(oc.id)

    build = build_xmltv(
        out_path, gz_path, out_channels,
        {i: s["path"] for i, s in enumerate(sources)}, wanted, now,
        int(opts.get("days_past", 1)), int(opts.get("days_ahead", 7)),
        progress=prog, labels={i: s["name"] for i, s in enumerate(sources)},
    )
    matched_per_source = Counter(c.source_idx for oc in out_channels for c in oc.cands)
    for i, st in enumerate(src_stats):
        st["programmes_used"] = build["per_source"].get(i, 0)
        st["matched"] = matched_per_source.get(i, 0)

    with_epg = build["with_epg"]
    no_prog = [{"id": oc.id, "name": oc.names[0] if oc.names else ""}
               for oc in out_channels if oc.cands and oc.id not in with_epg]
    total = len(out_channels)
    summary = {
        "provider_channels": len(provider),
        "unique_channels": total,
        "matched": total - len(mstats["unmatched"]),
        "with_epg": len(with_epg),
        "coverage": round(100 * len(with_epg) / total, 1) if total else 0.0,
        "by_method": mstats["by_method"],
        "programmes": build["programmes"],
        "sources": src_stats,
        "unmatched_count": len(mstats["unmatched"]),
        "unmatched_sample": [u["name"] or u["id"] for u in mstats["unmatched"][:40]],
        "report_file": report_path,
    }

    # Detail-Report fuer das Panel: jede Provider-Zeile + Treffer je Ausgabe-Kanal
    detail = {
        "source_names": [s["name"] for s in sources],
        "categories": categories or [],
        "channels": [
            {"sid": c.get("id"), "name": c.get("name") or "", "cat": str(c.get("cat") or ""),
             "epg": c.get("epg") or "", "out": out_id}
            for c, out_id in zip(channels, mstats["assign"])
        ],
        "epg": {
            oc.id: {
                "m": [[c.source_idx, c.src_id, c.method, c.alt_count, list(c.alts)] for c in oc.cands],
                "p": build["per_channel"].get(oc.id, {}),
            }
            for oc in out_channels
        },
    }
    with open(report_path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({**summary, "unmatched": mstats["unmatched"], "matched_without_programmes": no_prog, **detail},
                  fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(report_path + ".tmp", report_path)
    return summary
