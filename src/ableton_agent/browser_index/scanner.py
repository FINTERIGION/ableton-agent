"""Orchestrates non-blocking time-sliced browser scans from Live into local SQLite FTS5."""

from __future__ import annotations

import time
from typing import Any

from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient

QUICK_CATEGORIES = [
    "audio_effects",
    "midi_effects",
    "instruments",
    "user_library",
    "drums",
    "sounds",
]

DEFAULT_CATEGORIES = [
    "instruments",
    "drums",
    "sounds",
    "audio_effects",
    "midi_effects",
    "user_library",
    "packs",
]


def sync_browser_index(
    client: AbletonClient,
    store: BrowserIndexStore,
    *,
    categories: list[str] | None = None,
    quick: bool = True,
    max_depth: int | None = None,
    time_budget_ms: float = 8.0,
    max_items_per_chunk: int = 250,
    clear_first: bool = True,
) -> dict[str, Any]:
    """Pull browser items in 8ms main-thread slices so Live never freezes.

    With quick=True (default), indexes core devices, user library, and shallow drums/sounds
    (max_depth=2) in a few seconds; set quick=False for a full deep scan including Packs.
    """
    if categories is not None:
        passes = [(list(categories), max_depth if max_depth is not None else (2 if quick else 6))]
        clear_cats = list(categories)
    elif quick:
        if max_depth is not None:
            passes = [(list(QUICK_CATEGORIES), max_depth)]
        else:
            passes = [
                (["audio_effects", "midi_effects", "user_library"], 3),
                (["instruments", "drums", "sounds"], 2),
            ]
        clear_cats = list(QUICK_CATEGORIES)
    else:
        passes = [(list(DEFAULT_CATEGORIES), max_depth if max_depth is not None else 6)]
        clear_cats = list(DEFAULT_CATEGORIES)

    t0 = time.monotonic()

    chunks = 0
    collected_items: list[dict[str, Any]] = []
    seen_uris: set[str] = set()

    for pass_cats, pass_depth in passes:
        scan_id: str | None = None
        done = False
        try:
            while True:
                payload: dict[str, Any] = {
                    "categories": pass_cats,
                    "max_depth": pass_depth,
                    "time_budget_ms": time_budget_ms,
                    "max_items": max_items_per_chunk,
                }
                if scan_id is not None:
                    payload["scan_id"] = scan_id

                res = client.send_command(
                    "scan_browser_chunk",
                    payload,
                    timeout_sec=15.0,
                    priority="background",
                )
                scan_id = res.get("scan_id")
                items = res.get("items") or []
                chunks += 1
                for item in items:
                    uri = str(item.get("uri", ""))
                    if uri and uri not in seen_uris:
                        seen_uris.add(uri)
                        collected_items.append(item)

                done = bool(res.get("done", False))
                if done:
                    break
        finally:
            if scan_id and not done:
                try:
                    client.send_command(
                        "close_browser_scan",
                        {"scan_id": scan_id},
                        timeout_sec=3.0,
                        priority="background",
                    )
                except Exception:
                    pass

    # Commit atomically ONLY after every scan pass succeeded so mid-scan disconnects never wipe the index
    if clear_first:
        total_written = store.replace_categories(clear_cats, collected_items)
    elif collected_items:
        total_written = store.upsert_items(collected_items, rebuild_fts=True)
    else:
        total_written = 0
        store.rebuild_fts()

    elapsed_sec = round(time.monotonic() - t0, 2)
    stats = store.stats()
    return {
        "synced_items": total_written,
        "chunks": chunks,
        "elapsed_sec": elapsed_sec,
        "categories": clear_cats,
        "index_stats": stats,
    }
