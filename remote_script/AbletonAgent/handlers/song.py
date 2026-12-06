"""Song-level overview, global settings, locators, and transport playback handlers."""

import math

from .common import CommandError, DeferredResponse, check_revision, resolve_track, track_kind_str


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


def _read_clip_notes_bounded(clip, max_notes):
    if not getattr(clip, "is_midi_clip", False):
        return []
    span = max(0.25, float(getattr(clip, "length", 4.0)))
    raw = []
    try:
        if callable(getattr(clip, "get_notes_extended", None)):
            raw = list(clip.get_notes_extended(0, 128, 0.0, span))
        elif callable(getattr(clip, "get_notes", None)):
            raw = list(clip.get_notes(0.0, 0, span, 128))
    except Exception:
        return []

    notes = []
    for n in raw[:max_notes]:
        if hasattr(n, "pitch"):
            notes.append(
                {
                    "pitch": int(n.pitch),
                    "start_time": round(float(n.start_time), 4),
                    "duration": round(float(n.duration), 4),
                    "velocity": round(float(getattr(n, "velocity", 96.0)), 1),
                }
            )
        elif isinstance(n, (tuple, list)) and len(n) >= 4:
            notes.append(
                {
                    "pitch": int(n[0]),
                    "start_time": round(float(n[1]), 4),
                    "duration": round(float(n[2]), 4),
                    "velocity": round(float(n[3]), 1),
                }
            )
    return notes


def handle_get_musical_context(ctx, params):
    """Single-roundtrip snapshot of scenes, tracks, devices, drum pads, and bounded clip notes."""
    live_song = ctx.get_song()
    bpb = _beats_per_bar(live_song)
    max_tracks = max(1, min(32, int(params.get("max_tracks", 16))))
    max_notes = max(16, min(512, int(params.get("max_notes_per_clip", 256))))
    include_arr = bool(params.get("include_arrangement", False))

    scene_names = [
        {"index": i, "name": str(getattr(sc, "name", ""))}
        for i, sc in enumerate(list(live_song.scenes)[:16])
    ]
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

    tracks_ctx = []
    for i, track in enumerate(list(live_song.tracks)[:max_tracks]):
        summary = _summarize_track(ctx, track, i, "track")
        drum_pads = {}
        for dev in getattr(track, "devices", []):
            if getattr(dev, "can_have_drum_pads", False):
                for pad in getattr(dev, "drum_pads", []):
                    if getattr(pad, "chains", None):
                        drum_pads[int(pad.note)] = str(pad.name)
                break

        s_clips = []
        for s_idx, slot in enumerate(getattr(track, "clip_slots", [])):
            if not slot.has_clip:
                continue
            c = slot.clip
            s_clips.append(
                {
                    "slot_index": s_idx,
                    "name": c.name,
                    "length_beats": round(float(c.length), 4),
                    "is_midi_clip": bool(c.is_midi_clip),
                    "notes": _read_clip_notes_bounded(c, max_notes),
                }
            )

        a_clips = []
        if include_arr:
            for c_idx, c in enumerate(list(getattr(track, "arrangement_clips", []))[:16]):
                a_clips.append(
                    {
                        "index": c_idx,
                        "name": c.name,
                        "start_beat": round(float(c.start_time), 4),
                        "end_beat": round(float(c.end_time), 4),
                        "length_beats": round(float(c.length), 4),
                        "is_midi_clip": bool(c.is_midi_clip),
                        "notes": _read_clip_notes_bounded(c, max_notes),
                    }
                )

        summary["drum_pads"] = drum_pads
        summary["session_clips"] = s_clips
        if include_arr:
            summary["arrangement_clips"] = a_clips
        tracks_ctx.append(summary)

    return {
        "state_revision": ctx.state_revision,
        "tempo": round(float(live_song.tempo), 3),
        "signature_numerator": int(live_song.signature_numerator),
        "signature_denominator": int(live_song.signature_denominator),
        "beats_per_bar": bpb,
        "root_note": int(getattr(live_song, "root_note", 0)) if hasattr(live_song, "root_note") else None,
        "scale_name": str(getattr(live_song, "scale_name", "")) if hasattr(live_song, "scale_name") else None,
        "scale_mode": bool(getattr(live_song, "scale_mode", False)) if hasattr(live_song, "scale_mode") else None,
        "scenes": scene_names,
        "locators": locators,
        "tracks": tracks_ctx,
    }


