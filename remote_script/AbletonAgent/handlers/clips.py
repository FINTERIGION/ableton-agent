"""MIDI clip writing/reading (Live 12 extended API), audio clip import, and clip properties."""

from .common import CommandError, resolve_track


def _ensure_session_slot(live_song, track, slot_index):
    if slot_index < 0:
        raise CommandError("ERR_INVALID_PARAM", "slot_index must be >= 0.")
    while slot_index >= len(track.clip_slots):
        live_song.create_scene(-1)
    return track.clip_slots[slot_index]


def _find_arrangement_clip(track, start_beat, tolerance=0.05):
    for c in getattr(track, "arrangement_clips", []):
        if abs(float(c.start_time) - float(start_beat)) <= tolerance:
            return c
    for c in getattr(track, "arrangement_clips", []):
        if float(c.start_time) <= float(start_beat) < float(c.end_time):
            return c
    return None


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
            clip.remove_notes_extended(0, 128, 0.0, max(float(clip.length), length_beats) + 4.0)
            clip.loop_start = 0.0
            clip.loop_end = length_beats
            clip.end_marker = length_beats
            clip.looping = True
    elif view == "arrangement":
        start_beat = float(clip_target.get("start_beat", 0.0))
        existing = _find_arrangement_clip(track, start_beat)
        if existing is not None and mode == "append":
            clip = existing
        else:
            if existing is not None:
                track.delete_clip(existing)
            clip = track.create_midi_clip(start_beat, length_beats)
    else:
        raise CommandError("ERR_INVALID_PARAM", "clip_target.view must be 'session' or 'arrangement'.")

    notes_payload = params.get("notes") or []
    if notes_payload:
        specs = _build_note_specs(notes_payload)
        clip.add_new_notes(specs)

    if params.get("name"):
        clip.name = str(params["name"])
    if params.get("color_index") is not None and hasattr(clip, "color_index"):
        clip.color_index = int(params["color_index"])

    return {
        "track_index": track_idx,
        "track_name": track.name,
        "clip_name": clip.name,
        "view": view,
        "length_beats": round(float(clip.length), 4),
        "notes_written": len(notes_payload),
        "mode": mode,
    }


def handle_read_clip_notes(ctx, params):
    live_song = ctx.get_song()
    track, kind, track_idx = resolve_track(live_song, params.get("track_ref"))
    if kind != "track":
        raise CommandError("ERR_INVALID_PARAM", "Clips only exist on regular tracks.")
    clip = resolve_clip(live_song, track, params.get("clip_target") or {"view": "session", "slot_index": 0})
    if not clip.is_midi_clip:
        raise CommandError("ERR_INVALID_PARAM", "Target clip '%s' is not a MIDI clip." % clip.name)

    raw_notes = clip.get_notes_extended(0, 128, 0.0, float(clip.length))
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

    updated = {}
    if params.get("name") is not None:
        clip.name = str(params["name"])
        updated["name"] = clip.name
    if params.get("color_index") is not None and hasattr(clip, "color_index"):
        clip.color_index = int(params["color_index"])
        updated["color_index"] = int(clip.color_index)
    if params.get("looping") is not None:
        clip.looping = bool(params["looping"])
        updated["looping"] = bool(clip.looping)
    if params.get("loop_start_beat") is not None:
        clip.loop_start = float(params["loop_start_beat"])
        updated["loop_start_beat"] = round(float(clip.loop_start), 4)
    if params.get("loop_end_beat") is not None:
        clip.loop_end = float(params["loop_end_beat"])
        updated["loop_end_beat"] = round(float(clip.loop_end), 4)

    if getattr(clip, "is_audio_clip", False):
        if params.get("warping") is not None:
            clip.warping = bool(params["warping"])
            updated["warping"] = bool(clip.warping)
        if params.get("warp_mode") is not None:
            warp_map = {
                "beats": 0,
                "tones": 1,
                "texture": 2,
                "repitch": 3,
                "complex": 4,
                "complex_pro": 6,
            }
            raw_wm = params["warp_mode"]
            clip.warp_mode = warp_map[str(raw_wm).lower()] if str(raw_wm).lower() in warp_map else int(raw_wm)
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

    return {"track_index": track_idx, "clip_name": clip.name, "updated": updated}
