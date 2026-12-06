"""MIDI clip writing/reading (Live 12 extended API), audio clip import, and clip properties."""

import math

from .common import CommandError, resolve_track


def _ensure_session_slot(live_song, track, slot_index):
    if slot_index < 0:
        raise CommandError("ERR_INVALID_PARAM", "slot_index must be >= 0.")
    while slot_index >= len(track.clip_slots):
        live_song.create_scene(-1)
    return track.clip_slots[slot_index]


def _find_arrangement_clip(track, start_beat, tolerance=0.05, *, exact_start_only=False):
    for c in getattr(track, "arrangement_clips", []):
        if abs(float(c.start_time) - float(start_beat)) <= tolerance:
            return c
    if not exact_start_only:
        for c in getattr(track, "arrangement_clips", []):
            if float(c.start_time) <= float(start_beat) < float(c.end_time):
                return c
    return None


def _clip_note_span(clip):
    """Upper beat bound covering both clip.length and any shifted loop_end/end_marker."""
    return max(
        float(getattr(clip, "length", 0.0)),
        float(getattr(clip, "loop_end", 0.0)),
        float(getattr(clip, "end_marker", 0.0)),
    )


def resolve_clip(live_song, track, clip_target):
    view = str(clip_target.get("view", "session")).lower()
    if view == "session":
        slot_index = int(clip_target.get("slot_index", 0))
        if slot_index < 0 or slot_index >= len(track.clip_slots):
            raise CommandError("ERR_CLIP_NOT_FOUND", "Session slot %d out of range." % slot_index)
        slot = track.clip_slots[slot_index]
        if not slot.has_clip:
            raise CommandError("ERR_CLIP_NOT_FOUND", "No clip in slot %d on track '%s'." % (slot_index, track.name))
        return slot.clip
    if view == "arrangement":
        start_beat = float(clip_target.get("start_beat", 0.0))
        clip = _find_arrangement_clip(track, start_beat)
        if clip is None:
            raise CommandError(
                "ERR_CLIP_NOT_FOUND",
                "No arrangement clip at beat %.2f on track '%s'." % (start_beat, track.name),
            )
        return clip
    raise CommandError("ERR_INVALID_PARAM", "clip_target.view must be 'session' or 'arrangement'.")


def _build_note_specs(notes_payload):
    import Live  # Imported inside Live's embedded Python runtime

    spec_cls = getattr(Live.Clip, "MidiNoteSpecification", None)
    if spec_cls is None:
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "Live.Clip.MidiNoteSpecification is unavailable (requires Ableton Live 11/12).",
        )

    specs = []
    for n in notes_payload:
        pitch = max(0, min(127, int(n["pitch"])))
        start_time = max(0.0, float(n["start_time"]))
        duration = max(0.015625, float(n["duration"]))
        velocity = max(1, min(127, int(round(float(n.get("velocity", 100))))))
        mute = bool(n.get("mute", False))
        probability = max(0.0, min(1.0, float(n.get("probability", 1.0))))
        velocity_deviation = max(-127.0, min(127.0, float(n.get("velocity_deviation", 0.0))))
        release_velocity = max(0.0, min(127.0, float(n.get("release_velocity", 64.0))))
        specs.append(
            spec_cls(
                pitch=pitch,
                start_time=start_time,
                duration=duration,
                velocity=velocity,
                mute=mute,
                probability=probability,
                velocity_deviation=velocity_deviation,
                release_velocity=release_velocity,
            )
        )
    return tuple(specs)