def handle_set_song_settings(ctx, params):
    live_song = ctx.get_song()
    updated = {}

    # Validate all inputs before mutating any Live state
    bpm = None
    if "bpm" in params and params["bpm"] is not None:
        bpm = float(params["bpm"])
        if not math.isfinite(bpm) or bpm < 20.0 or bpm > 999.0:
            raise CommandError("ERR_INVALID_PARAM", "bpm must be a finite number between 20 and 999.")

    sig_num = None
    if "signature_numerator" in params and params["signature_numerator"] is not None:
        sig_num = int(params["signature_numerator"])
        if sig_num < 1 or sig_num > 99:
            raise CommandError("ERR_INVALID_PARAM", "signature_numerator must be between 1 and 99.")

    sig_den = None
    if "signature_denominator" in params and params["signature_denominator"] is not None:
        sig_den = int(params["signature_denominator"])
        if sig_den not in (1, 2, 4, 8, 16):
            raise CommandError(
                "ERR_INVALID_PARAM",
                "signature_denominator must be one of 1, 2, 4, 8, 16; got %d." % sig_den,
            )

    rn = None
    if "root_note" in params and params["root_note"] is not None:
        rn = int(params["root_note"])
        if rn < 0 or rn > 11:
            raise CommandError("ERR_INVALID_PARAM", "root_note must be 0..11.")

    ga = None
    if "groove_amount" in params and params["groove_amount"] is not None:
        raw_ga = float(params["groove_amount"])
        if not math.isfinite(raw_ga):
            raise CommandError("ERR_INVALID_PARAM", "groove_amount must be finite.")
        ga = max(0.0, min(1.3125, raw_ga))

    req_scale = None
    if "scale_name" in params and params["scale_name"] is not None:
        req_scale = str(params["scale_name"]).strip()
        if not req_scale:
            raise CommandError("ERR_INVALID_PARAM", "scale_name must be non-empty.")

    # Validate scale_name acceptance with Live BEFORE mutating tempo/signature/root_note
    if req_scale is not None and hasattr(live_song, "scale_name"):
        prev_scale = str(getattr(live_song, "scale_name", ""))
        try:
            live_song.scale_name = req_scale
        except Exception as exc:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Ableton Live rejected scale_name '%s': %s" % (req_scale, exc),
            ) from None
        actual_scale = str(live_song.scale_name)
        if actual_scale.strip().lower() != req_scale.lower():
            try:
                live_song.scale_name = prev_scale
            except Exception:
                pass
            raise CommandError(
                "ERR_INVALID_PARAM",
                "Ableton Live does not recognize scale_name '%s' (reverted from '%s' to '%s')."
                % (req_scale, actual_scale, prev_scale),
                {"requested_scale": req_scale, "live_fallback_scale": actual_scale},
            )
        updated["scale_name"] = actual_scale

    if bpm is not None:
        live_song.tempo = bpm
        updated["bpm"] = round(float(live_song.tempo), 3)

    if sig_num is not None:
        live_song.signature_numerator = sig_num
        updated["signature_numerator"] = int(live_song.signature_numerator)

    if sig_den is not None:
        live_song.signature_denominator = sig_den
        updated["signature_denominator"] = int(live_song.signature_denominator)

    if rn is not None and hasattr(live_song, "root_note"):
        live_song.root_note = rn
        updated["root_note"] = int(live_song.root_note)

    if "scale_mode" in params and params["scale_mode"] is not None:
        if hasattr(live_song, "scale_mode"):
            live_song.scale_mode = bool(params["scale_mode"])
            updated["scale_mode"] = bool(live_song.scale_mode)

    if ga is not None and hasattr(live_song, "groove_amount"):
        live_song.groove_amount = ga
        updated["groove_amount"] = round(float(live_song.groove_amount), 4)

    return {"updated": updated}


