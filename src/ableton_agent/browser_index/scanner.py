"""Orchestrates non-blocking time-sliced browser scans from Live into local SQLite FTS5."""

from __future__ import annotations

import time
from typing import Any

from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient

QUICK_CATEGORIES = [
    "audio_effects",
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
        target_cats = list(categories)
        eff_depth = max_depth if max_depth is not None else (2 if quick else 6)
    elif quick:
        target_cats = list(QUICK_CATEGORIES)
        eff_depth = max_depth if max_depth is not None else 2
    else:
        target_cats = list(DEFAULT_CATEGORIES)
        eff_depth = max_depth if max_depth is not None else 6

    t0 = time.monotonic()

    if clear_first:
        store.clear_categories(target_cats)

    scan_id: str | None = None
    chunks = 0
    total_written = 0
    batch_buffer: list[dict[str, Any]] = []

    while True:
        payload: dict[str, Any] = {
            "categories": target_cats,
            "max_depth": eff_depth,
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
        if items:
            batch_buffer.extend(items)
            if len(batch_buffer) >= 1000:
                total_written += store.upsert_items(batch_buffer, rebuild_fts=False)
                batch_buffer.clear()

        if res.get("done", False):
            break

    if batch_buffer:
        total_written += store.upsert_items(batch_buffer, rebuild_fts=True)
    else:
        # Ensure FTS5 stays synchronized after batched inserts
        store.upsert_items([], rebuild_fts=True)
        with store._connect() as conn:  # noqa: SLF001
            store._rebuild_fts_locked(conn)  # noqa: SLF001

    elapsed_sec = round(time.monotonic() - t0, 2)
    stats = store.stats()
    return {
        "synced_items": total_written,
        "chunks": chunks,
        "elapsed_sec": elapsed_sec,
        "categories": target_cats,
        "index_stats": stats,
    }
