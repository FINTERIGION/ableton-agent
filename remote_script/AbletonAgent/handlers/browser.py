"""Time-sliced, non-blocking Live 12 Browser scanner and URI resolver."""

import time
import uuid

from .common import CommandError

CATEGORY_ATTRS = (
    "instruments",
    "drums",
    "sounds",
    "audio_effects",
    "midi_effects",
    "packs",
    "user_library",
    "user_folders",
    "samples",
)


def _safe_children(item):
    try:
        children = getattr(item, "children", None)
        return list(children) if children is not None else []
    except Exception:
        return []


def _iter_root_items(browser, categories):
    roots = []
    for cat in categories:
        if cat not in CATEGORY_ATTRS:
            continue
        root = getattr(browser, cat, None)
        if root is None:
            continue
        if cat == "user_folders":
            for folder in _safe_children(root):
                roots.append((cat, folder))
        else:
            roots.append((cat, root))
    return roots


MAX_SCAN_SESSIONS = 8
SCAN_SESSION_TTL_SEC = 120.0
MAX_URI_CACHE_SIZE = 10000
FALLBACK_DFS_MAX_NODES = 3000
FALLBACK_DFS_MAX_SEC = 0.05


def _cache_put(ctx, uri, node):
    """Store URI -> BrowserItem with bounded FIFO/LRU eviction so Live RAM stays capped."""
    cache = ctx.browser_uri_cache
    if uri in cache:
        if hasattr(cache, "move_to_end"):
            cache.move_to_end(uri)
        cache[uri] = node
        return
    cache[uri] = node
    while len(cache) > MAX_URI_CACHE_SIZE:
        if hasattr(cache, "popitem"):
            try:
                cache.popitem(last=False)
                continue
            except TypeError:
                pass
        oldest = next(iter(cache))
        cache.pop(oldest, None)


def _prune_scan_sessions(ctx):
    sessions = getattr(ctx, "browser_scan_sessions", None)
    if not sessions:
        return
    now = time.monotonic()
    expired = [
        sid
        for sid, data in list(sessions.items())
        if (now - float(data.get("last_used", now))) > SCAN_SESSION_TTL_SEC
    ]
    for sid in expired:
        sessions.pop(sid, None)
    while len(sessions) > MAX_SCAN_SESSIONS:
        oldest = min(sessions.items(), key=lambda kv: float(kv[1].get("last_used", 0.0)))[0]
        sessions.pop(oldest, None)


def handle_close_browser_scan(ctx, params):
    """Explicitly release an in-progress browser scan session to prevent memory retention."""
    scan_id = params.get("scan_id")
    sessions = getattr(ctx, "browser_scan_sessions", None)
    if not sessions:
        return {"closed": False}
    if scan_id:
        removed = sessions.pop(str(scan_id), None) is not None
        return {"closed": removed, "scan_id": str(scan_id)}
    count = len(sessions)
    sessions.clear()
    return {"closed": count > 0, "cleared_count": count}


