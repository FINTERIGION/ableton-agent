"""Song-level overview, global settings, locators, and transport playback handlers."""

from .common import CommandError, resolve_track, track_kind_str


def _beats_per_bar(live_song):
    num = int(getattr(live_song, "signature_numerator", 4))
    den = int(getattr(live_song, "signature_denominator", 4))
    return float(num) * (4.0 / float(den))


def _summarize_track(ctx, track, idx, kind):
    mixer_dev = track.mixer_device
    vol_param = mixer_dev.volume
    vol_db = ctx.volume_mapper.value_to_db(vol_param, vol_param.value)
    pan_val = round(float(mixer_dev.panning.value), 3)
    can_arm = bool(getattr(track, "can_be_armed", False))
    armed = bool(track.arm) if can_arm else False

    session_clips = 0
    if kind == "track":
        session_clips = sum(1 for slot in track.clip_slots if slot.has_clip)
    arr_clips = len(list(getattr(track, "arrangement_clips", []))) if kind == "track" else 0

    return {
        "index": idx,
        "kind": kind,
        "type": track_kind_str(track) if kind == "track" else kind,
        "name": track.name,
        "volume_db": vol_db,
        "pan": pan_val,
        "mute": bool(getattr(track, "mute", False)) if kind != "master" else False,
        "solo": bool(getattr(track, "solo", False)) if kind != "master" else False,
        "armed": armed,
        "devices": [d.name for d in track.devices],
        "session_clip_count": session_clips,
        "arrangement_clip_count": arr_clips,
    }


def handle_get_project_overview(ctx, params):
    live_song = ctx.get_song()
    bpb = _beats_per_bar(live_song)

    locators = []
    for cp in getattr(live_song, "cue_points", []):
        locators.append(
            {
                "name": cp.name,
                "time_beats": round(float(cp.time), 4),
                "bar": round(float(cp.time) / bpb + 1.0, 3),
            }
        )
    locators.sort(key=lambda item: item["time_beats"])

    tracks_summary = [
        _summarize_track(ctx, t, i, "track") for i, t in enumerate(live_song.tracks)
    ]
    returns_summary = [
        _summarize_track(ctx, rt, i, "return") for i, rt in enumerate(live_song.return_tracks)
    ]
    master_summary = _summarize_track(ctx, live_song.master_track, -1, "master")

    return {
        "state_revision": ctx.state_revision,
        "tempo": round(float(live_song.tempo), 3),
        "signature_numerator": int(live_song.signature_numerator),
        "signature_denominator": int(live_song.signature_denominator),
        "beats_per_bar": bpb,
        "root_note": int(getattr(live_song, "root_note", 0))
        if hasattr(live_song, "root_note")
        else None,
        "scale_name": str(getattr(live_song, "scale_name", ""))
        if hasattr(live_song, "scale_name")
        else None,
        "scale_mode": bool(getattr(live_song, "scale_mode", False))
        if hasattr(live_song, "scale_mode")
        else None,
        "is_playing": bool(live_song.is_playing),
        "current_beat": round(float(live_song.current_song_time), 4),
        "current_bar": round(float(live_song.current_song_time) / bpb + 1.0, 3),
        "loop": bool(live_song.loop),
        "loop_start_beat": round(float(live_song.loop_start), 4),
        "loop_length_beats": round(float(live_song.loop_length), 4),
        "back_to_arranger": bool(getattr(live_song, "back_to_arranger", False)),
        "scene_count": len(live_song.scenes),
        "locators": locators,
        "tracks": tracks_summary,
        "return_tracks": returns_summary,
        "master_track": master_summary,
    }


