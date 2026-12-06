"""Module 4 MCP tools: MIDI writing/reading (with scale_lock & humanize), audio import, and clip properties."""

from __future__ import annotations

from typing import Any

from ableton_agent.config import validate_local_audio_path
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.automation import generate_automation_template
from ableton_agent.music.harmony import detect_chords_from_notes
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.patterns import (
    DRUM_PATTERN_TYPES,
    generate_pattern,
    infer_drum_map_from_pads,
)
from ableton_agent.music.scales import apply_scale_lock
from ableton_agent.music.units import (
    bar_to_beat,
    bars_to_beats,
    beat_to_bar,
    beats_per_bar,
    normalize_note_input,
    parse_pitch,
    pitch_to_name,
)


def _normalize_clip_target(
    clip_target: dict[str, Any] | None,
    *,
    sig_num: int,
    sig_den: int,
) -> dict[str, Any]:
    if not clip_target:
        return {"view": "session", "slot_index": 0}
    view = str(clip_target.get("view", "session")).lower()
    if view == "session":
        return {"view": "session", "slot_index": int(clip_target.get("slot_index", 0))}
    if view == "arrangement":
        if "start_beat" in clip_target:
            start_beat = float(clip_target["start_beat"])
        elif "start_bar" in clip_target:
            start_beat = bar_to_beat(float(clip_target["start_bar"]), sig_num, sig_den)
        else:
            start_beat = 0.0
        return {"view": "arrangement", "start_beat": start_beat}
    raise ValueError("clip_target.view must be 'session' or 'arrangement'.")