def handle_write_midi_clip(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track" or not getattr(track, "has_midi_input", False):
        raise CommandError("ERR_INVALID_PARAM", "Track '%s' is not a MIDI track." % track.name)

    clip_target = params.get("clip_target") or {"view": "session", "slot_index": 0}
    length_beats = float(params.get("length_beats", 16.0))
    if length_beats <= 0.0:
        raise CommandError("ERR_INVALID_PARAM", "length_beats must be > 0.")

    mode = str(params.get("mode", "replace")).lower()
    if mode not in ("replace", "append"):
        raise CommandError("ERR_INVALID_PARAM", "mode must be 'replace' or 'append'.")

    view = str(clip_target.get("view", "session")).lower()
    if view == "session":
        slot_index = int(clip_target.get("slot_index", 0))
        slot = _ensure_session_slot(live_song, track, slot_index)
        if not slot.has_clip:
            slot.create_clip(length_beats)
        clip = slot.clip
        if mode == "replace":
            span = max(_clip_note_span(clip), length_beats) + 4.0
            clip.remove_notes_extended(0, 128, 0.0, span)
            clip.looping = True
            # Respect Live's start < end invariant when resizing from a shifted/smaller clip
            if hasattr(clip, "start_marker") and float(getattr(clip, "start_marker", 0.0)) != 0.0:
                clip.start_marker = 0.0
            if float(getattr(clip, "loop_start", 0.0)) != 0.0:
                clip.loop_start = 0.0
            clip.loop_end = length_beats
            clip.end_marker = length_beats
    elif view == "arrangement":
        start_beat = float(clip_target.get("start_beat", 0.0))
        if mode == "append":
            existing = _find_arrangement_clip(track, start_beat, exact_start_only=False)
            clip = existing if existing is not None else track.create_midi_clip(start_beat, length_beats)
        else:
            existing = _find_arrangement_clip(track, start_beat, exact_start_only=True)
            if existing is not None:
                track.delete_clip(existing)
            clip = track.create_midi_clip(start_beat, length_beats)
    else:
        raise CommandError("ERR_INVALID_PARAM", "clip_target.view must be 'session' or 'arrangement'.")

    notes_payload = params.get("notes") or []
    out_of_bounds_count = 0
    if notes_payload:
        for n in notes_payload:
            if not isinstance(n, dict) or "pitch" not in n or "start_time" not in n or "duration" not in n:
                raise CommandError("ERR_INVALID_PARAM", "Each note requires 'pitch', 'start_time', and 'duration'.")
            if float(n["start_time"]) >= length_beats - 1e-6:
                out_of_bounds_count += 1
        specs = _build_note_specs(notes_payload)
        clip.add_new_notes(specs)

    if params.get("name"):
        clip.name = str(params["name"])
    if params.get("color_index") is not None and hasattr(clip, "color_index"):
        clip.color_index = int(params["color_index"])

    res = {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "view": view,
        "length_beats": round(float(clip.length), 4),
        "notes_written": len(notes_payload),
        "mode": mode,
    }
    if out_of_bounds_count > 0:
        res["warnings"] = [
            "%d note(s) start at or past clip length (%.2f beats) and will not play inside the loop."
            % (out_of_bounds_count, length_beats)
        ]
    return res


def handle_read_clip_notes(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Clips only exist on regular tracks.")
    clip = resolve_clip(live_song, track, params.get("clip_target") or {"view": "session", "slot_index": 0})
    if not clip.is_midi_clip:
        raise CommandError("ERR_INVALID_PARAM", "Target clip '%s' is not a MIDI clip." % clip.name)

    raw_notes = clip.get_notes_extended(0, 128, 0.0, _clip_note_span(clip))
    notes = []
    for n in raw_notes:
        notes.append(
            {
                "note_id": int(getattr(n, "note_id", 0)),
                "pitch": int(n.pitch),
                "start_time": round(float(n.start_time), 5),
                "duration": round(float(n.duration), 5),
                "velocity": round(float(n.velocity), 2),
                "mute": bool(n.mute),
                "probability": round(float(getattr(n, "probability", 1.0)), 3),
                "velocity_deviation": round(float(getattr(n, "velocity_deviation", 0.0)), 2),
            }
        )
    notes.sort(key=lambda item: (item["start_time"], item["pitch"]))

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "length_beats": round(float(clip.length), 4),
        "note_count": len(notes),
        "notes": notes,
    }


def handle_import_audio_clip(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track" or not getattr(track, "has_audio_input", False):
        raise CommandError("ERR_INVALID_PARAM", "Track '%s' is not an audio track." % track.name)

    file_path = str(params.get("file_path") or "").strip()
    if not file_path:
        raise CommandError("ERR_INVALID_PARAM", "file_path is required.")

    clip_target = params.get("clip_target") or {"view": "session", "slot_index": 0}
    view = str(clip_target.get("view", "session")).lower()

    if view == "session":
        slot_index = int(clip_target.get("slot_index", 0))
        slot = _ensure_session_slot(live_song, track, slot_index)
        if not callable(getattr(slot, "create_audio_clip", None)):
            raise CommandError(
                "ERR_LOM_UNSUPPORTED",
                "ClipSlot.create_audio_clip requires Ableton Live 12.0.5+.",
            )
        if slot.has_clip:
            slot.delete_clip()
        slot.create_audio_clip(file_path)
        clip = slot.clip
    elif view == "arrangement":
        start_beat = float(clip_target.get("start_beat", 0.0))
        if not callable(getattr(track, "create_audio_clip", None)):
            raise CommandError(
                "ERR_LOM_UNSUPPORTED",
                "Track.create_audio_clip is unavailable on this Live build; import into a session slot first.",
            )
        clip = track.create_audio_clip(file_path, start_beat)
    else:
        raise CommandError("ERR_INVALID_PARAM", "clip_target.view must be 'session' or 'arrangement'.")

    if params.get("name") and clip is not None:
        clip.name = str(params["name"])

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name if clip is not None else "",
        "length_beats": round(float(clip.length), 4) if clip is not None else 0.0,
        "file_path": file_path,
    }


def handle_edit_clip_properties(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Clips only exist on regular tracks.")
    clip = resolve_clip(live_song, track, params.get("clip_target") or {"view": "session", "slot_index": 0})

    # Phase 1: Validate all clip property edits before mutating Live clip state
    is_audio = bool(getattr(clip, "is_audio_clip", False))
    warp_mode_val = None
    if is_audio and params.get("warp_mode") is not None:
        warp_map = {
            "beats": 0,
            "tones": 1,
            "texture": 2,
            "repitch": 3,
            "complex": 4,
            "complex_pro": 6,
        }
        raw_wm = params["warp_mode"]
        raw_low = str(raw_wm).strip().lower()
        if raw_low in warp_map:
            warp_mode_val = warp_map[raw_low]
        else:
            try:
                warp_mode_val = int(raw_wm)
            except (TypeError, ValueError):
                raise CommandError(
                    "ERR_INVALID_PARAM",
                    "Invalid warp_mode '%s'. Choose from beats, tones, texture, repitch, complex, complex_pro."
                    % raw_wm,
                ) from None
        if warp_mode_val not in (0, 1, 2, 3, 4, 6):
            raise CommandError("ERR_INVALID_PARAM", "Unsupported numeric warp_mode %d." % warp_mode_val)

    new_start = float(params["loop_start_beat"]) if params.get("loop_start_beat") is not None else None
    new_end = float(params["loop_end_beat"]) if params.get("loop_end_beat") is not None else None
    if new_start is not None and (not math.isfinite(new_start) or new_start < 0.0):
        raise CommandError("ERR_INVALID_PARAM", "loop_start_beat must be a finite number >= 0.")
    if new_end is not None and (not math.isfinite(new_end) or new_end <= 0.0):
        raise CommandError("ERR_INVALID_PARAM", "loop_end_beat must be a finite number > 0.")
    if new_start is not None and new_end is not None:
        if new_start >= new_end:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "loop_start_beat (%.4f) must be < loop_end_beat (%.4f)." % (new_start, new_end),
            )
    elif new_start is not None:
        cur_end = float(getattr(clip, "loop_end", new_start + 1.0))
        if new_start >= cur_end:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "loop_start_beat (%.4f) must be < current loop_end (%.4f)." % (new_start, cur_end),
            )
    elif new_end is not None:
        cur_start = float(getattr(clip, "loop_start", 0.0))
        if new_end <= cur_start:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "loop_end_beat (%.4f) must be > current loop_start (%.4f)." % (new_end, cur_start),
            )

    # Phase 2: Commit validated mutations in LOM-safe order
    updated = {}
    if params.get("name") is not None:
        clip.name = str(params["name"])
        updated["name"] = clip.name
    if params.get("color_index") is not None and hasattr(clip, "color_index"):
        clip.color_index = int(params["color_index"])
        updated["color_index"] = int(clip.color_index)

    # Apply audio warping BEFORE loop properties (Live forbids looping=True on unwarped audio clips)
    if is_audio:
        if params.get("warping") is not None:
            clip.warping = bool(params["warping"])
            updated["warping"] = bool(clip.warping)
        if warp_mode_val is not None:
            clip.warp_mode = warp_mode_val
            updated["warp_mode"] = int(clip.warp_mode)
        if params.get("gain") is not None:
            clip.gain = max(0.0, min(1.0, float(params["gain"])))
            updated["gain"] = round(float(clip.gain), 4)
        if params.get("pitch_coarse") is not None:
            clip.pitch_coarse = max(-48, min(48, int(params["pitch_coarse"])))
            updated["pitch_coarse"] = int(clip.pitch_coarse)
        if params.get("pitch_fine") is not None:
            clip.pitch_fine = max(-50.0, min(50.0, float(params["pitch_fine"])))
            updated["pitch_fine"] = round(float(clip.pitch_fine), 2)

    if params.get("looping") is not None:
        clip.looping = bool(params["looping"])
        updated["looping"] = bool(clip.looping)

    if new_start is not None and new_end is not None:
        cur_end = float(getattr(clip, "loop_end", new_end))
        # Set loop_end first whenever shifting loop_start past the current loop_end
        if new_start >= cur_end:
            clip.loop_end = new_end
            clip.loop_start = new_start
        else:
            clip.loop_start = new_start
            clip.loop_end = new_end
        updated["loop_start_beat"] = round(float(clip.loop_start), 4)
        updated["loop_end_beat"] = round(float(clip.loop_end), 4)
    elif new_start is not None:
        clip.loop_start = new_start
        updated["loop_start_beat"] = round(float(clip.loop_start), 4)
    elif new_end is not None:
        clip.loop_end = new_end
        updated["loop_end_beat"] = round(float(clip.loop_end), 4)

    return {"track_index": track_idx, "clip_name": clip.name, "updated": updated}


