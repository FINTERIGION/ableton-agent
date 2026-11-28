"""Module 7 MCP tools: section playback (Session/Arrangement safe) and Windows WASAPI self-listening."""

from __future__ import annotations

import time
from typing import Any

from ableton_agent.audio.analyzer import analyze_wav_file
from ableton_agent.audio.capture import record_loopback_wav
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.units import bar_to_beat, bars_to_beats


def register_audio_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def play_section(
        mode: str = "arrangement",
        action: str = "play",
        start_bar: float = 1.0,
        end_bar: float | None = None,
        loop: bool = True,
        scene_index: int | None = None,
        clip_slots: list[dict[str, Any]] | None = None,
        stop_first: bool = True,
    ) -> str:
        """Start or stop Ableton Live playback cleanly.
        - action='stop': stop transport.
        - mode='session': fire scene_index, specific clip_slots, or slot 0 clips across tracks to audition core loop.
        - mode='arrangement': clears Session override (stop_all_clips + back_to_arranger=False) and plays start_bar..end_bar.
        """

        def _op():
            if action.lower() == "stop":
                return ctx.client.send_command(
                    "play_section", {"action": "stop", "stop_clips": True}, timeout_sec=10.0
                )

            song_info = ctx.ensure_song_cache()
            payload: dict[str, Any] = {
                "action": "play",
                "mode": mode,
                "loop": loop,
                "stop_first": stop_first,
            }
            if mode.lower() == "session":
                if scene_index is not None:
                    payload["scene_index"] = scene_index
                if clip_slots:
                    payload["clip_slots"] = clip_slots
            else:
                payload["start_beat"] = bar_to_beat(start_bar, song_info.sig_num, song_info.sig_den)
                if end_bar is not None:
                    payload["end_beat"] = bar_to_beat(end_bar, song_info.sig_num, song_info.sig_den)

            return ctx.client.send_command("play_section", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def listen_and_analyze(
        mode: str = "arrangement",
        start_bar: float = 1.0,
        bars: float = 4.0,
        scene_index: int | None = None,
        genre: str = "lofi_hiphop",
        solo_tracks: list[int | str] | None = None,
        audio_device: str | None = None,
        stop_after: bool = True,
    ) -> str:
        """Auditory feedback loop: plays the requested bars in Ableton Live while recording Windows WASAPI
        Loopback audio (zero virtual audio cable required), stops playback, and returns compact acoustic mix
        diagnostics: Integrated LUFS, 4x True Peak (dBTP), 5-band energy profile, Crest Factor, Stereo
        Correlation, silence/clipping alerts, and actionable genre-specific mixing suggestions.
        Optionally pass solo_tracks=['Drums', 'Bass'] to temporarily solo and diagnose an isolated stem group
        (original solo states are always restored afterward).
        """

        def _op():
            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            ctx.refresh_song_cache_from_overview(overview)
            song_info = ctx.song_cache
            beats = bars_to_beats(bars, song_info.sig_num, song_info.sig_den)
            bpm = max(30.0, song_info.tempo)
            duration_sec = (beats * 60.0 / bpm) + 0.45

            play_payload: dict[str, Any] = {
                "action": "play",
                "mode": mode,
                "loop": False,
                "stop_first": True,
            }
            if mode.lower() == "session":
                if scene_index is not None:
                    play_payload["scene_index"] = scene_index
            else:
                start_beat = bar_to_beat(start_bar, song_info.sig_num, song_info.sig_den)
                play_payload["start_beat"] = start_beat
                play_payload["end_beat"] = start_beat + beats

            ts = time.strftime("%Y%m%d_%H%M%S")
            wav_path = ctx.config.captures_dir / f"capture_{ts}.wav"

            # Optional isolated stem diagnosis: snapshot solo state, solo requested tracks, always restore
            saved_solos: list[dict[str, Any]] = []
            if solo_tracks:
                target_refs_lower = {str(r).strip().lower() for r in solo_tracks}
                solo_updates: list[dict[str, Any]] = []
                for tr in overview.get("tracks") or []:
                    t_idx = int(tr["index"])
                    t_name = str(tr["name"])
                    prev_solo = bool(tr.get("solo", False))
                    saved_solos.append({"track_ref": t_idx, "solo": prev_solo})
                    should_solo = (str(t_idx) in target_refs_lower) or (t_name.lower() in target_refs_lower)
                    if should_solo != prev_solo:
                        solo_updates.append({"track_ref": t_idx, "solo": should_solo})
                if solo_updates:
                    ctx.client.send_command("set_mixer", {"updates": solo_updates}, timeout_sec=10.0)

            def _trigger_live():
                ctx.client.send_command("play_section", play_payload, timeout_sec=10.0)

            try:
                capture_meta = record_loopback_wav(
                    duration_sec=duration_sec,
                    output_path=wav_path,
                    audio_device=audio_device,
                    on_stream_ready=_trigger_live,
                )
            finally:
                if stop_after:
                    try:
                        ctx.client.send_command(
                            "play_section",
                            {"action": "stop", "stop_clips": True},
                            timeout_sec=5.0,
                        )
                    except Exception:
                        pass
                if saved_solos:
                    try:
                        ctx.client.send_command(
                            "set_mixer", {"updates": saved_solos}, timeout_sec=10.0
                        )
                    except Exception:
                        pass

            analysis = analyze_wav_file(wav_path, genre=genre)
            result: dict[str, Any] = {
                "capture": capture_meta,
                "analysis": analysis,
            }
            if solo_tracks:
                result["solo_tracks"] = list(solo_tracks)
            return result

        return run_tool(_op)
