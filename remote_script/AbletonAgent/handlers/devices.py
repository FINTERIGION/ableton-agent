"""Device loading, Drum Rack pad inspection, and batch parameter handlers."""

import math

from .browser import find_browser_item_by_uri
from .common import (
    CommandError,
    resolve_device,
    resolve_parameter,
    resolve_track,
    safe_str_for_value,
)


def _safe_round(val, ndigits=5):
    fval = float(val)
    if not math.isfinite(fval):
        return 0.0
    return round(fval, ndigits)


def _serialize_param(p, p_idx):
    p_min = float(p.min)
    p_max = float(p.max)
    p_val = float(p.value)
    span = p_max - p_min
    norm_val = (p_val - p_min) / span if abs(span) > 1e-12 else 0.0
    is_quant = bool(getattr(p, "is_quantized", False))
    is_enabled = bool(getattr(p, "is_enabled", True))
    item = {
        "index": p_idx,
        "name": p.name,
        "value": _safe_round(p_val, 5),
        "min": _safe_round(p_min, 5),
        "max": _safe_round(p_max, 5),
        "normalized_value": _safe_round(max(0.0, min(1.0, norm_val)), 5) if math.isfinite(norm_val) else 0.0,
        "is_quantized": is_quant,
        "is_enabled": is_enabled,
        "is_automatable": bool(getattr(p, "is_automatable", is_enabled)),
        "automation_state": int(getattr(p, "automation_state", 0)),
        "display": safe_str_for_value(p, p_val),
    }
    if is_quant:
        raw_items = getattr(p, "value_items", None)
        if raw_items is not None:
            try:
                items_list = [str(x) for x in raw_items]
                if len(items_list) <= 24:
                    item["value_items"] = items_list
            except Exception:
                pass
    return item


def _serialize_param_preview(p, p_idx):
    """Compact parameter preview for load_device (full precision stays in get_device_params)."""
    return {
        "index": p_idx,
        "name": p.name,
        "display": safe_str_for_value(p, p.value),
    }


def _collect_device_hints(dev):
    """Surface notable preset defaults (very quiet initial volume or built-in arpeggiator)."""
    hints = []
    dev_name = str(getattr(dev, "name", "") or "")
    cls_name = str(getattr(dev, "class_name", "") or "")
    params = list(getattr(dev, "parameters", []))

    has_arp = ("arp" in dev_name.lower()) or ("arpeggiator" in cls_name.lower())
    low_gain_hint = None

    for p in params:
        p_name = str(getattr(p, "name", "") or "")
        p_low = p_name.lower()
        if not has_arp and ("arp " in p_low or p_low.startswith("arp") or "arpeggiator" in p_low):
            has_arp = True
        if low_gain_hint is None and p_low in (
            "volume",
            "gain",
            "output",
            "output gain",
            "master",
            "level",
        ):
            disp = safe_str_for_value(p, p.value)
            num, unit = _parse_physical_display(disp)
            if unit == "db" and num is not None and num <= -9.0:
                low_gain_hint = (
                    "Device '%s' initial '%s' is %s (consider raising or gain-staging before mixing)."
                    % (dev_name, p_name, disp)
                )

    if low_gain_hint:
        hints.append(low_gain_hint)
    if has_arp:
        hints.append(
            "Device '%s' appears to contain an internal Arpeggiator — hold sustained chords/notes "
            "or inspect/disable its arp parameters with get_device_params() before writing dense 1/16 notes."
            % dev_name
        )
    return hints


def _same_live_obj(a, b):
    ptr_a = getattr(a, "_live_ptr", None)
    ptr_b = getattr(b, "_live_ptr", None)
    if ptr_a is not None and ptr_b is not None:
        return ptr_a == ptr_b
    return a == b


def _find_device_index_in_list(dev_list, target_dev):
    for idx, dev in enumerate(dev_list):
        if _same_live_obj(dev, target_dev):
            return idx
    return None


def _resolve_target_position(track, position_spec, *, for_load=False):
    """Parse position ('end', 'start', int/numeric str, 'before:<dev>', 'after:<dev>')."""
    dev_list = list(track.devices)
    if position_spec is None:
        return None if for_load else len(dev_list)
    if isinstance(position_spec, int):
        if position_spec < 0:
            return None if for_load else len(dev_list)
        return position_spec

    raw = str(position_spec).strip()
    low = raw.lower()
    if not raw or low == "end":
        return None if for_load else len(dev_list)
    if low == "start":
        return 0
    if low.startswith("before:"):
        ref = raw.split(":", 1)[1].strip()
        _, idx = resolve_device(track, ref)
        return idx
    if low.startswith("after:"):
        ref = raw.split(":", 1)[1].strip()
        _, idx = resolve_device(track, ref)
        return idx + 1
    try:
        val = int(raw)
        if val < 0:
            return None if for_load else len(dev_list)
        return val
    except ValueError:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Invalid device position '%s'. Use 'end', 'start', an integer index, 'before:<dev>', or 'after:<dev>'."
            % raw,
        ) from None


