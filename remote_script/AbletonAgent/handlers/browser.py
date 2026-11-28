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


def handle_scan_browser_chunk(ctx, params):
    """Advance a stateful browser scan within a strict main-thread time budget (<= 8ms)."""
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
        }

    session = ctx.browser_scan_sessions[scan_id]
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
        except Exception:
            continue

        cur_path = path_parts + [name] if name else path_parts

        if is_loadable and uri and uri not in seen_uris:
            seen_uris.add(uri)
            ctx.browser_uri_cache[uri] = node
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

        if is_folder and depth < max_depth:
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
    """O(1) lookup from URI cache, with guided fallback search if Live restarted."""
    cached = ctx.browser_uri_cache.get(target_uri)
    if cached is not None:
        return cached

    browser = ctx.get_application().browser
    ordered_cats = []
    if category_hint and category_hint in CATEGORY_ATTRS:
        ordered_cats.append(category_hint)
    for cat in CATEGORY_ATTRS:
        if cat not in ordered_cats:
            ordered_cats.append(cat)

    # Bounded BFS/DFS fallback (capped at 15,000 nodes to stay responsive)
    visited = 0
    for _cat, root in _iter_root_items(browser, ordered_cats):
        stack = [(root, 0)]
        while stack and visited < 15000:
            node, depth = stack.pop()
            visited += 1
            try:
                uri = getattr(node, "uri", None)
                if uri:
                    ctx.browser_uri_cache[str(uri)] = node
                    if str(uri) == target_uri:
                        return node
                if getattr(node, "is_folder", False) and depth < 7:
                    for child in _safe_children(node):
                        stack.append((child, depth + 1))
            except Exception:
                continue

    raise CommandError(
        "ERR_DEVICE_NOT_FOUND",
        "Browser item URI not found in Ableton Live: %s. Run sync_browser_index first." % target_uri,
        {"uri": target_uri},
    )