def handle_duplicate_clip(ctx, params):
    """Clone a Session clip (MIDI/audio + clip properties + automation) to another slot or track."""
    live_song = ctx.get_song()
    src_track, src_kind, src_idx = resolve_track(live_song, params.get("source_track_ref"))
    if src_kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Source clips only exist on regular tracks.")

    target_ref = params.get("target_track_ref")
    if target_ref is not None:
        dst_track, dst_kind, dst_idx = resolve_track(live_song, target_ref)
        if dst_kind != "track":
            raise CommandError("ERR_INVALID_PARAM", "Target clips can only live on regular tracks.")
    else:
        dst_track, dst_kind, dst_idx = src_track, src_kind, src_idx

    src_slot_idx = int(params.get("source_slot_index", 0))
    dst_slot_idx = int(params.get("target_slot_index", 0))
    if src_slot_idx < 0 or src_slot_idx >= len(src_track.clip_slots):
        raise CommandError("ERR_CLIP_NOT_FOUND", "Source slot %d out of range." % src_slot_idx)
    src_slot = src_track.clip_slots[src_slot_idx]
    if not src_slot.has_clip:
        raise CommandError(
            "ERR_CLIP_NOT_FOUND",
            "No clip in source slot %d on track '%s'." % (src_slot_idx, src_track.name),
        )

    src_is_midi = bool(src_slot.clip.is_midi_clip)
    if src_is_midi and not getattr(dst_track, "has_midi_input", False):
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Cannot duplicate MIDI clip from '%s' onto non-MIDI track '%s'."
            % (src_track.name, dst_track.name),
        )
    if (not src_is_midi) and not getattr(dst_track, "has_audio_input", False):
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Cannot duplicate audio clip from '%s' onto non-audio track '%s'."
            % (src_track.name, dst_track.name),
        )

    if src_idx == dst_idx and src_slot_idx == dst_slot_idx:
        raise CommandError("ERR_INVALID_PARAM", "Source and target clip slots must be different.")

    dst_slot = _ensure_session_slot(live_song, dst_track, dst_slot_idx)
    overwrite = bool(params.get("overwrite", True))
    if dst_slot.has_clip and not overwrite:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Target slot %d on track '%s' already has a clip (pass overwrite=True to replace)."
            % (dst_slot_idx, dst_track.name),
        )

    dup_fn = getattr(src_slot, "duplicate_clip_to", None)
    if not callable(dup_fn):
        raise CommandError(
            "ERR_LOM_UNSUPPORTED",
            "ClipSlot.duplicate_clip_to is unavailable on this Live build.",
        )

    dup_fn(dst_slot)
    dst_clip = dst_slot.clip
    if dst_clip is not None:
        if params.get("name"):
            dst_clip.name = str(params["name"])
        if params.get("color_index") is not None and hasattr(dst_clip, "color_index"):
            dst_clip.color_index = int(params["color_index"])

    return {
        "duplicated": True,
        "source_track_index": src_idx,
        "source_track_name": src_track.name,
        "source_slot_index": src_slot_idx,
        "target_track_index": dst_idx,
        "target_track_name": dst_track.name,
        "target_slot_index": dst_slot_idx,
        "clip_name": dst_clip.name if dst_clip is not None else "",
        "length_beats": round(float(dst_clip.length), 4) if dst_clip is not None else 0.0,
        "is_midi_clip": bool(dst_clip.is_midi_clip) if dst_clip is not None else src_is_midi,
    }