def _move_device_to_index(live_song, dev, source_track, target_track, desired_idx):
    move_fn = getattr(live_song, "move_device", None)
    if not callable(move_fn):
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Song.move_device requires Ableton Live 12+.",
        )

    same_track = _same_live_obj(source_track, target_track)
    target_devices = list(target_track.devices)
    cur_idx = _find_device_index_in_list(target_devices, dev) if same_track else None

    if same_track:
        max_valid = max(0, len(target_devices) - 1)
        clamped = max(0, min(int(desired_idx), max_valid))
        if cur_idx == clamped:
            return cur_idx, clamped
        move_fn(dev, target_track, clamped)
        after_list = list(target_track.devices)
        actual_idx = _find_device_index_in_list(after_list, dev)
        # Compensate if Live evaluated target_position against the pre-removal device list
        if (
            cur_idx is not None
            and clamped > cur_idx
            and actual_idx == clamped - 1
            and clamped < len(after_list)
        ):
            move_fn(dev, target_track, min(clamped + 1, len(after_list)))
            after_list = list(target_track.devices)
            actual_idx = _find_device_index_in_list(after_list, dev)
        return (actual_idx if actual_idx is not None else clamped), clamped

    clamped = max(0, min(int(desired_idx), len(target_devices)))
    move_fn(dev, target_track, clamped)
    after_list = list(target_track.devices)
    actual_idx = _find_device_index_in_list(after_list, dev)
    return (actual_idx if actual_idx is not None else clamped), clamped


def _serialize_device_summary(dev, idx, include_all_params=False):
    params = list(dev.parameters)
    if include_all_params:
        serialized_params = [_serialize_param(p, p_idx) for p_idx, p in enumerate(params)]
    else:
        serialized_params = []
        for p_idx, p in enumerate(params):
            if not bool(getattr(p, "is_enabled", True)):
                continue
            serialized_params.append(_serialize_param_preview(p, p_idx))
            if len(serialized_params) >= 12:
                break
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
    position_spec = params.get("position", "end")
    target_pos = _resolve_target_position(track, position_spec, for_load=True)

    live_song.view.selected_track = track
    if before_devices and target_pos is None:
        try:
            live_song.view.select_device(before_devices[-1])
        except Exception:
            pass
    elif before_devices and target_pos is not None:
        # Pre-select adjacent device as a hint before loading, then enforce exact slot via move_device
        anchor_idx = max(0, min(target_pos - 1, len(before_devices) - 1))
        try:
            live_song.view.select_device(before_devices[anchor_idx])
        except Exception:
            pass

    browser.load_item(item)

    after_devices = list(track.devices)
    added_devs = []
    # Ableton's Boost.Python wrappers get new Python id() on each list(track.devices) call,
    # so compare using Live's C++ object equality (`==`) / `_live_ptr` instead of Python id().
    for dev in after_devices:
        already_existed = any(_same_live_obj(dev, prev) for prev in before_devices)
        if not already_existed:
            added_devs.append(dev)

    # Fallback by trailing slice if Live reused proxies unexpectedly
    if not added_devs and len(after_devices) > len(before_devices):
        added_devs = list(after_devices[len(before_devices) :])

    warnings = []
    if target_pos is not None and added_devs:
        if callable(getattr(live_song, "move_device", None)):
            for offset, dev in enumerate(added_devs):
                actual_idx, clamped = _move_device_to_index(
                    live_song, dev, track, track, target_pos + offset
                )
                if actual_idx != clamped:
                    warnings.append(
                        "Live placed '%s' at index %d instead of requested %d "
                        "(enforcing MIDI FX -> Instrument -> Audio FX chain order)."
                        % (dev.name, actual_idx, clamped)
                    )
        else:
            warnings.append(
                "Requested position '%s' could not be enforced because Song.move_device is unavailable on this Live build."
                % position_spec
            )

    after_devices = list(track.devices)
    added = []
    for dev in added_devs:
        final_idx = _find_device_index_in_list(after_devices, dev)
        if final_idx is not None:
            added.append((final_idx, dev))

    rename_to = params.get("rename_to")
    if rename_to and added:
        try:
            added[0][1].name = str(rename_to)
        except Exception:
            pass

    hints = []
    for _, dev in added:
        hints.extend(_collect_device_hints(dev))

    res = {
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "loaded_item_name": item.name,
        "added_devices": [_serialize_device_summary(dev, idx) for idx, dev in added],
        "device_count": len(after_devices),
        "device_chain": [{"index": i, "name": d.name} for i, d in enumerate(after_devices)],
    }
    if warnings:
        res["warnings"] = warnings
    if hints:
        res["hints"] = hints[:4]
    return res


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


