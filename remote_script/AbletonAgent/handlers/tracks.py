"""Track inspection, creation, deletion, and routing handlers."""

from . import browser, devices
from .common import CommandError, resolve_track, safe_str_for_value, track_kind_str


def handle_get_track_detail(ctx, params):
    live_song = ctx.get_song()
    track, kind, idx = resolve_track(live_song, params.get("track_ref"))

    mixer_dev = track.mixer_device
    vol_param = mixer_dev.volume
    vol_db = ctx.volume_mapper.value_to_db(vol_param, vol_param.value)
    sends = []
    return_tracks = list(live_song.return_tracks)
    for s_idx, send_param in enumerate(getattr(mixer_dev, "sends", [])):
        r_name = return_tracks[s_idx].name if s_idx < len(return_tracks) else ("Return %d" % s_idx)
        sends.append(
            {
                "index": s_idx,
                "return_name": r_name,
                "value": round(float(send_param.value), 4),
                "display": safe_str_for_value(send_param, send_param.value),
            }
        )

    dev_details = []
    for d_idx, dev in enumerate(track.devices):
        p_preview = []
        for p_idx, p in enumerate(list(dev.parameters)[:16]):
            p_preview.append(
                {
                    "index": p_idx,
                    "name": p.name,
                    "value": round(float(p.value), 4),
                    "min": round(float(p.min), 4),
                    "max": round(float(p.max), 4),
                    "display": safe_str_for_value(p, p.value),
                }
            )
        dev_details.append(
            {
                "index": d_idx,
                "name": dev.name,
                "class_name": getattr(dev, "class_name", ""),
                "is_active": bool(getattr(dev, "is_active", True)),
                "can_have_drum_pads": bool(getattr(dev, "can_have_drum_pads", False)),
                "parameter_count": len(dev.parameters),
                "parameters_preview": p_preview,
            }
        )

    session_clips = []
    arr_clips = []
    if kind == "track":
        for s_idx, slot in enumerate(track.clip_slots):
            if slot.has_clip:
                c = slot.clip
                session_clips.append(
                    {
                        "slot_index": s_idx,
                        "name": c.name,
                        "length_beats": round(float(c.length), 4),
                        "is_midi_clip": bool(c.is_midi_clip),
                        "looping": bool(c.looping),
                        "is_playing": bool(c.is_playing),
                    }
                )
        for c_idx, c in enumerate(getattr(track, "arrangement_clips", [])):
            arr_clips.append(
                {
                    "index": c_idx,
                    "name": c.name,
                    "start_beat": round(float(c.start_time), 4),
                    "end_beat": round(float(c.end_time), 4),
                    "length_beats": round(float(c.length), 4),
                    "is_midi_clip": bool(c.is_midi_clip),
                }
            )

    can_arm = bool(getattr(track, "can_be_armed", False))
    routing = {}
    if kind == "track":
        try:
            routing["input_type"] = track.input_routing_type.display_name
            routing["output_type"] = track.output_routing_type.display_name
            routing["monitor_state"] = int(track.current_monitoring_state)
        except Exception:
            pass

    return {
        "index": idx,
        "kind": kind,
        "type": track_kind_str(track) if kind == "track" else kind,
        "name": track.name,
        "color_index": getattr(track, "color_index", None),
        "volume_db": vol_db,
        "volume_raw": round(float(vol_param.value), 5),
        "pan": round(float(mixer_dev.panning.value), 3),
        "mute": bool(getattr(track, "mute", False)) if kind != "master" else False,
        "solo": bool(getattr(track, "solo", False)) if kind != "master" else False,
        "can_be_armed": can_arm,
        "armed": bool(track.arm) if can_arm else False,
        "sends": sends,
        "routing": routing,
        "devices": dev_details,
        "session_clips": session_clips,
        "arrangement_clips": arr_clips,
    }


def handle_create_track(ctx, params):
    live_song = ctx.get_song()
    track_type = str(params.get("track_type", "midi")).lower()
    if track_type not in ("midi", "audio", "return"):
        raise CommandError(
            "ERR_INVALID_PARAM",
            "track_type must be 'midi', 'audio', or 'return'; got '%s'." % track_type,
        )

    index = int(params.get("index", -1))
    if track_type in ("midi", "audio"):
        cur_count = len(live_song.tracks)
        if index != -1 and (index < 0 or index > cur_count):
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Track insert index %d out of range (-1 or 0..%d)." % (index, cur_count),
            )

    color_index = params.get("color_index")
    if color_index is not None:
        color_index = int(color_index)
        if color_index < 0 or color_index > 69:
            raise CommandError("ERR_INVALID_PARAM", "color_index must be between 0 and 69.")

    device_uri = params.get("device_uri")
    category_hint = params.get("category_hint")
    if device_uri:
        # Validate URI & loadability before mutating Live tracks so invalid URIs never leave orphan tracks
        item = browser.find_browser_item_by_uri(ctx, str(device_uri), category_hint=category_hint)
        if not getattr(item, "is_loadable", False):
            raise CommandError("ERR_INVALID_PARAM", "Browser item '%s' is not loadable." % item.name)

    if track_type == "midi":
        new_track = live_song.create_midi_track(index)
        kind = "track"
        resolved_index = list(live_song.tracks).index(new_track)
    elif track_type == "audio":
        new_track = live_song.create_audio_track(index)
        kind = "track"
        resolved_index = list(live_song.tracks).index(new_track)
    else:
        new_track = live_song.create_return_track()
        kind = "return"
        resolved_index = list(live_song.return_tracks).index(new_track)

    if params.get("name"):
        new_track.name = str(params["name"])
    if color_index is not None and hasattr(new_track, "color_index"):
        new_track.color_index = color_index

    loaded_devices = []
    if device_uri:
        track_ref = ("return:%d" % resolved_index) if kind == "return" else resolved_index
        load_payload = {"track_ref": track_ref, "uri": device_uri}
        if category_hint:
            load_payload["category_hint"] = category_hint
        try:
            load_res = devices.handle_load_device(ctx, load_payload)
        except Exception:
            # Clean up newly created track so failed device loads never leave orphan tracks behind
            try:
                if kind == "return":
                    live_song.delete_return_track(resolved_index)
                elif len(live_song.tracks) > 1:
                    live_song.delete_track(resolved_index)
            except Exception:
                pass
            raise
        loaded_devices = load_res.get("added_devices", [])

    return {
        "index": resolved_index,
        "kind": kind,
        "type": track_type,
        "name": new_track.name,
        "color_index": getattr(new_track, "color_index", None),
        "loaded_devices": loaded_devices,
    }