def _note_to_dict(n):
    return {
        "note_id": int(getattr(n, "note_id", 0)),
        "pitch": int(n.pitch),
        "start_time": float(n.start_time),
        "duration": float(n.duration),
        "velocity": float(n.velocity),
        "mute": bool(getattr(n, "mute", False)),
        "probability": float(getattr(n, "probability", 1.0)),
        "velocity_deviation": float(getattr(n, "velocity_deviation", 0.0)),
        "release_velocity": float(getattr(n, "release_velocity", 64.0)),
    }


def _matches_note_filter(nd, *, start_beat, end_beat, pitches_set, pitch_min, pitch_max):
    t = nd["start_time"]
    if start_beat is not None and t < start_beat - 1e-5:
        return False
    if end_beat is not None and t >= end_beat - 1e-5:
        return False
    p = nd["pitch"]
    if pitches_set is not None and p not in pitches_set:
        return False
    if pitch_min is not None and p < pitch_min:
        return False
    if pitch_max is not None and p > pitch_max:
        return False
    return True


def handle_edit_clip_notes(ctx, params):
    """Surgical MIDI note edits (delete_range, trim_end, transpose, scale_velocity, delete_by_ids, modify_by_ids)."""
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Clips only exist on regular tracks.")

    clip = resolve_clip(live_song, track, params.get("clip_target") or {"view": "session", "slot_index": 0})
    if not clip.is_midi_clip:
        raise CommandError("ERR_INVALID_PARAM", "Target clip '%s' is not a MIDI clip." % clip.name)

    action = str(params.get("action") or "").strip().lower()
    if action in ("truncate_at", "pre_drop_gap"):
        action = "trim_end"
    valid_actions = (
        "delete_range",
        "trim_end",
        "transpose",
        "scale_velocity",
        "delete_by_ids",
        "modify_by_ids",
    )
    if action not in valid_actions:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Unsupported action '%s'. Choose from: %s" % (action, ", ".join(valid_actions)),
        )

    clip_len = float(clip.length)
    read_span = _clip_note_span(clip)
    raw_notes = list(clip.get_notes_extended(0, 128, 0.0, read_span))
    notes = [_note_to_dict(n) for n in raw_notes]

    start_beat = float(params["start_beat"]) if params.get("start_beat") is not None else None
    end_beat = float(params["end_beat"]) if params.get("end_beat") is not None else None
    pitches_raw = params.get("pitches")
    pitches_set = {int(p) for p in pitches_raw} if pitches_raw is not None else None
    pitch_min = int(params["pitch_min"]) if params.get("pitch_min") is not None else None
    pitch_max = int(params["pitch_max"]) if params.get("pitch_max") is not None else None

    ids_to_remove = []
    replacements = []
    kept_notes = []
    removed_count = 0
    modified_count = 0

    if action == "delete_range":
        if start_beat is None and end_beat is None and pitches_set is None and pitch_min is None and pitch_max is None:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "delete_range requires at least one of start_beat, end_beat, pitches, pitch_min, or pitch_max.",
            )
        for nd in notes:
            if _matches_note_filter(
                nd,
                start_beat=start_beat,
                end_beat=end_beat,
                pitches_set=pitches_set,
                pitch_min=pitch_min,
                pitch_max=pitch_max,
            ):
                ids_to_remove.append(nd["note_id"])
                removed_count += 1
            else:
                kept_notes.append(nd)

    elif action == "trim_end":
        if params.get("cut_beat") is not None:
            cut_beat = max(0.0, float(params["cut_beat"]))
        elif params.get("pre_drop_gap_beats") is not None:
            gap = max(0.0, float(params["pre_drop_gap_beats"]))
            cut_beat = max(0.0, clip_len - gap)
        elif end_beat is not None:
            cut_beat = max(0.0, end_beat)
        else:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "trim_end requires cut_beat, pre_drop_gap_beats, or end_beat.",
            )
        for nd in notes:
            pitch_ok = _matches_note_filter(
                nd,
                start_beat=None,
                end_beat=None,
                pitches_set=pitches_set,
                pitch_min=pitch_min,
                pitch_max=pitch_max,
            )
            if not pitch_ok:
                kept_notes.append(nd)
                continue
            if nd["start_time"] >= cut_beat - 1e-4:
                ids_to_remove.append(nd["note_id"])
                removed_count += 1
            elif nd["start_time"] + nd["duration"] > cut_beat + 1e-4:
                new_dur = cut_beat - nd["start_time"]
                ids_to_remove.append(nd["note_id"])
                if new_dur < 0.03125:
                    removed_count += 1
                else:
                    upd = dict(nd)
                    upd["duration"] = round(new_dur, 5)
                    replacements.append(upd)
                    kept_notes.append(upd)
                    modified_count += 1
            else:
                kept_notes.append(nd)

    elif action == "transpose":
        if params.get("semitones") is None:
            raise CommandError("ERR_INVALID_PARAM", "transpose requires semitones.")
        semitones = int(params["semitones"])
        for nd in notes:
            if _matches_note_filter(
                nd,
                start_beat=start_beat,
                end_beat=end_beat,
                pitches_set=pitches_set,
                pitch_min=pitch_min,
                pitch_max=pitch_max,
            ):
                new_pitch = max(0, min(127, nd["pitch"] + semitones))
                if new_pitch != nd["pitch"]:
                    upd = dict(nd)
                    upd["pitch"] = new_pitch
                    ids_to_remove.append(nd["note_id"])
                    replacements.append(upd)
                    kept_notes.append(upd)
                    modified_count += 1
                else:
                    kept_notes.append(nd)
            else:
                kept_notes.append(nd)

    elif action == "scale_velocity":
        vel_scale = float(params.get("velocity_scale", 1.0))
        vel_delta = float(params.get("velocity_delta", 0.0))
        for nd in notes:
            if _matches_note_filter(
                nd,
                start_beat=start_beat,
                end_beat=end_beat,
                pitches_set=pitches_set,
                pitch_min=pitch_min,
                pitch_max=pitch_max,
            ):
                new_vel = max(1, min(127, int(round(nd["velocity"] * vel_scale + vel_delta))))
                if abs(new_vel - nd["velocity"]) >= 0.5:
                    upd = dict(nd)
                    upd["velocity"] = float(new_vel)
                    ids_to_remove.append(nd["note_id"])
                    replacements.append(upd)
                    kept_notes.append(upd)
                    modified_count += 1
                else:
                    kept_notes.append(nd)
            else:
                kept_notes.append(nd)

    elif action == "delete_by_ids":
        raw_ids = params.get("note_ids") or []
        if not raw_ids:
            raise CommandError("ERR_INVALID_PARAM", "delete_by_ids requires a non-empty note_ids list.")
        target_ids = {int(i) for i in raw_ids}
        for nd in notes:
            if nd["note_id"] in target_ids:
                ids_to_remove.append(nd["note_id"])
                removed_count += 1
            else:
                kept_notes.append(nd)

    elif action == "modify_by_ids":
        mods = params.get("modifications") or []
        if not mods:
            raise CommandError("ERR_INVALID_PARAM", "modify_by_ids requires a non-empty modifications list.")
        mod_map = {int(m["note_id"]): m for m in mods if "note_id" in m}
        for nd in notes:
            patch = mod_map.get(nd["note_id"])
            if patch is not None:
                upd = dict(nd)
                for field in (
                    "pitch",
                    "start_time",
                    "duration",
                    "velocity",
                    "mute",
                    "probability",
                    "velocity_deviation",
                    "release_velocity",
                ):
                    if field in patch and patch[field] is not None:
                        upd[field] = patch[field]
                ids_to_remove.append(nd["note_id"])
                replacements.append(upd)
                kept_notes.append(upd)
                modified_count += 1
            else:
                kept_notes.append(nd)

    if ids_to_remove:
        remove_by_id_fn = getattr(clip, "remove_notes_by_id", None)
        if callable(remove_by_id_fn) and all(nid > 0 for nid in ids_to_remove):
            remove_by_id_fn(ids_to_remove)
            if replacements:
                clip.add_new_notes(_build_note_specs(replacements))
        else:
            clip.remove_notes_extended(0, 128, 0.0, read_span + 4.0)
            if kept_notes:
                clip.add_new_notes(_build_note_specs(kept_notes))

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "action": action,
        "length_beats": round(clip_len, 4),
        "removed_count": removed_count,
        "modified_count": modified_count,
        "remaining_note_count": len(kept_notes),
    }
