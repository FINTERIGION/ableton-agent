"""Module 4 MCP tools: MIDI writing/reading (with scale_lock & humanize), audio import, and clip properties."""

from __future__ import annotations

from typing import Any

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.scales import apply_scale_lock
from ableton_agent.music.units import (
    bar_to_beat,
    bars_to_beats,
    beat_to_bar,
    normalize_note_input,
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
        humanize: preset ('off', 'subtle', 'lofi_dilla', 'jazzy_keys', 'tight_electronic') or custom dict.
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

            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "clip_target": target_norm,
                "length_beats": length_beats,
                "notes": final_notes,
                "mode": mode,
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
            song_info = ctx.ensure_song_cache()
            target_norm = _normalize_clip_target(
                clip_target, sig_num=song_info.sig_num, sig_den=song_info.sig_den
            )
            payload: dict[str, Any] = {
                "track_ref": track_ref,
                "file_path": file_path,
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
