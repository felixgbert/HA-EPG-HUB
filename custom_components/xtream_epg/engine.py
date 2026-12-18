"""Orchestrierung: indexieren -> zuordnen -> XMLTV bauen -> Report (blockierend, im Executor ausfuehren)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from .matcher import ProviderChannel, match_channels
from .xmltv import build_xmltv, index_source


def run_build(
    *,
    channels: list[dict[str, Any]],
    sources: list[dict[str, str]],
    overrides: dict[str, str],
    opts: dict[str, Any],
    out_path: str,
    gz_path: str,
    report_path: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    indexes, src_stats = [], []
    for i, src in enumerate(sources):
        idx = index_source(src["path"], i, src["label"])
        indexes.append(idx)
        src_stats.append({"source": src["label"], "channels": len(idx.ids)})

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
    )
    for st, (si, n) in zip(src_stats, sorted(build["per_source"].items())):
        st["programmes_used"] = n
    for st in src_stats:
        st.setdefault("programmes_used", 0)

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
    with open(report_path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({**summary, "unmatched": mstats["unmatched"], "matched_without_programmes": no_prog},
                  fh, ensure_ascii=False, indent=1)
    os.replace(report_path + ".tmp", report_path)
    return summary
