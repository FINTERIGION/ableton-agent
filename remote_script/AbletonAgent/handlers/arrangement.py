"""Batch Arrangement layout and Session Clip automation envelope handlers."""

import math

from . import clips, mixer, song
from .common import CommandError, DeferredResponse, resolve_device, resolve_parameter, resolve_track


def _stamp_clip_fitted(track, source_clip, cursor, remaining_beats):
    """Stamp source_clip at cursor, temporarily trimming Session clip braces if source exceeds remaining_beats."""
    clip_len = max(0.25, float(source_clip.length))
    if clip_len <= remaining_beats + 1e-4:
        track.duplicate_clip_to_arrangement(source_clip, cursor)
        return False, None

    # Save Session clip brace state and temporarily shorten so Arrangement stamp never bleeds past end_beat
    orig_looping = bool(getattr(source_clip, "looping", False))
    orig_loop_start = float(getattr(source_clip, "loop_start", 0.0))
    orig_loop_end = float(getattr(source_clip, "loop_end", clip_len))
    orig_start_marker = float(getattr(source_clip, "start_marker", 0.0))
    orig_end_marker = float(getattr(source_clip, "end_marker", clip_len))

    # Audio clips require warping=True to change loop/end markers cleanly
    is_unwarped_audio = bool(getattr(source_clip, "is_audio_clip", False)) and not bool(
        getattr(source_clip, "warping", True)
    )
    if is_unwarped_audio:
        track.duplicate_clip_to_arrangement(source_clip, cursor)
        return (
            False,
            "Unwarped audio clip '%s' (%.2f beats) exceeded section span %.2f beats and could not be auto-trimmed."
            % (getattr(source_clip, "name", ""), clip_len, remaining_beats),
        )

    trimmed = False
    warning = None
    try:
        try:
            target_loop_end = orig_loop_start + remaining_beats
            target_end_marker = orig_start_marker + remaining_beats
            if orig_looping:
                source_clip.loop_end = target_loop_end
            source_clip.end_marker = target_end_marker
            trimmed = True
        except Exception as exc:
            warning = (
                "Could not auto-trim clip '%s' (%.2f beats) to fit %.2f beats (%s); clip may extend past section end."
                % (getattr(source_clip, "name", ""), clip_len, remaining_beats, exc)
            )
        track.duplicate_clip_to_arrangement(source_clip, cursor)
    finally:
        if trimmed:
            try:
                if orig_looping:
                    source_clip.loop_end = orig_loop_end
                source_clip.end_marker = orig_end_marker
                source_clip.loop_start = orig_loop_start
                source_clip.start_marker = orig_start_marker
                source_clip.looping = orig_looping
            except Exception:
                pass
    return trimmed, warning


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
    touched_intervals = {}  # track_index -> list[(start_beat, end_beat)]

    for op in placements:
        if not isinstance(op, dict):
            raise CommandError("ERR_INVALID_PARAM", "Each placement must be a dict.")
        for req_k in ("track_ref", "slot_index", "start_beat", "end_beat"):
            if req_k not in op or op[req_k] is None:
                raise CommandError("ERR_INVALID_PARAM", "Placement missing required field '%s'." % req_k)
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
        if (not math.isfinite(start_beat)) or (not math.isfinite(end_beat)) or start_beat < 0.0 or end_beat <= start_beat:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Invalid beat range [%.2f, %.2f] for track '%s'." % (start_beat, end_beat, track.name),
            )
        resolved_ops.append((track, track_idx, track.clip_slots[slot_idx].clip, start_beat, end_beat))
        touched_intervals.setdefault(track_idx, []).append((start_beat, end_beat))

    # Phase 2: Optional cleanup ONLY for existing clips overlapping an explicit placement interval
    removed_count = 0
    if overwrite:
        for track_idx, intervals in touched_intervals.items():
            track = live_song.tracks[track_idx]
            to_delete = [
                c
                for c in list(getattr(track, "arrangement_clips", []))
                if any(
                    float(c.end_time) > (r_start + 1e-4) and float(c.start_time) < (r_end - 1e-4)
                    for r_start, r_end in intervals
                )
            ]
            for c in to_delete:
                track.delete_clip(c)
                removed_count += 1

    # Phase 3: Stamp session clips onto Arrangement timeline without bleeding past end_beat
    stamped_count = 0
    trimmed_count = 0
    warnings = []
    for track, _track_idx, source_clip, start_beat, end_beat in resolved_ops:
        clip_len = max(0.25, float(source_clip.length))
        cursor = start_beat
        while cursor < end_beat - 1e-4:
            remaining = end_beat - cursor
            was_trimmed, warn_msg = _stamp_clip_fitted(track, source_clip, cursor, remaining)
            stamped_count += 1
            if was_trimmed:
                trimmed_count += 1
            if warn_msg:
                warnings.append(warn_msg)
            if not repeat_to_fill:
                break
            cursor += clip_len

    base_result = {
        "stamped_clips": stamped_count,
        "removed_clips": removed_count,
        "trimmed_clips": trimmed_count,
        "undo_steps_created": 1,
    }
    if warnings:
        base_result["warnings"] = warnings

    if locators:
        locator_res = song.handle_set_locators(
            ctx,
            {"locators": locators, "clear_existing": bool(params.get("clear_locators", False))},
        )
        if isinstance(locator_res, DeferredResponse):
            def _wrap_deferred(resolve, reject):
                def _on_loc_ok(loc_data):
                    loc_list = loc_data.get("locators", [])
                    cleared = int(loc_data.get("cleared_count", 0))
                    # Arrangement clip stamping is 1 atomic Undo step; Live's deferred set_or_delete_cue
                    # adds additional cue Undo steps outside that step.
                    est_steps = 1 + cleared + sum(
                        1 for loc in loc_list if loc.get("action") in ("created", "renamed")
                    )
                    resolve(
                        {
                            **base_result,
                            "locators": loc_list,
                            "undo_steps_created": est_steps,
                            "undo_note": (
                                "Arrangement clips stamped in 1 atomic Undo step; locators were applied "
                                "across ticks afterward (call undo(steps=%d) to revert both clips and locators)."
                                % est_steps
                            ),
                        }
                    )

                locator_res.starter_fn(_on_loc_ok, reject)

            return DeferredResponse(_wrap_deferred)
        return {**base_result, "locators": locator_res.get("locators", [])}

    return {**base_result, "locators": []}