def handle_set_song_settings(ctx, params):
    live_song = ctx.get_song()
    updated = {}

    if "bpm" in params and params["bpm"] is not None:
        bpm = float(params["bpm"])
        if bpm < 20.0 or bpm > 999.0:
            raise CommandError("ERR_INVALID_PARAM", "bpm must be between 20 and 999.")
        live_song.tempo = bpm
        updated["bpm"] = round(float(live_song.tempo), 3)

    if "signature_numerator" in params and params["signature_numerator"] is not None:
        live_song.signature_numerator = int(params["signature_numerator"])
        updated["signature_numerator"] = int(live_song.signature_numerator)

    if "signature_denominator" in params and params["signature_denominator"] is not None:
        live_song.signature_denominator = int(params["signature_denominator"])
        updated["signature_denominator"] = int(live_song.signature_denominator)

    if "root_note" in params and params["root_note"] is not None:
        if hasattr(live_song, "root_note"):
            rn = int(params["root_note"])
            if rn < 0 or rn > 11:
                raise CommandError("ERR_INVALID_PARAM", "root_note must be 0..11.")
            live_song.root_note = rn
            updated["root_note"] = int(live_song.root_note)

    if "scale_name" in params and params["scale_name"] is not None:
        if hasattr(live_song, "scale_name"):
            live_song.scale_name = str(params["scale_name"])
            updated["scale_name"] = str(live_song.scale_name)

    if "scale_mode" in params and params["scale_mode"] is not None:
        if hasattr(live_song, "scale_mode"):
            live_song.scale_mode = bool(params["scale_mode"])
            updated["scale_mode"] = bool(live_song.scale_mode)

    if "groove_amount" in params and params["groove_amount"] is not None:
        if hasattr(live_song, "groove_amount"):
            ga = max(0.0, min(1.3125, float(params["groove_amount"])))
            live_song.groove_amount = ga
            updated["groove_amount"] = round(float(live_song.groove_amount), 4)

    return {"updated": updated}


def _find_cue_at(live_song, time_beats, tolerance=0.01):
    for cp in getattr(live_song, "cue_points", []):
        if abs(float(cp.time) - float(time_beats)) <= tolerance:
            return cp
    return None


def handle_set_locators(ctx, params):
    live_song = ctx.get_song()
    locators = params.get("locators") or []
    clear_existing = bool(params.get("clear_existing", False))

    orig_time = float(live_song.current_song_time)
    was_playing = bool(live_song.is_playing)
    if was_playing:
        live_song.stop_playing()

    applied = []
    pending_renames = []
    try:
        if clear_existing:
            existing_times = [float(cp.time) for cp in list(getattr(live_song, "cue_points", []))]
            for t_val in existing_times:
                live_song.current_song_time = t_val
                live_song.set_or_delete_cue()

        for item in locators:
            name = str(item["name"])
            time_beats = float(item["time_beats"])
            if time_beats < 0.0:
                raise CommandError("ERR_INVALID_PARAM", "Locator time_beats must be >= 0.")

            existing = _find_cue_at(live_song, time_beats)
            if existing is not None:
                existing.name = name
                applied.append({"name": existing.name, "time_beats": round(float(existing.time), 4), "action": "renamed"})
            else:
                live_song.current_song_time = time_beats
                live_song.set_or_delete_cue()
                created = _find_cue_at(live_song, time_beats)
                if created is not None:
                    created.name = name
                    applied.append({"name": created.name, "time_beats": round(float(created.time), 4), "action": "created"})
                else:
                    # Live 12 commits cue points asynchronously when multiple cues are added rapidly;
                    # schedule a lightweight post-tick pass to ensure creation & naming finish cleanly.
                    pending_renames.append((time_beats, name))
                    applied.append({"name": name, "time_beats": round(time_beats, 4), "action": "scheduled"})

        if pending_renames and callable(getattr(ctx, "schedule_message", None)):
            pending_tuple = tuple(pending_renames)

            def _finalize_pending_cues(remaining=pending_tuple, restore_time=orig_time):
                if not remaining:
                    try:
                        live_song.current_song_time = restore_time
                    except Exception:
                        pass
                    return
                t_beats, cue_name = remaining[0]
                rest = remaining[1:]
                try:
                    cp = _find_cue_at(live_song, t_beats)
                    if cp is None:
                        live_song.current_song_time = t_beats
                        live_song.set_or_delete_cue()
                        cp = _find_cue_at(live_song, t_beats)
                    if cp is not None:
                        cp.name = cue_name
                    else:
                        # Retry naming on next tick after toggle commits
                        ctx.schedule_message(1, lambda tb=t_beats, nm=cue_name: _rename_cue_if_present(live_song, tb, nm))
                except Exception:
                    pass
                ctx.schedule_message(1, lambda r=rest, rt=restore_time: _finalize_pending_cues(r, rt))

            ctx.schedule_message(1, _finalize_pending_cues)
    finally:
        if not pending_renames:
            live_song.current_song_time = orig_time

    return {"locators": applied}