def handle_scan_browser_chunk(ctx, params):
    """Advance a stateful browser scan within a strict main-thread time budget (<= 8ms)."""
    _prune_scan_sessions(ctx)
    browser = ctx.get_application().browser
    scan_id = params.get("scan_id")
    max_items = max(1, min(1000, int(params.get("max_items", 250))))
    time_budget_ms = max(2.0, min(25.0, float(params.get("time_budget_ms", 8.0))))
    max_depth = max(1, min(10, int(params.get("max_depth", 6))))

    if not scan_id or scan_id not in ctx.browser_scan_sessions:
        categories = params.get("categories") or [
            "instruments",
            "drums",
            "sounds",
            "audio_effects",
            "midi_effects",
            "user_library",
            "packs",
        ]
        scan_id = "scan_" + uuid.uuid4().hex[:10]
        stack = []
        for cat, root in reversed(_iter_root_items(browser, categories)):
            # Push children of category root directly
            for child in reversed(_safe_children(root)):
                stack.append((cat, child, [cat], 1))
        ctx.browser_scan_sessions[scan_id] = {
            "stack": stack,
            "seen_uris": set(),
            "scanned_count": 0,
            "last_used": time.monotonic(),
        }

    session = ctx.browser_scan_sessions[scan_id]
    session["last_used"] = time.monotonic()
    stack = session["stack"]
    seen_uris = session["seen_uris"]
    items = []
    start_t = time.monotonic()
    budget_sec = time_budget_ms / 1000.0

    while stack and len(items) < max_items:
        cat, node, path_parts, depth = stack.pop()
        try:
            name = str(getattr(node, "name", "") or "")
            uri = str(getattr(node, "uri", "") or "")
            is_loadable = bool(getattr(node, "is_loadable", False))
            is_folder = bool(getattr(node, "is_folder", False))
            is_device = bool(getattr(node, "is_device", False))
        except Exception:
            continue

        cur_path = path_parts + [name] if name else path_parts

        if is_loadable and uri and uri not in seen_uris:
            seen_uris.add(uri)
            _cache_put(ctx, uri, node)
            items.append(
                {
                    "uri": uri,
                    "name": name,
                    "category": cat,
                    "path": "/".join(cur_path),
                    "is_loadable": True,
                }
            )
            session["scanned_count"] += 1

        # In Live 12, native devices (e.g. Multiband Dynamics) expose .adv presets (like OTT.adv)
        # under .children even though is_folder=False; descend whenever is_folder or is_device.
        if (is_folder or is_device) and depth < max_depth:
            children = _safe_children(node)
            for child in reversed(children):
                stack.append((cat, child, cur_path, depth + 1))

        if (time.monotonic() - start_t) >= budget_sec:
            break

    done = len(stack) == 0
    total_scanned = session["scanned_count"]
    if done:
        ctx.browser_scan_sessions.pop(scan_id, None)

    return {
        "scan_id": scan_id,
        "items": items,
        "done": done,
        "scanned_count": total_scanned,
        "remaining_stack": len(stack),
    }


def find_browser_item_by_uri(ctx, target_uri, category_hint=None):
    """O(1) lookup from URI cache, with strictly time-bounded fallback search so Live never freezes."""
    cached = ctx.browser_uri_cache.get(target_uri)
    if cached is not None:
        if hasattr(ctx.browser_uri_cache, "move_to_end"):
            ctx.browser_uri_cache.move_to_end(target_uri)
        return cached

    browser = ctx.get_application().browser
    ordered_cats = []
    if category_hint and category_hint in CATEGORY_ATTRS:
        ordered_cats.append(category_hint)
    for cat in CATEGORY_ATTRS:
        if cat not in ordered_cats:
            ordered_cats.append(cat)

    # Strictly bounded DFS fallback (<= 50ms / 3000 nodes) so cache misses defer to time-sliced MCP warmup
    visited = 0
    t0 = time.monotonic()
    for _cat, root in _iter_root_items(browser, ordered_cats):
        stack = [(child, 1) for child in reversed(_safe_children(root))]
        while stack and visited < FALLBACK_DFS_MAX_NODES:
            if (visited & 63) == 63 and (time.monotonic() - t0) >= FALLBACK_DFS_MAX_SEC:
                break
            node, depth = stack.pop()
            visited += 1
            try:
                uri = getattr(node, "uri", None)
                if uri:
                    _cache_put(ctx, str(uri), node)
                    if str(uri) == target_uri:
                        return node
                if (
                    getattr(node, "is_folder", False) or getattr(node, "is_device", False)
                ) and depth < 7:
                    for child in reversed(_safe_children(node)):
                        stack.append((child, depth + 1))
            except Exception:
                continue
        if visited >= FALLBACK_DFS_MAX_NODES or (time.monotonic() - t0) >= FALLBACK_DFS_MAX_SEC:
            break

    raise CommandError(
        "ERR_DEVICE_NOT_FOUND",
        "Browser item URI not found in Ableton Live cache: %s. Run sync_browser_index or warm up the category."
        % target_uri,
        {"uri": target_uri},
    )