def handle_delete_track(ctx, params):
    live_song = ctx.get_song()
    track, kind, idx = resolve_track(live_song, params.get("track_ref"))
    name = track.name

    if kind == "master":
        raise CommandError("ERR_INVALID_PARAM", "Master track cannot be deleted.")
    if kind == "return":
        live_song.delete_return_track(idx)
    else:
        if len(live_song.tracks) <= 1:
            raise CommandError(
                "ERR_LOM_UNSUPPORTED",
                "Cannot delete the last remaining regular track ('%s'); Ableton Live requires at least one track."
                % name,
            )
        live_song.delete_track(idx)

    return {"deleted": True, "kind": kind, "index": idx, "name": name}


def handle_rename_track(ctx, params):
    live_song = ctx.get_song()
    track, kind, idx = resolve_track(live_song, params.get("track_ref"))
    if kind == "master":
        raise CommandError("ERR_INVALID_PARAM", "Master track cannot be renamed.")

    new_name = str(params.get("name") or "").strip()
    if not new_name:
        raise CommandError("ERR_INVALID_PARAM", "name must be a non-empty string.")

    old_name = track.name
    track.name = new_name
    if params.get("color_index") is not None and hasattr(track, "color_index"):
        track.color_index = int(params["color_index"])

    return {
        "kind": kind,
        "index": idx,
        "old_name": old_name,
        "name": track.name,
        "color_index": getattr(track, "color_index", None),
    }


def _match_routing_type(options, query):
    target = str(query).strip().lower()
    if not target:
        return None
    for rt in options:
        if rt.display_name.strip().lower() == target:
            return rt
    for rt in options:
        if target in rt.display_name.strip().lower():
            return rt
    return None


def handle_set_track_routing(ctx, params):
    live_song = ctx.get_song()
    track, kind, idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Routing settings only apply to regular tracks.")

    # Phase 1: Validate all requested routing edits before mutating Live track state
    arm_val = None
    if "arm" in params and params["arm"] is not None:
        if not getattr(track, "can_be_armed", False):
            raise CommandError(
                "ERR_LOM_UNSUPPORTED",
                "Track '%s' cannot be armed (group or non-armable track)." % track.name,
            )
        arm_val = bool(params["arm"])

    mon_val = None
    if "monitor_state" in params and params["monitor_state"] is not None:
        mon_map = {"in": 0, "auto": 1, "off": 2}
        raw = params["monitor_state"]
        raw_low = str(raw).strip().lower()
        if raw_low in mon_map:
            mon_val = mon_map[raw_low]
        else:
            try:
                mon_val = int(raw)
            except (TypeError, ValueError):
                raise CommandError(
                    "ERR_INVALID_PARAM",
                    "monitor_state must be 'in', 'auto', 'off', or 0..2; got '%s'." % raw,
                ) from None
        if mon_val not in (0, 1, 2):
            raise CommandError(
                "ERR_INVALID_PARAM",
                "monitor_state must be 0 (in), 1 (auto), or 2 (off); got %d." % mon_val,
            )

    matched_in = None
    if "input_routing" in params and params["input_routing"]:
        avail_in = list(track.available_input_routing_types)
        matched_in = _match_routing_type(avail_in, params["input_routing"])
        if matched_in is None:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Input routing '%s' not available." % params["input_routing"],
                {"available": [r.display_name for r in avail_in]},
            )

    matched_out = None
    if "output_routing" in params and params["output_routing"]:
        avail_out = list(track.available_output_routing_types)
        matched_out = _match_routing_type(avail_out, params["output_routing"])
        if matched_out is None:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Output routing '%s' not available." % params["output_routing"],
                {"available": [r.display_name for r in avail_out]},
            )

    # Phase 2: Apply validated mutations
    updated = {}
    if arm_val is not None:
        track.arm = arm_val
        updated["arm"] = bool(track.arm)
    if mon_val is not None:
        track.current_monitoring_state = mon_val
        updated["monitor_state"] = int(track.current_monitoring_state)
    if matched_in is not None:
        track.input_routing_type = matched_in
        updated["input_routing"] = track.input_routing_type.display_name
    if matched_out is not None:
        track.output_routing_type = matched_out
        updated["output_routing"] = track.output_routing_type.display_name

    return {"track_index": idx, "track_name": track.name, "updated": updated}