def handle_get_device_params(ctx, params):
    """Return full, filtered, or paginated parameters for a device without the 16-param preview cap."""
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))

    query = str(params.get("query") or "").strip().lower()
    tokens = [tok for tok in query.split() if tok] if query else []
    only_enabled = bool(params.get("only_enabled", False))
    offset = max(0, int(params.get("offset", 0)))
    limit = max(1, min(256, int(params.get("limit", 64))))

    all_params = list(dev.parameters)
    matched = []
    for p_idx, p in enumerate(all_params):
        if only_enabled and not bool(getattr(p, "is_enabled", True)):
            continue
        p_name_low = str(getattr(p, "name", "") or "").lower()
        if tokens and not all(tok in p_name_low for tok in tokens):
            continue
        matched.append((p_idx, p))

    page = matched[offset : offset + limit]
    serialized = [_serialize_param(p, p_idx) for p_idx, p in page]

    return {
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "device_index": dev_idx,
        "device_name": dev.name,
        "class_name": getattr(dev, "class_name", ""),
        "is_active": bool(getattr(dev, "is_active", True)),
        "can_have_drum_pads": bool(getattr(dev, "can_have_drum_pads", False)),
        "query": query or None,
        "total_parameters": len(all_params),
        "matched_count": len(matched),
        "offset": offset,
        "limit": limit,
        "has_more": (offset + len(serialized)) < len(matched),
        "parameters": serialized,
    }


def handle_delete_device(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))
    del_fn = getattr(track, "delete_device", None)
    if not callable(del_fn):
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Track.delete_device is unavailable on this Live build.",
        )

    dev_name = dev.name
    del_fn(dev_idx)
    remaining = [{"index": i, "name": d.name} for i, d in enumerate(list(track.devices))]
    return {
        "deleted": True,
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "deleted_device_index": dev_idx,
        "deleted_device_name": dev_name,
        "device_count": len(remaining),
        "remaining_devices": remaining,
    }


def handle_move_device(ctx, params):
    live_song = ctx.get_song()
    src_track, src_kind, src_idx = resolve_track(live_song, params.get("track_ref"))
    dev, old_idx = resolve_device(src_track, params.get("device_ref"))

    target_track_ref = params.get("target_track_ref")
    if target_track_ref is not None:
        dst_track, dst_kind, dst_idx = resolve_track(live_song, target_track_ref)
    else:
        dst_track, dst_kind, dst_idx = src_track, src_kind, src_idx

    position_spec = params.get("target_position", "end")
    desired_idx = _resolve_target_position(dst_track, position_spec, for_load=False)
    # On same-track relative moves ("before:"/"after:"), shifting right past the anchor
    # removes the moving device from an earlier slot, shifting the anchor left by 1.
    if _same_live_obj(src_track, dst_track) and isinstance(position_spec, str):
        pos_low = position_spec.strip().lower()
        if (pos_low.startswith("before:") or pos_low.startswith("after:")) and desired_idx > old_idx:
            desired_idx = max(0, desired_idx - 1)
    new_idx, clamped = _move_device_to_index(live_song, dev, src_track, dst_track, desired_idx)

    warnings = []
    if new_idx != clamped:
        warnings.append(
            "Live placed '%s' at index %d instead of requested %d "
            "(enforcing MIDI FX -> Instrument -> Audio FX chain order)."
            % (dev.name, new_idx, clamped)
        )

    dst_devices = [{"index": i, "name": d.name} for i, d in enumerate(list(dst_track.devices))]
    res = {
        "moved": True,
        "device_name": dev.name,
        "source_track_kind": src_kind,
        "source_track_index": src_idx,
        "source_track_name": src_track.name,
        "target_track_kind": dst_kind,
        "target_track_index": dst_idx,
        "target_track_name": dst_track.name,
        "old_index": old_idx,
        "requested_position": position_spec,
        "new_index": new_idx,
        "target_devices": dst_devices,
    }
    if warnings:
        res["warnings"] = warnings
    return res


