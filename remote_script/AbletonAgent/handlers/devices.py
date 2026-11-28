"""Device loading, Drum Rack pad inspection, and batch parameter handlers."""

from .browser import find_browser_item_by_uri
from .common import (
    CommandError,
    resolve_device,
    resolve_parameter,
    resolve_track,
    safe_str_for_value,
)


def _serialize_device_summary(dev, idx, include_all_params=False):
    params = list(dev.parameters)
    limit = len(params) if include_all_params else 24
    serialized_params = []
    for p_idx, p in enumerate(params[:limit]):
        serialized_params.append(
            {
                "index": p_idx,
                "name": p.name,
                "value": round(float(p.value), 5),
                "min": round(float(p.min), 5),
                "max": round(float(p.max), 5),
                "is_quantized": bool(getattr(p, "is_quantized", False)),
                "is_enabled": bool(getattr(p, "is_enabled", True)),
                "display": safe_str_for_value(p, p.value),
            }
        )
    return {
        "index": idx,
        "name": dev.name,
        "class_name": getattr(dev, "class_name", ""),
        "is_active": bool(getattr(dev, "is_active", True)),
        "can_have_drum_pads": bool(getattr(dev, "can_have_drum_pads", False)),
        "parameter_count": len(params),
        "parameters": serialized_params,
    }


def handle_load_device(ctx, params):
    live_song = ctx.get_song()
    browser = ctx.get_application().browser

    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    uri = params.get("uri")
    if not uri:
        raise CommandError("ERR_INVALID_PARAM", "uri is required for load_device.")

    item = find_browser_item_by_uri(ctx, str(uri), category_hint=params.get("category_hint"))
    if not getattr(item, "is_loadable", False):
        raise CommandError("ERR_INVALID_PARAM", "Browser item '%s' is not loadable." % item.name)

    before_devices = list(track.devices)

    live_song.view.selected_track = track
    if before_devices and params.get("position", "end") == "end":
        try:
            live_song.view.select_device(before_devices[-1])
        except Exception:
            pass

    browser.load_item(item)

    after_devices = list(track.devices)
    added = []
    # Ableton's Boost.Python wrappers get new Python id() on each list(track.devices) call,
    # so compare using Live's C++ object equality (`==`) / `_live_ptr` instead of Python id().
    for idx, dev in enumerate(after_devices):
        dev_ptr = getattr(dev, "_live_ptr", None)
        already_existed = False
        for prev in before_devices:
            prev_ptr = getattr(prev, "_live_ptr", None)
            if dev_ptr is not None and prev_ptr is not None:
                if dev_ptr == prev_ptr:
                    already_existed = True
                    break
            elif dev == prev:
                already_existed = True
                break
        if not already_existed:
            added.append((idx, dev))

    # Fallback by trailing slice if Live reused proxies unexpectedly
    if not added and len(after_devices) > len(before_devices):
        for idx in range(len(before_devices), len(after_devices)):
            added.append((idx, after_devices[idx]))

    rename_to = params.get("rename_to")
    if rename_to and added:
        try:
            added[0][1].name = str(rename_to)
        except Exception:
            pass

    return {
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "loaded_item_name": item.name,
        "added_devices": [_serialize_device_summary(dev, idx) for idx, dev in added],
        "device_count": len(after_devices),
    }


def handle_get_drum_pads(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    device_ref = params.get("device_ref")

    drum_rack = None
    drum_idx = None
    if device_ref is not None:
        drum_rack, drum_idx = resolve_device(track, device_ref)
    else:
        for idx, dev in enumerate(track.devices):
            if getattr(dev, "can_have_drum_pads", False):
                drum_rack, drum_idx = dev, idx
                break

    if drum_rack is None or not getattr(drum_rack, "can_have_drum_pads", False):
        raise CommandError(
            "ERR_DEVICE_NOT_FOUND",
            "No Drum Rack found on track '%s'." % track.name,
        )

    pads = []
    for pad in getattr(drum_rack, "drum_pads", []):
        chains = list(getattr(pad, "chains", []))
        if not chains:
            continue
        chain_devices = []
        for ch in chains:
            chain_devices.extend(d.name for d in getattr(ch, "devices", []))
        pads.append(
            {
                "note": int(pad.note),
                "name": pad.name,
                "mute": bool(pad.mute),
                "solo": bool(pad.solo),
                "chain_devices": chain_devices,
            }
        )

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "device_index": drum_idx,
        "device_name": drum_rack.name,
        "pads": pads,
    }


def handle_inspect_device(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))
    return {
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "device": _serialize_device_summary(dev, dev_idx, include_all_params=True),
    }