def _rename_cue_if_present(live_song, time_beats, name):
    cp = _find_cue_at(live_song, time_beats)
    if cp is not None:
        cp.name = name


def handle_play_section(ctx, params):
    live_song = ctx.get_song()
    action = str(params.get("action", "play")).lower()
    if action == "stop":
        live_song.stop_playing()
        if params.get("stop_clips", False):
            live_song.stop_all_clips()
        return {"is_playing": False, "action": "stop"}

    mode = str(params.get("mode", "arrangement")).lower()
    stop_first = bool(params.get("stop_first", True))
    if stop_first and live_song.is_playing:
        live_song.stop_playing()

    if mode == "session":
        scene_index = params.get("scene_index")
        clip_slots = params.get("clip_slots") or []
        fired = []

        if clip_slots:
            for item in clip_slots:
                track, kind, idx = resolve_track(live_song, item["track_ref"])
                if kind != "track":
                    raise CommandError("ERR_INVALID_PARAM", "Session clips only exist on regular tracks.")
                slot_idx = int(item["slot_index"])
                if slot_idx < 0 or slot_idx >= len(track.clip_slots):
                    raise CommandError("ERR_CLIP_NOT_FOUND", "Clip slot %d out of range." % slot_idx)
                slot = track.clip_slots[slot_idx]
                if slot.has_clip:
                    slot.fire()
                    fired.append({"track_index": idx, "slot_index": slot_idx})
        elif scene_index is not None:
            s_idx = int(scene_index)
            if s_idx < 0 or s_idx >= len(live_song.scenes):
                raise CommandError("ERR_INVALID_PARAM", "Scene index %d out of range." % s_idx)
            live_song.scenes[s_idx].fire()
            fired.append({"scene_index": s_idx})
        else:
            for idx, track in enumerate(live_song.tracks):
                if len(track.clip_slots) > 0 and track.clip_slots[0].has_clip:
                    track.clip_slots[0].fire()
                    fired.append({"track_index": idx, "slot_index": 0})

        if not live_song.is_playing:
            live_song.start_playing()
        return {"is_playing": True, "mode": "session", "fired": fired}

    # Arrangement mode: stop Session override, clear back_to_arranger, position playhead,
    # and call continue_playing() so Live starts at exact start_beat instead of last mouse marker.
    live_song.stop_all_clips()
    if hasattr(live_song, "back_to_arranger"):
        live_song.back_to_arranger = False

    start_beat = float(params.get("start_beat", 0.0))
    end_beat = params.get("end_beat")
    loop = bool(params.get("loop", False))

    if end_beat is not None and float(end_beat) > start_beat:
        live_song.loop_start = start_beat
        live_song.loop_length = float(end_beat) - start_beat
        live_song.loop = loop
    else:
        live_song.loop = loop

    live_song.current_song_time = start_beat
    if callable(getattr(live_song, "continue_playing", None)):
        live_song.continue_playing()
    else:
        live_song.start_playing()

    # Reinforce back_to_arranger=False on next tick in case Live toggled it during clip stop
    if hasattr(live_song, "back_to_arranger") and callable(getattr(ctx, "schedule_message", None)):
        def _clear_back_to_arranger():
            try:
                if getattr(live_song, "back_to_arranger", False):
                    live_song.back_to_arranger = False
            except Exception:
                pass
        ctx.schedule_message(1, _clear_back_to_arranger)

    return {
        "is_playing": True,
        "mode": "arrangement",
        "start_beat": start_beat,
        "end_beat": float(end_beat) if end_beat is not None else None,
        "loop": bool(live_song.loop),
        "back_to_arranger": bool(getattr(live_song, "back_to_arranger", False)),
    }