def _parse_physical_display(text):
    """Parse a Live parameter display string (Hz/kHz, dB, %, ms/s, st, deg/°, ratio, bpm) into (numeric, unit_family)."""
    cleaned = str(text).strip().replace("\u2212", "-").replace(",", ".")
    lower = cleaned.lower()

    # Ratio formats: "4.00 : 1", "4:1", "inf : 1", "1 : 4.17", "1 : inf"
    if ":" in lower:
        parts = [p.strip() for p in lower.split(":", 1)]
        if len(parts) == 2:
            lhs, rhs = parts
            if rhs in ("1", "1.0", "1.00"):
                if "inf" in lhs or "\u221e" in lhs:
                    return (1000.0, "ratio")
                try:
                    return (float(lhs), "ratio")
                except ValueError:
                    return (None, None)
            if lhs in ("1", "1.0", "1.00"):
                if "inf" in rhs or "\u221e" in rhs:
                    return (1000.0, "inv_ratio")
                try:
                    return (float(rhs), "inv_ratio")
                except ValueError:
                    return (None, None)

    if (
        lower.startswith("-inf")
        or lower.startswith("-\u221e")
        or cleaned == "-oo"
        or (("inf" in lower or "\u221e" in lower) and lower.endswith("db"))
    ):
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
    if lower.endswith("\u00b0"):
        try:
            return (float(lower[:-1].strip()), "deg")
        except ValueError:
            return (None, None)
    if lower.endswith("deg"):
        try:
            return (float(lower[:-3].strip()), "deg")
        except ValueError:
            return (None, None)
    if lower.endswith("bpm"):
        try:
            return (float(lower[:-3].strip()), "bpm")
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
    """Resolve raw Live parameter value from a human physical string like '-1.2 dB', '160 Hz', '35 %', '180 °', '4:1', or 'On'."""
    target_str = str(display_target).strip()
    target_lower = target_str.lower()
    p_min = float(param.min)
    p_max = float(param.max)

    # Quantized discrete parameters (e.g. 'On', 'Off', 'True Peak', 'High Pass 12dB')
    if getattr(param, "is_quantized", False):
        lo_i = int(round(p_min))
        hi_i = int(round(p_max))
        if hi_i - lo_i <= 256:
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

    # Detect direction (monotonic ascending vs descending) and validate unit compatibility via endpoints
    min_disp = safe_str_for_value(param, p_min)
    max_disp = safe_str_for_value(param, p_max)
    min_num, min_unit = _parse_physical_display(min_disp)
    max_num, max_unit = _parse_physical_display(max_disp)
    endpoint_units = {u for u in (min_unit, max_unit) if u and u != "num"}
    if target_unit and target_unit != "num" and endpoint_units and target_unit not in endpoint_units:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Unit mismatch for parameter '%s': target '%s' (%s), parameter range is '%s' .. '%s'."
            % (param.name, display_target, target_unit, min_disp, max_disp),
        )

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
    none_at_high = (min_num is not None) and (max_num is None)
    for _ in range(20):
        mid = 0.5 * (low + high)
        mid_num, _ = _parse_physical_display(safe_str_for_value(param, mid))
        if mid_num is None:
            if none_at_high:
                high = mid
            else:
                low = mid
        elif (mid_num < target_num) if ascending else (mid_num > target_num):
            low = mid
        else:
            high = mid
        best = mid

    # Pick the closest endpoint among (low, best, high) to avoid 0.1 dB one-sided rounding drift
    best_cand = best
    best_err = float("inf")
    for cand in (low, best, high):
        c_num, _ = _parse_physical_display(safe_str_for_value(param, cand))
        if c_num is not None:
            err = abs(c_num - target_num)
            if err < best_err:
                best_err = err
                best_cand = cand

    return best_cand