def register_clip_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def write_midi_clip(
        track_ref: int | str,
        notes: list[dict[str, Any]],
        length_bars: float = 4.0,
        clip_target: dict[str, Any] | None = None,
        name: str | None = None,
        color_index: int | None = None,
        mode: str = "replace",
        scale_lock: str = "off",
        root_note: int | str | None = None,
        scale_name: str | None = None,
        humanize: str | dict[str, Any] | None = None,
    ) -> str:
        """Write MIDI notes into a Session or Arrangement clip with deterministic scale_lock and humanization.
        Each note accepts {pitch: 'C4'|60, start_time|start_beat|(bar, beat), duration|duration_beats,
        velocity (1..127), probability (0..1), velocity_deviation}.
        scale_lock: 'off' | 'snap' | 'warn'.
        humanize: preset ('off', 'subtle', 'lofi_dilla', 'jazzy_keys', 'tight_electronic',
        'ukg_2step', 'halftime_heavy', 'chillstep_lush', 'liquid_dnb') or custom dict.
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            length_beats = bars_to_beats(length_bars, song_info.sig_num, song_info.sig_den)
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            canonical_notes = [
                normalize_note_input(n, sig_num=song_info.sig_num, sig_den=song_info.sig_den)
                for n in notes
            ]

            eff_root = root_note if root_note is not None else song_info.root_note
            eff_scale = scale_name if scale_name is not None else song_info.scale_name
            locked_notes, scale_report = apply_scale_lock(
                canonical_notes,
                root_note=eff_root,
                scale_name=eff_scale,
                mode=scale_lock,
            )

            final_notes = apply_humanize(
                locked_notes,
                bpm=song_info.tempo,
                clip_length_beats=length_beats,
                spec=humanize,
            )

            eff_mode = "append" if mode.strip().lower() == "add" else mode.strip().lower()
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "clip_target": target_norm,
                "length_beats": length_beats,
                "notes": final_notes,
                "mode": eff_mode,
            }
            if name is not None:
                payload["name"] = name
            if color_index is not None:
                payload["color_index"] = color_index

            res = ctx.client.send_command("write_midi_clip", payload, timeout_sec=15.0)
            res["length_bars"] = length_bars
            res["scale_lock_mode"] = scale_lock
            if scale_report:
                res["scale_adjustments"] = scale_report[:20]
                res["scale_adjustment_count"] = len(scale_report)
            if humanize:
                res["humanize_applied"] = humanize
            return res

        return run_tool(_op)

    @mcp.tool()
    def read_clip_notes(
        track_ref: int | str,
        clip_target: dict[str, Any] | None = None,
    ) -> str:
        """Read all MIDI notes from a Session or Arrangement clip with human-readable pitch names and bar positions."""

        def _op():
            song_info = ctx.ensure_song_cache()
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            res = ctx.client.send_command(
                "read_clip_notes",
                {"track_ref": track_ref, "clip_target": target_norm},
                timeout_sec=10.0,
            )
            enriched = []
            for n in res.get("notes") or []:
                item = dict(n)
                item["pitch_name"] = pitch_to_name(int(n["pitch"]))
                item["bar"] = beat_to_bar(float(n["start_time"]), song_info.sig_num, song_info.sig_den)
                enriched.append(item)
            res["notes"] = enriched
            return res

        return run_tool(_op)

    @mcp.tool()
    def import_audio_clip(
        track_ref: int | str,
        file_path: str,
        clip_target: dict[str, Any] | None = None,
        name: str | None = None,
    ) -> str:
        """Import a local WAV/AIFF/MP3/FLAC audio file onto an audio track (Live 12.1+, 65s timeout)."""

        def _op():
            resolved_path = validate_local_audio_path(
                file_path,
                allowed_extensions=frozenset({".wav", ".aif", ".aiff", ".mp3", ".flac", ".ogg", ".m4a"}),
                label="Audio file",
            )
            song_info = ctx.ensure_song_cache()
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "file_path": str(resolved_path),
                "clip_target": target_norm,
            }
            if name is not None:
                payload["name"] = name
            return ctx.client.send_command("import_audio_clip", payload, timeout_sec=65.0)

        return run_tool(_op)

    @mcp.tool()
    def edit_clip_properties(
        track_ref: int | str,
        clip_target: dict[str, Any] | None = None,
        name: str | None = None,
        color_index: int | None = None,
        looping: bool | None = None,
        loop_start_bar: float | None = None,
        loop_end_bar: float | None = None,
        warping: bool | None = None,
        warp_mode: str | int | None = None,
        gain: float | None = None,
        pitch_coarse: int | None = None,
        pitch_fine: float | None = None,
    ) -> str:
        """Edit clip metadata, loop boundaries (in 1-indexed bars), warping, audio gain, or pitch shift."""

        def _op():
            song_info = ctx.ensure_song_cache()
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "clip_target": target_norm,
            }
            if name is not None:
                payload["name"] = name
            if color_index is not None:
                payload["color_index"] = color_index
            if looping is not None:
                payload["looping"] = looping
            if loop_start_bar is not None:
                payload["loop_start_beat"] = bar_to_beat(
                    loop_start_bar, song_info.sig_num, song_info.sig_den
                )
            if loop_end_bar is not None:
                payload["loop_end_beat"] = bar_to_beat(
                    loop_end_bar, song_info.sig_num, song_info.sig_den
                )
            if warping is not None:
                payload["warping"] = warping
            if warp_mode is not None:
                payload["warp_mode"] = warp_mode
            if gain is not None:
                payload["gain"] = gain
            if pitch_coarse is not None:
                payload["pitch_coarse"] = pitch_coarse
            if pitch_fine is not None:
                payload["pitch_fine"] = pitch_fine

            return ctx.client.send_command("edit_clip_properties", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def duplicate_clip(
        source_track_ref: int | str,
        source_slot_index: int,
        target_slot_index: int,
        target_track_ref: int | str | None = None,
        name: str | None = None,
        color_index: int | None = None,
        overwrite: bool = True,
    ) -> str:
        """Clone a Session clip (preserving all MIDI notes, clip properties, and Session automation envelopes)
        to another slot on the same track or onto another compatible track in one atomic Undo step.
        Ideal for layering chords (e.g. cloning Supersaw Chords -> Supersaw High) or branching Build-Up variations.
        """

        def _op():
            payload: dict[str, Any] = {
                "source_track_ref": source_track_ref,
                "source_slot_index": source_slot_index,
                "target_slot_index": target_slot_index,
                "overwrite": overwrite,
            }
            if target_track_ref is not None:
                payload["target_track_ref"] = target_track_ref
            if name is not None:
                payload["name"] = name
            if color_index is not None:
                payload["color_index"] = color_index
            return ctx.client.send_command("duplicate_clip", payload, timeout_sec=15.0)

        return run_tool(_op)

    @mcp.tool()
    def edit_clip_notes(
        track_ref: int | str,
        action: str,
        clip_target: dict[str, Any] | None = None,
        start_bar: float | None = None,
        end_bar: float | None = None,
        start_beat: float | None = None,
        end_beat: float | None = None,
        cut_bar: float | None = None,
        cut_beat: float | None = None,
        pre_drop_gap_beats: float | None = None,
        pitches: list[int | str] | None = None,
        pitch_min: int | str | None = None,
        pitch_max: int | str | None = None,
        semitones: int | None = None,
        velocity_scale: float | None = None,
        velocity_delta: float | None = None,
        note_ids: list[int] | None = None,
        modifications: list[dict[str, Any]] | None = None,
    ) -> str:
        """Surgically edit notes inside an existing MIDI clip without resending the whole clip (preserves automation).
        Actions:
        - 'delete_range': delete notes in [start_bar..end_bar) or [start_beat..end_beat), optionally filtered by pitches/pitch_min..pitch_max.
        - 'trim_end': delete notes starting at/after cut_beat (or clip_length - pre_drop_gap_beats) and shorten sustaining notes to end cleanly at the cut point.
        - 'transpose': shift matching notes by `semitones` (e.g. +12 for an octave layer after duplicate_clip).
        - 'scale_velocity': scale/offset velocities of matching notes via `velocity_scale` and/or `velocity_delta`.
        - 'delete_by_ids': delete specific `note_ids` returned by read_clip_notes().
        - 'modify_by_ids': patch specific notes via `modifications=[{note_id, pitch?, start_time?, duration?, velocity?, mute?, probability?}]`.
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "clip_target": target_norm,
                "action": action,
            }
            if start_beat is not None:
                payload["start_beat"] = float(start_beat)
            elif start_bar is not None:
                payload["start_beat"] = bar_to_beat(start_bar, song_info.sig_num, song_info.sig_den)

            if end_beat is not None:
                payload["end_beat"] = float(end_beat)
            elif end_bar is not None:
                payload["end_beat"] = bar_to_beat(end_bar, song_info.sig_num, song_info.sig_den)

            if cut_beat is not None:
                payload["cut_beat"] = float(cut_beat)
            elif cut_bar is not None:
                payload["cut_beat"] = bar_to_beat(cut_bar, song_info.sig_num, song_info.sig_den)
            if pre_drop_gap_beats is not None:
                payload["pre_drop_gap_beats"] = float(pre_drop_gap_beats)

            if pitches is not None:
                payload["pitches"] = [parse_pitch(p) for p in pitches]
            if pitch_min is not None:
                payload["pitch_min"] = parse_pitch(pitch_min)
            if pitch_max is not None:
                payload["pitch_max"] = parse_pitch(pitch_max)
            if semitones is not None:
                payload["semitones"] = int(semitones)
            if velocity_scale is not None:
                payload["velocity_scale"] = float(velocity_scale)
            if velocity_delta is not None:
                payload["velocity_delta"] = float(velocity_delta)
            if note_ids is not None:
                payload["note_ids"] = [int(nid) for nid in note_ids]
            if modifications is not None:
                norm_mods = []
                for mod in modifications:
                    item = dict(mod)
                    if "pitch" in item and item["pitch"] is not None:
                        item["pitch"] = parse_pitch(item["pitch"])
                    norm_mods.append(item)
                payload["modifications"] = norm_mods

            return ctx.client.send_command("edit_clip_notes", payload, timeout_sec=15.0)

        return run_tool(_op)

    @mcp.tool()
    def generate_pattern_clip(
        track_ref: int | str,
        pattern_type: str,
        params: dict[str, Any] | None = None,
        length_bars: float = 4.0,
        clip_target: dict[str, Any] | None = None,
        name: str | None = None,
        color_index: int | None = None,
        mode: str = "replace",
        scale_lock: str = "off",
        root_note: int | str | None = None,
        scale_name: str | None = None,
        humanize: str | dict[str, Any] | None = None,
        seed: int | str | None = "auto",
        genre: str | None = None,
        drum_track_ref: int | str | None = None,
        chord_track_ref: int | str | None = None,
        source_slot_index: int = 0,
    ) -> str:
        """Generate musical MIDI patterns & voicings into a Live clip (auto-maps Drum Rack pads and derives project-scoped seeds).
        pattern_type:
          - Drum: 'halftime_drums', 'boombap_drums', 'four_on_floor_drums', 'ukg_2step_drums',
            'dnb_break_drums', 'trap_hats', 'buildup_snare_roll'
          - Melodic: 'chords'|'supersaw_chords' (Viterbi voice-led), 'motif' (A-A'-B-A'' development),
            'bassline' (kick-pocket aware), 'arpeggio', 'riser', 'ear_candy'
        Optional: pass `genre` for idiom defaults, `drum_track_ref` (for bassline kick-locking), or `chord_track_ref`
        (to extract chord progression from an existing clip at `source_slot_index`).
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            length_beats = bars_to_beats(length_bars, song_info.sig_num, song_info.sig_den)
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            ptype = pattern_type.strip().lower()
            eff_root = root_note if root_note is not None else song_info.root_note
            eff_scale = scale_name if scale_name is not None else song_info.scale_name

            pads: list[dict[str, Any]] | None = None
            warnings: list[str] = []
            eff_params: dict[str, Any] = dict(params or {})
            track_detail: dict[str, Any] | None = None

            # Derive project+slot-scoped seed when seed='auto' (unless explicitly supplied in params)
            if "seed" in eff_params and eff_params["seed"] is not None:
                resolved_seed = int(eff_params["seed"])
            elif seed is None or (isinstance(seed, str) and seed.strip().lower() == "auto"):
                slot_key = (
                    int(target_norm.get("slot_index", 0))
                    if target_norm.get("view") == "session"
                    else int(round(float(target_norm.get("start_beat", 0.0))))
                )
                resolved_seed = ctx.derive_seed(track_ref=track_ref, slot_index=slot_key, salt=ptype)
            else:
                resolved_seed = int(seed)
            eff_params["seed"] = resolved_seed
            if genre is not None and "genre" not in eff_params:
                eff_params["genre"] = genre

            # Optional cross-track awareness: lock bassline to an existing Drums clip's kick onsets
            if ptype == "bassline" and drum_track_ref is not None and "kick_beats" not in eff_params:
                try:
                    d_pads_res = ctx.client.send_command(
                        "get_drum_pads", {"track_ref": drum_track_ref}, timeout_sec=8.0
                    )
                    d_map, _ = infer_drum_map_from_pads(list(d_pads_res.get("pads") or []))
                except Exception:
                    d_map, _ = infer_drum_map_from_pads(None)
                try:
                    d_notes_res = ctx.client.send_command(
                        "read_clip_notes",
                        {
                            "track_ref": drum_track_ref,
                            "clip_target": {"view": "session", "slot_index": int(source_slot_index)},
                        },
                        timeout_sec=8.0,
                    )
                    kick_p = d_map["kick"]
                    k_beats = sorted(
                        {
                            round(float(n["start_time"]), 4)
                            for n in (d_notes_res.get("notes") or [])
                            if int(n["pitch"]) == kick_p
                        }
                    )
                    if k_beats:
                        eff_params["kick_beats"] = k_beats
                except Exception as exc:
                    warnings.append(f"Could not read kick beats from {drum_track_ref!r}: {exc}")

            # Optional cross-track awareness: extract chords from an existing Chords clip
            if (
                ptype in ("motif", "bassline", "arpeggio")
                and chord_track_ref is not None
                and "chords" not in eff_params
            ):
                try:
                    c_notes_res = ctx.client.send_command(
                        "read_clip_notes",
                        {
                            "track_ref": chord_track_ref,
                            "clip_target": {"view": "session", "slot_index": int(source_slot_index)},
                        },
                        timeout_sec=8.0,
                    )
                    bpb = beats_per_bar(song_info.sig_num, song_info.sig_den)
                    detected = detect_chords_from_notes(
                        list(c_notes_res.get("notes") or []),
                        bpb=bpb,
                        length_bars=length_bars,
                    )
                    if detected:
                        eff_params["chords"] = [
                            {
                                "name": seg["chord"]["symbol"],
                                "pitches": seg["chord"]["pitches"],
                                "root_pc": int(seg["chord"]["root_pc"]),
                                "bass_pitch": 36 + int(seg["chord"]["root_pc"]),
                                "bars": max(0.25, (seg["end_beat"] - seg["start_beat"]) / bpb),
                            }
                            for seg in detected
                        ]
                except Exception as exc:
                    warnings.append(f"Could not detect chords from {chord_track_ref!r}: {exc}")

            if ptype in DRUM_PATTERN_TYPES:
                try:
                    pad_res = ctx.client.send_command(
                        "get_drum_pads", {"track_ref": track_ref}, timeout_sec=10.0
                    )
                    pads = list(pad_res.get("pads") or [])
                except Exception:
                    pads = None

                # For buildup_snare_roll on a standalone Simpler/Sampler track (no Drum Rack),
                # default snare_pitch to C3 (60, Simpler unity pitch) instead of GM D1 (38, -22 st).
                if (
                    ptype == "buildup_snare_roll"
                    and not pads
                    and "snare_pitch" not in eff_params
                    and "drum_map" not in eff_params
                ):
                    try:
                        track_detail = ctx.client.send_command(
                            "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
                        )
                        devs = list(track_detail.get("devices") or [])
                        if any(
                            any(
                                tok in (str(d.get("class_name", "")) + " " + str(d.get("name", ""))).lower()
                                for tok in ("simpler", "sampler")
                            )
                            for d in devs
                        ):
                            eff_params["snare_pitch"] = 60
                            eff_params["_simpler_unity_default"] = True
                    except Exception:
                        pass

                if (
                    ptype == "buildup_snare_roll"
                    and pads
                    and abs(float(eff_params.get("pitch_ramp_semitones", 0.0))) > 1e-4
                ):
                    warnings.append(
                        "pitch_ramp_semitones shifts MIDI note pitches; on a Drum Rack this triggers neighboring pads. "
                        "Use a standalone Simpler/Sampler snare track for chromatic snare pitch risers."
                    )

            generated = generate_pattern(
                ptype,
                length_bars=length_bars,
                sig_num=song_info.sig_num,
                sig_den=song_info.sig_den,
                root_note=eff_root,
                scale_name=eff_scale,
                params=eff_params,
                pads=pads,
            )
            notes = generated["notes"]
            if eff_params.get("_simpler_unity_default"):
                generated["metadata"]["simpler_unity_pitch_default"] = 60

            scale_report: list[dict[str, Any]] = []
            eff_scale_lock = scale_lock
            if generated["is_drum"]:
                if scale_lock.lower() != "off":
                    warnings.append("scale_lock ignored for drum pattern to preserve Drum Rack pad pitches.")
                eff_scale_lock = "off"
            else:
                notes, scale_report = apply_scale_lock(
                    notes,
                    root_note=eff_root,
                    scale_name=eff_scale,
                    mode=scale_lock,
                )

            # Propagate real Drum Rack snare/hat pitches and resolved seed into humanize
            eff_humanize = humanize
            if humanize is not None:
                if isinstance(humanize, str) and humanize.strip().lower() != "off":
                    eff_humanize = {"preset": humanize.strip().lower(), "seed": resolved_seed}
                elif isinstance(humanize, dict):
                    eff_humanize = dict(humanize)
                    eff_humanize.setdefault("seed", resolved_seed)
            if generated["is_drum"] and isinstance(eff_humanize, dict):
                dmap = generated.get("drum_map_used") or {}
                snare_ps = tuple(sorted({int(dmap[r]) for r in ("snare", "clap", "rim") if r in dmap}))
                hat_ps = tuple(sorted({int(dmap[r]) for r in ("closed_hat", "open_hat") if r in dmap}))
                if snare_ps and "snare_pitches" not in eff_humanize:
                    eff_humanize["snare_pitches"] = list(snare_ps)
                if hat_ps and "hat_pitches" not in eff_humanize:
                    eff_humanize["hat_pitches"] = list(hat_ps)

            final_notes = apply_humanize(
                notes,
                bpm=song_info.tempo,
                clip_length_beats=length_beats,
                spec=eff_humanize,
                is_drum=bool(generated["is_drum"]),
            )

            eff_mode = "append" if mode.strip().lower() == "add" else mode.strip().lower()
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "clip_target": target_norm,
                "length_beats": length_beats,
                "notes": final_notes,
                "mode": eff_mode,
            }
            if name is not None:
                payload["name"] = name
            elif eff_mode == "replace":
                payload["name"] = ptype
            if color_index is not None:
                payload["color_index"] = color_index

            res = ctx.client.send_command("write_midi_clip", payload, timeout_sec=15.0)

            # For riser on Session clips, optionally auto-write pitch climb, filter brightness sweep,
            # and fader-safe mixer volume swell so a sustained riser note immediately builds tension.
            applied_automations: list[dict[str, Any]] = []
            if (
                ptype == "riser"
                and target_norm.get("view") == "session"
                and bool(eff_params.get("auto_sweep", True))
            ):
                slot_idx = int(target_norm.get("slot_index", 0))
                gap_beats = float(generated.get("metadata", {}).get("pre_drop_gap_beats", 0.5))
                sweep_curve = str(eff_params.get("sweep_curve", "exp"))
                want_pitch = bool(eff_params.get("pitch_sweep", True))
                want_filter = bool(eff_params.get("filter_sweep", True))
                want_vol = bool(eff_params.get("volume_swell", True))
                pitch_semitones = float(eff_params.get("pitch_semitones", 12.0))

                try:
                    if track_detail is None:
                        track_detail = ctx.client.send_command(
                            "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
                        )
                except Exception:
                    track_detail = None

                if track_detail:
                    devs = list(track_detail.get("devices") or [])
                    filter_written = False
                    pitch_written = False

                    for dev in devs:
                        if (not want_pitch or pitch_written) and (not want_filter or filter_written):
                            break
                        d_idx = int(dev["index"])
                        d_name = str(dev.get("name", ""))
                        d_cls = str(dev.get("class_name", "")).lower()

                        try:
                            dev_params = []
                            offset = 0
                            page_limit = 256
                            for _ in range(4):
                                p_res = ctx.client.send_command(
                                    "get_device_params",
                                    {
                                        "track_ref": track_ref,
                                        "device_ref": d_idx,
                                        "offset": offset,
                                        "limit": page_limit,
                                        "only_enabled": True,
                                    },
                                    timeout_sec=10.0,
                                )
                                page = list(p_res.get("parameters") or [])
                                dev_params.extend(page)
                                if not p_res.get("has_more", False) or not page:
                                    break
                                offset += len(page)
                        except Exception:
                            dev_params = list(dev.get("parameters_preview") or [])

                        if want_pitch and not pitch_written:
                            pitch_candidates = [
                                p
                                for p in dev_params
                                if str(p.get("name", "")).lower()
                                in (
                                    "osc 1 transp",
                                    "osc 2 transp",
                                    "osc 1 pitch",
                                    "osc 2 pitch",
                                    "transpose",
                                )
                                and (float(p.get("max", 0.0)) - float(p.get("min", 0.0))) >= 6.0
                            ]
                            for pc in pitch_candidates[:2]:
                                cur_v = float(pc["value"])
                                p_max = float(pc["max"])
                                p_min = float(pc["min"])
                                target_max = max(p_min, min(p_max, cur_v + pitch_semitones))
                                if abs(target_max - cur_v) < 0.5:
                                    continue
                                gen_p = generate_automation_template(
                                    "riser_sweep",
                                    length_bars=length_bars,
                                    sig_num=song_info.sig_num,
                                    sig_den=song_info.sig_den,
                                    params={
                                        "min_val": cur_v,
                                        "max_val": target_max,
                                        "curve": sweep_curve,
                                        "pre_drop_cut_beats": gap_beats,
                                        "cut_behavior": "hold",
                                    },
                                    normalized=False,
                                )
                                try:
                                    ctx.client.send_command(
                                        "write_clip_automation",
                                        {
                                            "track_ref": track_ref,
                                            "clip_target": {"view": "session", "slot_index": slot_idx},
                                            "device_ref": d_idx,
                                            "param_name": pc["name"],
                                            "steps": gen_p["steps"],
                                            "normalized": False,
                                            "clear_existing": True,
                                        },
                                        timeout_sec=10.0,
                                    )
                                    applied_automations.append(
                                        {
                                            "device": d_name,
                                            "param": pc["name"],
                                            "from": round(cur_v, 3),
                                            "to": round(target_max, 3),
                                            "normalized": False,
                                        }
                                    )
                                    pitch_written = True
                                except Exception:
                                    pass

                        if want_filter and not filter_written:
                            filt_cand = None
                            if "autofilter" in d_cls or "auto filter" in d_name.lower():
                                filt_cand = next(
                                    (p for p in dev_params if str(p.get("name", "")).lower() == "frequency"),
                                    None,
                                )
                            else:
                                filt_cand = next(
                                    (
                                        p
                                        for p in dev_params
                                        if str(p.get("name", "")).lower()
                                        in ("flt 1 freq", "filter freq", "lp freq", "f1 freq", "a filter freq", "cutoff")
                                    ),
                                    None,
                                )
                            if filt_cand is not None:
                                gen_f = generate_automation_template(
                                    "riser_sweep",
                                    length_bars=length_bars,
                                    sig_num=song_info.sig_num,
                                    sig_den=song_info.sig_den,
                                    params={
                                        "min_val": float(eff_params.get("filter_min", 0.18)),
                                        "max_val": float(eff_params.get("filter_max", 0.95)),
                                        "curve": sweep_curve,
                                        "pre_drop_cut_beats": gap_beats,
                                        "cut_behavior": "hold",
                                    },
                                    normalized=True,
                                )
                                try:
                                    ctx.client.send_command(
                                        "write_clip_automation",
                                        {
                                            "track_ref": track_ref,
                                            "clip_target": {"view": "session", "slot_index": slot_idx},
                                            "device_ref": d_idx,
                                            "param_name": filt_cand["name"],
                                            "steps": gen_f["steps"],
                                            "normalized": True,
                                            "clear_existing": True,
                                        },
                                        timeout_sec=10.0,
                                    )
                                    applied_automations.append(
                                        {
                                            "device": d_name,
                                            "param": filt_cand["name"],
                                            "from": float(eff_params.get("filter_min", 0.18)),
                                            "to": float(eff_params.get("filter_max", 0.95)),
                                            "normalized": True,
                                        }
                                    )
                                    filter_written = True
                                except Exception:
                                    pass

                    if want_vol and track_detail.get("volume_raw") is not None:
                        vol_peak = max(0.2, min(0.95, float(track_detail["volume_raw"])))
                        vol_start = max(0.12, round(vol_peak * 0.45, 4))
                        gen_v = generate_automation_template(
                            "riser_sweep",
                            length_bars=length_bars,
                            sig_num=song_info.sig_num,
                            sig_den=song_info.sig_den,
                            params={
                                "min_val": vol_start,
                                "max_val": round(vol_peak, 4),
                                "curve": sweep_curve,
                                "pre_drop_cut_beats": gap_beats,
                                "cut_val": 0.0,
                                "cut_behavior": "drop",
                            },
                            normalized=True,
                        )
                        try:
                            ctx.client.send_command(
                                "write_clip_automation",
                                {
                                    "track_ref": track_ref,
                                    "clip_target": {"view": "session", "slot_index": slot_idx},
                                    "device_ref": "mixer",
                                    "param_name": "volume",
                                    "steps": gen_v["steps"],
                                    "normalized": True,
                                    "clear_existing": True,
                                },
                                timeout_sec=10.0,
                            )
                            applied_automations.append(
                                {
                                    "device": "mixer",
                                    "param": "volume",
                                    "from": vol_start,
                                    "to": round(vol_peak, 4),
                                    "cut_to": 0.0 if gap_beats > 0 else None,
                                    "normalized": True,
                                }
                            )
                        except Exception:
                            pass

                    if not pitch_written and not filter_written:
                        warnings.append(
                            "No standard synth pitch/filter parameter found for riser auto_sweep; "
                            "inspect parameters with get_device_params() or load Wavetable/Auto Filter for full sweep."
                        )

            res["pattern_type"] = ptype
            res["pattern_metadata"] = generated.get("metadata", {})
            res["seed_used"] = resolved_seed
            res["length_bars"] = length_bars
            res["scale_lock_mode"] = eff_scale_lock
            if generated["is_drum"]:
                res["drum_map_used"] = generated.get("drum_map_used")
                res["drum_map_source"] = generated.get("drum_map_source")
            if applied_automations:
                res["applied_automations"] = applied_automations
            if scale_report:
                res["scale_adjustments"] = scale_report[:20]
                res["scale_adjustment_count"] = len(scale_report)
            if humanize:
                res["humanize_applied"] = humanize
            if warnings:
                res["warnings"] = warnings
            return res

        return run_tool(_op)