def _resolve_automation_parameter(live_song, track, device_ref, param_name):
    if str(device_ref).lower() == "mixer":
        mixer_dev = track.mixer_device
        key = str(param_name).strip().lower()
        if key in ("volume", "vol"):
            return mixer_dev.volume
        if key in ("pan", "panning"):
            return mixer_dev.panning
        if key.startswith("send:"):
            sends_list = list(getattr(mixer_dev, "sends", []))
            send_key = str(param_name).split(":", 1)[1].strip()
            s_idx = mixer._resolve_send_index(live_song, send_key, len(sends_list))
            return sends_list[s_idx]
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

    if bool(getattr(clip, "is_arrangement_clip", False)) or str(clip_target.get("view", "session")).lower() == "arrangement":
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Ableton Live LOM only supports clip automation envelopes on Session clips. "
            "Write automation on the Session clip before calling batch_arrange().",
        )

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
        try:
            envelope = clip.create_automation_envelope(param)
        except RuntimeError as exc:
            raise CommandError(
                "ERR_LOM_UNSUPPORTED",
                "Ableton Live refused to create automation envelope for parameter '%s': %s"
                % (param.name, exc),
            ) from None
    if envelope is None:
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Ableton Live refused to create automation envelope for parameter '%s'." % param.name,
        )

    p_min = float(param.min)
    p_max = float(param.max)
    normalized = bool(params.get("normalized", True))
    is_quantized = bool(getattr(param, "is_quantized", False))

    inserted = 0
    for step in steps:
        t_start = max(0.0, float(step["time"]))
        t_len = max(0.015625, float(step["length"]))
        raw_v = float(step["value"])
        val = (p_min + max(0.0, min(1.0, raw_v)) * (p_max - p_min)) if normalized else max(p_min, min(p_max, raw_v))
        if is_quantized:
            val = max(p_min, min(p_max, float(round(val))))
        envelope.insert_step(t_start, t_len, val)
        inserted += 1

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "parameter_name": param.name,
        "steps_inserted": inserted,
    }