def handle_set_device_params(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))

    param_updates = params.get("params") or {}
    normalized = bool(params.get("normalized", False))
    if not isinstance(param_updates, dict) or not param_updates:
        raise CommandError("ERR_INVALID_PARAM", "params must be a non-empty dict.")

    # Phase 1: Resolve & validate every parameter and target value before mutating any Live parameter
    planned = []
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
                if not math.isfinite(fval):
                    raise ValueError("non-finite")
                target = (
                    p_min + max(0.0, min(1.0, fval)) * (p_max - p_min)
                    if normalized
                    else max(p_min, min(p_max, fval))
                )
            except ValueError:
                target = resolve_value_from_display_string(p, stripped)
        else:
            try:
                fval = float(raw_val)
            except (TypeError, ValueError):
                raise CommandError(
                    "ERR_INVALID_PARAM",
                    "Invalid numeric value %r for parameter '%s'." % (raw_val, p.name),
                ) from None
            if not math.isfinite(fval):
                raise CommandError(
                    "ERR_INVALID_PARAM",
                    "Value for parameter '%s' must be finite (got %r)." % (p.name, raw_val),
                )
            if normalized:
                clamped_norm = max(0.0, min(1.0, fval))
                target = p_min + clamped_norm * (p_max - p_min)
            else:
                target = max(p_min, min(p_max, fval))

        if getattr(p, "is_quantized", False):
            target = round(target)

        planned.append((p, p_idx, max(p_min, min(p_max, target))))

    # Phase 2: Commit validated parameter edits
    applied = []
    for p, p_idx, clamped_target in planned:
        p.value = clamped_target
        applied.append(
            {
                "index": p_idx,
                "name": p.name,
                "value": _safe_round(p.value, 5),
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


def _routing_display_name(item):
    if isinstance(item, dict):
        return str(item.get("display_name", ""))
    return str(getattr(item, "display_name", item))


def _match_routing_option(options, query):
    q = str(query).strip().lower()
    if not q:
        return None
    for opt in options:
        if _routing_display_name(opt).strip().lower() == q:
            return opt
    for opt in options:
        if q in _routing_display_name(opt).strip().lower():
            return opt
    return None


def handle_set_device_routing(ctx, params):
    """Configure sidechain audio input routing on Live 11.2.10+/12 CompressorDevice instances."""
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    dev, dev_idx = resolve_device(track, params.get("device_ref"))

    if not hasattr(dev, "available_input_routing_types") or not hasattr(dev, "input_routing_type"):
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Device '%s' (%s) does not expose LOM sidechain routing (requires Live 11.2.10+ CompressorDevice)."
            % (dev.name, getattr(dev, "class_name", "")),
        )

    # Validate source_track & match routing BEFORE mutating S/C On so failed lookups leave device untouched
    source_track = params.get("source_track") or params.get("input_routing_type")
    if not source_track:
        raise CommandError("ERR_INVALID_PARAM", "source_track (or input_routing_type) is required.")

    raw_types = getattr(dev, "available_input_routing_types", [])
    if isinstance(raw_types, dict):
        avail_types = list(raw_types.get("available_input_routing_types") or [])
    else:
        avail_types = list(raw_types or [])

    matched_type = _match_routing_option(avail_types, source_track)
    if matched_type is None:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Sidechain input source '%s' not found on device '%s'." % (source_track, dev.name),
            {"available_input_routing_types": [_routing_display_name(t) for t in avail_types]},
        )

    warnings = []
    sidechain_enabled = False
    enable_sc = bool(params.get("enable_sidechain", True))
    if enable_sc:
        for p in getattr(dev, "parameters", []):
            p_low = str(getattr(p, "name", "")).strip().lower()
            if p_low in ("s/c on", "sidechain", "sidechain on", "external", "ext"):
                if getattr(p, "is_enabled", True):
                    p.value = float(p.max)
                    sidechain_enabled = True
                    break

    try:
        dev.input_routing_type = matched_type
    except Exception as exc:
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Live rejected setting input_routing_type on '%s': %s" % (dev.name, exc),
        ) from None

    tap_point = params.get("tap_point") or params.get("input_routing_channel") or "Post FX"
    if hasattr(dev, "available_input_routing_channels") and hasattr(dev, "input_routing_channel"):
        raw_ch = getattr(dev, "available_input_routing_channels", [])
        if isinstance(raw_ch, dict):
            avail_channels = list(raw_ch.get("available_input_routing_channels") or [])
        else:
            avail_channels = list(raw_ch or [])
        matched_ch = _match_routing_option(avail_channels, tap_point)
        if matched_ch is not None:
            try:
                dev.input_routing_channel = matched_ch
            except Exception as exc:
                warnings.append("Could not set input_routing_channel '%s': %s" % (tap_point, exc))
        elif params.get("tap_point") or params.get("input_routing_channel"):
            warnings.append(
                "Tap point '%s' not matched; available channels: %s"
                % (tap_point, ", ".join(_routing_display_name(c) for c in avail_channels))
            )

    cur_type = _routing_display_name(getattr(dev, "input_routing_type", matched_type))
    cur_ch = (
        _routing_display_name(getattr(dev, "input_routing_channel", ""))
        if hasattr(dev, "input_routing_channel")
        else ""
    )
    return {
        "track_kind": kind,
        "track_index": track_idx,
        "track_name": track.name,
        "device_index": dev_idx,
        "device_name": dev.name,
        "sidechain_enabled": sidechain_enabled,
        "input_routing_type": cur_type,
        "input_routing_channel": cur_ch,
        "warnings": warnings,
    }