def _parse_physical_display(text):
    """Parse a Live parameter display string (Hz/kHz, dB, %, ms/s, st) into (numeric_value, unit_family)."""
    cleaned = str(text).strip().replace("\u2212", "-").replace(",", ".")
    lower = cleaned.lower()
    if "inf" in lower or cleaned == "-oo":
        return (-120.0, "db")

    if lower.endswith("khz"):
        try:
            return (float(lower[:-3].strip()) * 1000.0, "hz")
        except ValueError:
            return (None, None)
    if lower.endswith("hz"):
        try:
            return (float(lower[:-2].strip()), "hz")
        except ValueError:
            return (None, None)
    if lower.endswith("db"):
        try:
            return (float(lower[:-2].strip()), "db")
        except ValueError:
            return (None, None)
    if lower.endswith("ms"):
        try:
            return (float(lower[:-2].strip()), "ms")
        except ValueError:
            return (None, None)
    if lower.endswith(" s") or (lower.endswith("s") and not lower.endswith("st")):
        try:
            return (float(lower[:-1].strip()) * 1000.0, "ms")
        except ValueError:
            return (None, None)
    if lower.endswith("st"):
        try:
            return (float(lower[:-2].strip()), "st")
        except ValueError:
            return (None, None)
    if lower.endswith("%"):
        try:
            return (float(lower[:-1].strip()), "pct")
        except ValueError:
            return (None, None)
    try:
        return (float(lower), "num")
    except ValueError:
        return (None, None)


def resolve_value_from_display_string(param, display_target):
    """Resolve raw Live parameter value from a human physical string like '-1.2 dB', '160 Hz', '35 %', or 'On'."""
    target_str = str(display_target).strip()
    target_lower = target_str.lower()
    p_min = float(param.min)
    p_max = float(param.max)

    # Quantized discrete parameters (e.g. 'On', 'Off', 'True Peak', 'High Pass 12dB')
    if getattr(param, "is_quantized", False):
        lo_i = int(round(p_min))
        hi_i = int(round(p_max))
        if hi_i - lo_i <= 64:
            for candidate in range(lo_i, hi_i + 1):
                disp = safe_str_for_value(param, float(candidate)).lower()
                if disp == target_lower:
                    return float(candidate)
            for candidate in range(lo_i, hi_i + 1):
                disp = safe_str_for_value(param, float(candidate)).lower()
                if target_lower in disp:
                    return float(candidate)

    target_num, target_unit = _parse_physical_display(target_str)
    if target_num is None:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Could not parse display target '%s' for parameter '%s'." % (display_target, param.name),
        )

    # Detect direction (monotonic ascending vs descending) via endpoints
    min_num, _ = _parse_physical_display(safe_str_for_value(param, p_min))
    max_num, _ = _parse_physical_display(safe_str_for_value(param, p_max))
    ascending = True
    if min_num is not None and max_num is not None:
        ascending = max_num >= min_num
        if ascending:
            if target_num <= min_num:
                return p_min
            if target_num >= max_num:
                return p_max
        else:
            if target_num >= min_num:
                return p_min
            if target_num <= max_num:
                return p_max

    low = p_min
    high = p_max
    best = 0.5 * (low + high)
    for _ in range(18):
        mid = 0.5 * (low + high)
        mid_num, _ = _parse_physical_display(safe_str_for_value(param, mid))
        if mid_num is None:
            low = mid
        elif (mid_num < target_num) if ascending else (mid_num > target_num):
            low = mid
        else:
            high = mid
        best = mid

    return best


def handle_set_device_params(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))

    param_updates = params.get("params") or {}
    normalized = bool(params.get("normalized", False))
    if not isinstance(param_updates, dict) or not param_updates:
        raise CommandError("ERR_INVALID_PARAM", "params must be a non-empty dict.")

    applied = []
    warnings = []
    for key, raw_val in param_updates.items():
        p, p_idx = resolve_parameter(dev, key)
        if not getattr(p, "is_enabled", True):
            warnings.append("Parameter '%s' is disabled/read-only and was skipped." % p.name)
            continue

        p_min = float(p.min)
        p_max = float(p.max)
        if isinstance(raw_val, str):
            stripped = raw_val.strip()
            try:
                fval = float(stripped)
                target = (
                    p_min + max(0.0, min(1.0, fval)) * (p_max - p_min)
                    if normalized
                    else max(p_min, min(p_max, fval))
                )
            except ValueError:
                target = resolve_value_from_display_string(p, stripped)
        else:
            fval = float(raw_val)
            if normalized:
                clamped_norm = max(0.0, min(1.0, fval))
                target = p_min + clamped_norm * (p_max - p_min)
            else:
                target = max(p_min, min(p_max, fval))

        if getattr(p, "is_quantized", False):
            target = round(target)

        p.value = max(p_min, min(p_max, target))
        applied.append(
            {
                "index": p_idx,
                "name": p.name,
                "value": round(float(p.value), 5),
                "display": safe_str_for_value(p, p.value),
            }
        )

    return {
        "track_name": track.name,
        "device_index": dev_idx,
        "device_name": dev.name,
        "applied": applied,
        "warnings": warnings,
    }


def handle_rename_device(ctx, params):
    live_song = ctx.get_song()
    track, _, _ = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))
    new_name = str(params.get("name", "")).strip()
    if not new_name:
        raise CommandError("ERR_INVALID_PARAM", "name is required.")
    renamed = False
    try:
        dev.name = new_name
        renamed = dev.name == new_name
    except Exception:
        renamed = False
    return {"device_index": dev_idx, "renamed": renamed, "actual_name": dev.name}