def _find_cue_at(live_song, time_beats, tolerance=0.01):
    for cp in getattr(live_song, "cue_points", []):
        if abs(float(cp.time) - float(time_beats)) <= tolerance:
            return cp
    return None


def _normalize_locators_input(raw_locators, tolerance=0.01):
    ordered = []
    for item in raw_locators:
        if not isinstance(item, dict) or "name" not in item or "time_beats" not in item:
            raise CommandError("ERR_INVALID_PARAM", "Each locator requires 'name' and 'time_beats'.")
        name = str(item["name"])
        time_beats = float(item["time_beats"])
        if not math.isfinite(time_beats) or time_beats < 0.0:
            raise CommandError("ERR_INVALID_PARAM", "Locator time_beats must be a finite number >= 0.")
        replaced = False
        for idx, (existing_t, _existing_name) in enumerate(ordered):
            if abs(existing_t - time_beats) <= tolerance:
                ordered[idx] = (time_beats, name)
                replaced = True
                break
        if not replaced:
            ordered.append((time_beats, name))
    return ordered


def handle_set_locators(ctx, params):
    check_revision(ctx, params)
    live_song = ctx.get_song()
    normalized_locators = _normalize_locators_input(params.get("locators") or [])
    clear_existing = bool(params.get("clear_existing", False))
    has_scheduler = callable(getattr(ctx, "schedule_message", None))

    orig_time = float(live_song.current_song_time)
    if bool(live_song.is_playing):
        live_song.stop_playing()

    if not has_scheduler:
        has_undo_tx = callable(getattr(live_song, "begin_undo_step", None)) and callable(
            getattr(live_song, "end_undo_step", None)
        )
        if has_undo_tx:
            live_song.begin_undo_step()
        applied = []
        cleared_count = 0
        try:
            if clear_existing:
                existing_times = [float(cp.time) for cp in list(getattr(live_song, "cue_points", []))]
                for t_val in existing_times:
                    live_song.current_song_time = t_val
                    live_song.set_or_delete_cue()
                    cleared_count += 1
            for time_beats, name in normalized_locators:
                existing = _find_cue_at(live_song, time_beats)
                if existing is not None:
                    existing.name = name
                    applied.append(
                        {"name": existing.name, "time_beats": round(float(existing.time), 4), "action": "renamed"}
                    )
                else:
                    live_song.current_song_time = time_beats
                    live_song.set_or_delete_cue()
                    created = _find_cue_at(live_song, time_beats)
                    if created is not None:
                        created.name = name
                    applied.append({"name": name, "time_beats": round(time_beats, 4), "action": "created"})
            if hasattr(ctx, "bump_revision"):
                ctx.bump_revision()
        finally:
            live_song.current_song_time = orig_time
            if has_undo_tx:
                live_song.end_undo_step()
        return {"locators": applied, "cleared_count": cleared_count}

    # Live 12 commits current_song_time across main-thread ticks before set_or_delete_cue() sees it.
    # Run clear -> create/rename -> restore cursor sequentially across ticks via DeferredResponse.
    def _run_deferred(resolve, reject):
        applied = []
        state = {"cleared": 0}
        delete_queue = (
            [float(cp.time) for cp in list(getattr(live_song, "cue_points", []))]
            if clear_existing
            else []
        )
        create_queue = list(normalized_locators)

        def _restore_cursor():
            try:
                live_song.current_song_time = orig_time
            except Exception:
                pass

        def _reject_clean(exc):
            _restore_cursor()
            if hasattr(ctx, "bump_revision"):
                ctx.bump_revision()
            reject(exc)

        def _finish():
            _restore_cursor()
            if hasattr(ctx, "bump_revision"):
                ctx.bump_revision()
            resolve({"locators": applied, "cleared_count": state["cleared"]})

        def _process_creates():
            if getattr(ctx, "_disconnected", False):
                _reject_clean(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                return
            try:
                while create_queue:
                    t_beats, cue_name = create_queue.pop(0)
                    existing = _find_cue_at(live_song, t_beats)
                    if existing is not None:
                        existing.name = cue_name
                        applied.append(
                            {
                                "name": existing.name,
                                "time_beats": round(float(existing.time), 4),
                                "action": "renamed",
                            }
                        )
                        continue

                    # Park cursor and wait 1 tick before toggling cue on so Live uses exact t_beats
                    live_song.current_song_time = t_beats

                    def _toggle_create(tb=t_beats, nm=cue_name, seek_attempt=0):
                        if getattr(ctx, "_disconnected", False):
                            _reject_clean(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                            return
                        try:
                            if abs(float(live_song.current_song_time) - tb) > 0.02 and seek_attempt < 2:
                                live_song.current_song_time = tb
                                ctx.schedule_message(
                                    1, lambda t=tb, n=nm, a=seek_attempt + 1: _toggle_create(t, n, a)
                                )
                                return
                            cp = _find_cue_at(live_song, tb)
                            if cp is not None:
                                cp.name = nm
                                applied.append(
                                    {"name": cp.name, "time_beats": round(float(cp.time), 4), "action": "renamed"}
                                )
                                _process_creates()
                                return
                            live_song.set_or_delete_cue()

                            def _name_created(tb2=tb, nm2=nm, name_attempt=0):
                                if getattr(ctx, "_disconnected", False):
                                    _reject_clean(
                                        CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down.")
                                    )
                                    return
                                try:
                                    created = _find_cue_at(live_song, tb2)
                                    if created is None and name_attempt < 2:
                                        ctx.schedule_message(
                                            1, lambda t=tb2, n=nm2, a=name_attempt + 1: _name_created(t, n, a)
                                        )
                                        return
                                    if created is not None:
                                        created.name = nm2
                                        applied.append(
                                            {
                                                "name": created.name,
                                                "time_beats": round(float(created.time), 4),
                                                "action": "created",
                                            }
                                        )
                                    else:
                                        applied.append(
                                            {"name": nm2, "time_beats": round(tb2, 4), "action": "unverified"}
                                        )
                                    _process_creates()
                                except Exception as exc:
                                    _reject_clean(exc)

                            ctx.schedule_message(1, _name_created)
                        except Exception as exc:
                            _reject_clean(exc)

                    ctx.schedule_message(1, _toggle_create)
                    return

                _finish()
            except Exception as exc:
                _reject_clean(exc)

        def _process_deletes():
            if getattr(ctx, "_disconnected", False):
                _reject_clean(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                return
            try:
                while delete_queue:
                    t_val = delete_queue.pop(0)
                    cp = _find_cue_at(live_song, t_val)
                    if cp is None:
                        continue
                    live_song.current_song_time = float(cp.time)

                    def _toggle_delete(tb=float(cp.time), seek_attempt=0):
                        if getattr(ctx, "_disconnected", False):
                            _reject_clean(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                            return
                        try:
                            if abs(float(live_song.current_song_time) - tb) > 0.02 and seek_attempt < 2:
                                live_song.current_song_time = tb
                                ctx.schedule_message(
                                    1, lambda t=tb, a=seek_attempt + 1: _toggle_delete(t, a)
                                )
                                return
                            if _find_cue_at(live_song, tb) is not None:
                                live_song.set_or_delete_cue()
                                state["cleared"] += 1
                            ctx.schedule_message(1, _process_deletes)
                        except Exception as exc:
                            _reject_clean(exc)

                    ctx.schedule_message(1, _toggle_delete)
                    return

                _process_creates()
            except Exception as exc:
                _reject_clean(exc)

        _process_deletes()

    return DeferredResponse(_run_deferred)


def _stop_all_clips_immediate(live_song):
    """Stop all Session clips immediately (unquantized=False when supported by Live LOM)."""
    stop_fn = getattr(live_song, "stop_all_clips", None)
    if not callable(stop_fn):
        return
    try:
        stop_fn(False)
    except TypeError:
        stop_fn()


def _apply_loop_settings(live_song, start_beat, end_beat, loop):
    if end_beat is not None and float(end_beat) > start_beat:
        live_song.loop_start = start_beat
        live_song.loop_length = float(end_beat) - start_beat
    live_song.loop = bool(loop)


def _start_arrangement_playback(live_song, start_beat):
    live_song.current_song_time = start_beat
    if callable(getattr(live_song, "continue_playing", None)):
        live_song.continue_playing()
    else:
        live_song.start_playing()
    # Guard against continue_playing() resuming from a stale paused cursor:
    # re-anchoring current_song_time immediately ensures exact start_beat.
    if abs(float(live_song.current_song_time) - start_beat) > 0.05:
        live_song.current_song_time = start_beat


def _build_arrangement_state(live_song, start_beat, end_beat, bpb, action):
    cur_beat = float(live_song.current_song_time)
    return {
        "action": action,
        "is_playing": bool(live_song.is_playing),
        "mode": "arrangement",
        "start_beat": round(start_beat, 4),
        "end_beat": round(float(end_beat), 4) if end_beat is not None else None,
        "current_beat": round(cur_beat, 4),
        "current_bar": round(cur_beat / bpb + 1.0, 3),
        "loop": bool(live_song.loop),
        "loop_start_beat": round(float(getattr(live_song, "loop_start", 0.0)), 4),
        "loop_length_beats": round(float(getattr(live_song, "loop_length", 0.0)), 4),
        "back_to_arranger": bool(getattr(live_song, "back_to_arranger", False)),
    }


def handle_play_section(ctx, params):
    live_song = ctx.get_song()
    bpb = _beats_per_bar(live_song)
    action = str(params.get("action", "play")).strip().lower()
    if action not in ("play", "stop", "prepare"):
        raise CommandError(
            "ERR_INVALID_PARAM",
            "action must be 'play', 'stop', or 'prepare'; got '%s'." % action,
        )
    if action == "stop":
        live_song.stop_playing()
        if params.get("stop_clips", False):
            _stop_all_clips_immediate(live_song)

        def _stop_result():
            cur_beat = float(live_song.current_song_time)
            return {
                "is_playing": bool(live_song.is_playing),
                "action": "stop",
                "current_beat": round(cur_beat, 4),
                "current_bar": round(cur_beat / bpb + 1.0, 3),
                "back_to_arranger": bool(getattr(live_song, "back_to_arranger", False)),
            }

        if bool(live_song.is_playing) and callable(getattr(ctx, "schedule_message", None)):
            def _wait_stop_settled(resolve, reject):
                def _check(attempt=0):
                    if getattr(ctx, "_disconnected", False):
                        reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                        return
                    try:
                        if bool(live_song.is_playing) and attempt < 3:
                            live_song.stop_playing()
                            ctx.schedule_message(1, lambda a=attempt + 1: _check(a))
                            return
                        resolve(_stop_result())
                    except Exception as exc:
                        reject(exc)

                ctx.schedule_message(1, lambda: _check(0))

            return DeferredResponse(_wait_stop_settled)
        return _stop_result()

    mode = str(params.get("mode", "arrangement")).strip().lower()
    if mode not in ("arrangement", "session"):
        raise CommandError(
            "ERR_INVALID_PARAM",
            "mode must be 'arrangement' or 'session'; got '%s'." % mode,
        )
    stop_first = bool(params.get("stop_first", True))

    if mode == "session":
        if action == "prepare":
            if live_song.is_playing:
                live_song.stop_playing()
            if params.get("stop_clips", False):
                _stop_all_clips_immediate(live_song)

            def _prep_session_result():
                return {
                    "action": "prepare",
                    "is_playing": bool(live_song.is_playing),
                    "mode": "session",
                    "fired": [],
                    "current_beat": round(float(live_song.current_song_time), 4),
                }

            if bool(live_song.is_playing) and callable(getattr(ctx, "schedule_message", None)):
                def _wait_prep_stop(resolve, reject):
                    def _check(attempt=0):
                        if getattr(ctx, "_disconnected", False):
                            reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                            return
                        try:
                            if bool(live_song.is_playing) and attempt < 2:
                                live_song.stop_playing()
                                ctx.schedule_message(1, lambda a=attempt + 1: _check(a))
                                return
                            resolve(_prep_session_result())
                        except Exception as exc:
                            reject(exc)

                    ctx.schedule_message(1, lambda: _check(0))

                return DeferredResponse(_wait_prep_stop)
            return _prep_session_result()

        if stop_first and live_song.is_playing:
            live_song.stop_playing()
        scene_index = params.get("scene_index")
        clip_slots = params.get("clip_slots") or []
        fired = []

        if clip_slots:
            if not isinstance(clip_slots, list):
                raise CommandError("ERR_INVALID_PARAM", "clip_slots must be a list of {track_ref, slot_index} dicts.")
            resolved_slots = []
            for item in clip_slots:
                if not isinstance(item, dict) or "track_ref" not in item or "slot_index" not in item:
                    raise CommandError("ERR_INVALID_PARAM", "Each clip_slots entry requires 'track_ref' and 'slot_index'.")
                track, kind, idx = resolve_track(live_song, item["track_ref"])
                if kind != "track":
                    raise CommandError("ERR_INVALID_PARAM", "Session clips only exist on regular tracks.")
                slot_idx = int(item["slot_index"])
                if slot_idx < 0 or slot_idx >= len(track.clip_slots):
                    raise CommandError("ERR_CLIP_NOT_FOUND", "Clip slot %d out of range." % slot_idx)
                resolved_slots.append((track.clip_slots[slot_idx], idx, slot_idx))
            for slot, idx, slot_idx in resolved_slots:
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

        def _session_result():
            return {
                "action": "play",
                "is_playing": bool(live_song.is_playing),
                "mode": "session",
                "fired": fired,
                "current_beat": round(float(live_song.current_song_time), 4),
            }

        if not bool(live_song.is_playing) and callable(getattr(ctx, "schedule_message", None)):
            def _wait_session_start(resolve, reject):
                def _finish():
                    try:
                        resolve(_session_result())
                    except Exception as exc:
                        reject(exc)

                ctx.schedule_message(1, _finish)

            return DeferredResponse(_wait_session_start)
        return _session_result()

    # Arrangement mode: commit stop_playing + stop_all_clips(False) + back_to_arranger=False +
    # loop bounds + exact current_song_time across Live main-thread ticks before replying, so
    # returned transport fields reflect settled Live state and playhead never resumes stale position.
    start_beat = float(params.get("start_beat", 0.0))
    if not math.isfinite(start_beat) or start_beat < 0.0:
        raise CommandError("ERR_INVALID_PARAM", "start_beat must be a finite number >= 0.")
    end_beat = params.get("end_beat")
    if end_beat is not None:
        end_beat = float(end_beat)
        if not math.isfinite(end_beat) or end_beat <= start_beat:
            raise CommandError(
                "ERR_INVALID_PARAM",
                "end_beat (%.4f) must be > start_beat (%.4f)." % (end_beat, start_beat),
            )
    loop = bool(params.get("loop", False))
    prepared = bool(params.get("prepared", False))
    has_scheduler = callable(getattr(ctx, "schedule_message", None))

    def _prepare_stopped_arrangement():
        live_song.stop_playing()
        _stop_all_clips_immediate(live_song)
        if hasattr(live_song, "back_to_arranger"):
            live_song.back_to_arranger = False
        _apply_loop_settings(live_song, start_beat, end_beat, loop)
        live_song.current_song_time = start_beat

    def _is_prepared_clean():
        if bool(live_song.is_playing):
            return False
        if bool(getattr(live_song, "back_to_arranger", False)):
            return False
        if bool(live_song.loop) != loop:
            return False
        if abs(float(live_song.current_song_time) - start_beat) > 0.05:
            return False
        return True

    def _verify_playing_state():
        bta_dirty = bool(getattr(live_song, "back_to_arranger", False))
        loop_dirty = bool(live_song.loop) != loop
        not_playing = not bool(live_song.is_playing)
        cur_beat = float(live_song.current_song_time)
        tempo = max(20.0, float(getattr(live_song, "tempo", 120.0)))
        # Allow normal playback advance across 1-2 ControlSurface ticks (~100-250ms)
        max_advance = max(1.0, (tempo / 60.0) * 0.5)
        pos_jumped = (cur_beat < start_beat - 0.1) or (cur_beat > start_beat + max_advance)
        return bta_dirty, loop_dirty, not_playing, pos_jumped

    if not has_scheduler:
        if action == "prepare":
            _prepare_stopped_arrangement()
            return _build_arrangement_state(live_song, start_beat, end_beat, bpb, "prepare")
        if not prepared or stop_first:
            _prepare_stopped_arrangement()
        else:
            if hasattr(live_song, "back_to_arranger"):
                live_song.back_to_arranger = False
            _apply_loop_settings(live_song, start_beat, end_beat, loop)
        _start_arrangement_playback(live_song, start_beat)
        return _build_arrangement_state(live_song, start_beat, end_beat, bpb, "play")

    def _run_deferred(resolve, reject):
        if getattr(ctx, "_disconnected", False):
            reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
            return

        if action == "prepare":
            _prepare_stopped_arrangement()

            def _verify_prepare(attempt=0):
                if getattr(ctx, "_disconnected", False):
                    reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                    return
                try:
                    if not _is_prepared_clean() and attempt < 3:
                        _prepare_stopped_arrangement()
                        ctx.schedule_message(1, lambda a=attempt + 1: _verify_prepare(a))
                        return
                    resolve(_build_arrangement_state(live_song, start_beat, end_beat, bpb, "prepare"))
                except Exception as exc:
                    reject(exc)

            ctx.schedule_message(1, lambda: _verify_prepare(0))
            return

        def _verify_started(attempt=0):
            if getattr(ctx, "_disconnected", False):
                reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                return
            try:
                bta_dirty, loop_dirty, not_playing, pos_jumped = _verify_playing_state()
                if (bta_dirty or loop_dirty or not_playing or pos_jumped) and attempt < 2:
                    if bta_dirty and hasattr(live_song, "back_to_arranger"):
                        _stop_all_clips_immediate(live_song)
                        live_song.back_to_arranger = False
                    if loop_dirty:
                        _apply_loop_settings(live_song, start_beat, end_beat, loop)
                    if not_playing:
                        _start_arrangement_playback(live_song, start_beat)
                    elif pos_jumped:
                        live_song.current_song_time = start_beat
                    ctx.schedule_message(1, lambda a=attempt + 1: _verify_started(a))
                    return
                resolve(_build_arrangement_state(live_song, start_beat, end_beat, bpb, "play"))
            except Exception as exc:
                reject(exc)

        if prepared:
            # Already stopped, disarmed, and parked at start_beat by prior action='prepare'
            if hasattr(live_song, "back_to_arranger") and getattr(live_song, "back_to_arranger", False):
                live_song.back_to_arranger = False
            _apply_loop_settings(live_song, start_beat, end_beat, loop)
            _start_arrangement_playback(live_song, start_beat)
            ctx.schedule_message(1, lambda: _verify_started(0))
            return

        # Full two-phase Arrangement start: Tick 0 stop+seek, Tick 1 commit+play, Tick 2 verify
        _prepare_stopped_arrangement()

        def _phase_start(prep_attempt=0):
            if getattr(ctx, "_disconnected", False):
                reject(CommandError("ERR_CONNECTION", "AbletonAgent Control Surface is shutting down."))
                return
            try:
                if not _is_prepared_clean() and prep_attempt < 2:
                    _prepare_stopped_arrangement()
                    ctx.schedule_message(1, lambda a=prep_attempt + 1: _phase_start(a))
                    return
                if hasattr(live_song, "back_to_arranger"):
                    live_song.back_to_arranger = False
                _apply_loop_settings(live_song, start_beat, end_beat, loop)
                _start_arrangement_playback(live_song, start_beat)
                ctx.schedule_message(1, lambda: _verify_started(0))
            except Exception as exc:
                reject(exc)

        ctx.schedule_message(1, lambda: _phase_start(0))

    return DeferredResponse(_run_deferred)
