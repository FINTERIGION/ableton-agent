"""Batch Arrangement layout and Session Clip automation envelope handlers."""

from . import clips, song
from .common import CommandError, resolve_device, resolve_parameter, resolve_track


def handle_batch_arrange(ctx, params):
    live_song = ctx.get_song()
    placements = params.get("placements") or []
    overwrite = bool(params.get("overwrite", False))
    repeat_to_fill = bool(params.get("repeat_to_fill", True))
    locators = params.get("locators") or []

    if not placements:
        raise CommandError("ERR_INVALID_PARAM", "placements must be a non-empty list.")

    # Phase 1: Validate every placement before mutating Live state
    resolved_ops = []
    touched_ranges = {}  # track_index -> [min_start, max_end]

    for op in placements:
        track, kind, track_idx = resolve_track(live_song, op.get("track_ref"))
        if kind != "track":
            raise CommandError("ERR_INVALID_PARAM", "Only regular tracks can hold arrangement clips.")
        slot_idx = int(op["slot_index"])
        if slot_idx < 0 or slot_idx >= len(track.clip_slots) or not track.clip_slots[slot_idx].has_clip:
            raise CommandError(
                "ERR_CLIP_NOT_FOUND",
                "Source session clip missing at track '%s' slot %d." % (track.name, slot_idx),
            )
        start_beat = float(op["start_beat"])
        end_beat = float(op["end_beat"])
        if start_beat < 0.0 or end_beat <= start_beat:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Invalid beat range [%.2f, %.2f] for track '%s'." % (start_beat, end_beat, track.name),
            )
        resolved_ops.append((track, track_idx, track.clip_slots[slot_idx].clip, start_beat, end_beat))
        if track_idx not in touched_ranges:
            touched_ranges[track_idx] = [start_beat, end_beat]
        else:
            touched_ranges[track_idx][0] = min(touched_ranges[track_idx][0], start_beat)
            touched_ranges[track_idx][1] = max(touched_ranges[track_idx][1], end_beat)

    # Phase 2: Optional cleanup of overlapping arrangement clips on touched tracks
    removed_count = 0
    if overwrite:
        for track_idx, (r_start, r_end) in touched_ranges.items():
            track = live_song.tracks[track_idx]
            to_delete = [
                c
                for c in list(getattr(track, "arrangement_clips", []))
                if float(c.end_time) > r_start and float(c.start_time) < r_end
            ]
            for c in to_delete:
                track.delete_clip(c)
                removed_count += 1

    # Phase 3: Stamp session clips onto Arrangement timeline
    stamped_count = 0
    for track, _track_idx, source_clip, start_beat, end_beat in resolved_ops:
        clip_len = max(0.25, float(source_clip.length))
        cursor = start_beat
        while cursor < end_beat - 1e-4:
            track.duplicate_clip_to_arrangement(source_clip, cursor)
            stamped_count += 1
            if not repeat_to_fill:
                break
            cursor += clip_len

    locator_res = None
    if locators:
        locator_res = song.handle_set_locators(
            ctx, {"locators": locators, "clear_existing": bool(params.get("clear_locators", False))}
        )

    return {
        "stamped_clips": stamped_count,
        "removed_clips": removed_count,
        "locators": locator_res["locators"] if locator_res else [],
    }


def _resolve_automation_parameter(live_song, track, device_ref, param_name):
    if str(device_ref).lower() == "mixer":
        mixer_dev = track.mixer_device
        key = str(param_name).lower()
        if key in ("volume", "vol"):
            return mixer_dev.volume
        if key in ("pan", "panning"):
            return mixer_dev.panning
        if key.startswith("send:"):
            s_idx = int(key.split(":", 1)[1])
            return mixer_dev.sends[s_idx]
        raise CommandError("ERR_INVALID_PARAM", "Unknown mixer automation parameter '%s'." % param_name)

    dev, _ = resolve_device(track, device_ref)
    param, _ = resolve_parameter(dev, param_name)
    return param


def handle_write_clip_automation(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Clip automation only applies to regular tracks.")

    clip_target = params.get("clip_target") or {"view": "session", "slot_index": 0}
    clip = clips.resolve_clip(live_song, track, clip_target)

    if not callable(getattr(clip, "create_automation_envelope", None)):
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Target clip does not expose create_automation_envelope() (use a Session clip before arranging).",
        )

    param = _resolve_automation_parameter(
        live_song,
        track,
        params.get("device_ref", 0),
        params.get("param_name"),
    )
    steps = params.get("steps") or []
    if not steps:
        raise CommandError("ERR_INVALID_PARAM", "steps must be a non-empty list of automation segments.")

    if bool(params.get("clear_existing", True)) and callable(getattr(clip, "clear_envelope", None)):
        try:
            clip.clear_envelope(param)
        except Exception:
            pass

    envelope = clip.automation_envelope(param) if callable(getattr(clip, "automation_envelope", None)) else None
    if envelope is None:
        envelope = clip.create_automation_envelope(param)
    if envelope is None:
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Ableton Live refused to create automation envelope for parameter '%s'." % param.name,
        )

    p_min = float(param.min)
    p_max = float(param.max)
    normalized = bool(params.get("normalized", True))

    inserted = 0
    for step in steps:
        t_start = max(0.0, float(step["time"]))
        t_len = max(0.015625, float(step["length"]))
        raw_v = float(step["value"])
        val = (p_min + max(0.0, min(1.0, raw_v)) * (p_max - p_min)) if normalized else max(p_min, min(p_max, raw_v))
        envelope.insert_step(t_start, t_len, val)
        inserted += 1

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "parameter_name": param.name,
        "steps_inserted": inserted,
    }
