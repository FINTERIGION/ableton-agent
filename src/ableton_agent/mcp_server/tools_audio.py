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
            act = action.strip().lower()
            if act not in ("play", "stop", "prepare"):
                raise ValueError(f"Unsupported action {action!r}. Choose 'play', 'stop', or 'prepare'.")
            if act == "stop":
                return ctx.client.send_command(
                    "play_section", {"action": "stop", "stop_clips": True}, timeout_sec=10.0
                )

            mode_norm = mode.strip().lower()
            if mode_norm not in ("arrangement", "session"):
                raise ValueError(f"Unsupported mode {mode!r}. Choose 'arrangement' or 'session'.")

            song_info = ctx.ensure_song_cache()
            payload: dict[str, Any] = {
                "action": act,
                "mode": mode_norm,
                "loop": loop,
                "stop_first": stop_first,
            }
            if mode_norm == "session":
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
        Supported genres: 'lofi_hiphop', 'ambient', 'chillstep', 'deep_house', 'synthwave',
        'melodic_techno', 'uk_garage', 'liquid_dnb', 'future_bass', 'dubstep', 'general' (plus aliases).
        Optionally pass solo_tracks=['Drums', 'Bass'] to temporarily solo and diagnose an isolated stem group
        (original solo states are always restored afterward).
        """

        def _op():
            mode_norm = mode.strip().lower()
            if mode_norm not in ("arrangement", "session"):
                raise ValueError(f"Unsupported mode {mode!r}. Choose 'arrangement' or 'session'.")
            if bars <= 0.0 or bars > 32.0:
                raise ValueError(f"bars must be between 0 (exclusive) and 32.0, got {bars}.")

            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            ctx.refresh_song_cache_from_overview(overview)
            song_info = ctx.song_cache
            beats = bars_to_beats(bars, song_info.sig_num, song_info.sig_den)
            bpm = max(30.0, song_info.tempo)
            duration_sec = (beats * 60.0 / bpm) + 0.15

            is_arr = mode_norm != "session"
            play_payload: dict[str, Any] = {
                "action": "play",
                "mode": mode_norm,
                "loop": False,
                "stop_first": True,
            }
            if not is_arr:
                if scene_index is not None:
                    play_payload["scene_index"] = scene_index
            else:
                start_beat = bar_to_beat(start_bar, song_info.sig_num, song_info.sig_den)
                play_payload["start_beat"] = start_beat
                play_payload["end_beat"] = start_beat + beats

            now_s = time.time()
            ts = time.strftime("%Y%m%d_%H%M%S", time.localtime(now_s))
            ms = int((now_s % 1.0) * 1000)
            wav_path = ctx.config.captures_dir / f"capture_{ts}_{ms:03d}.wav"

            # Optional isolated stem diagnosis: validate targets, snapshot regular + return solo states, always restore
            saved_solos: list[dict[str, Any]] = []
            if solo_tracks:
                regular_tracks = list(overview.get("tracks") or [])
                return_tracks = list(overview.get("return_tracks") or [])
                matched_regular: set[int] = set()
                matched_return: set[int] = set()

                for raw_ref in solo_tracks:
                    ref_s = str(raw_ref).strip()
                    ref_low = ref_s.lower()
                    found = False
                    if ref_low.startswith("return:"):
                        key = ref_s.split(":", 1)[1].strip()
                        for rt in return_tracks:
                            r_idx = int(rt["index"])
                            letter = chr(ord("A") + r_idx).lower() if r_idx < 26 else ""
                            if (
                                (key.isdigit() and int(key) == r_idx)
                                or (letter and key.lower() == letter)
                                or str(rt["name"]).lower() == key.lower()
                            ):
                                matched_return.add(r_idx)
                                found = True
                                break
                    else:
                        tr_key = ref_s.split(":", 1)[1].strip() if ref_low.startswith("track:") else ref_s
                        for tr in regular_tracks:
                            t_idx = int(tr["index"])
                            if (tr_key.isdigit() and int(tr_key) == t_idx) or str(tr["name"]).lower() == tr_key.lower():
                                matched_regular.add(t_idx)
                                found = True
                                break
                        if not found:
                            for rt in return_tracks:
                                r_idx = int(rt["index"])
                                if str(rt["name"]).lower() == ref_low:
                                    matched_return.add(r_idx)
                                    found = True
                                    break
                    if not found:
                        raise ValueError(
                            f"solo_tracks target {raw_ref!r} not found in project tracks or return tracks."
                        )

                solo_updates: list[dict[str, Any]] = []
                for tr in regular_tracks:
                    t_idx = int(tr["index"])
                    prev_solo = bool(tr.get("solo", False))
                    saved_solos.append({"track_ref": t_idx, "solo": prev_solo})
                    should_solo = t_idx in matched_regular
                    if should_solo != prev_solo:
                        solo_updates.append({"track_ref": t_idx, "solo": should_solo})
                for rt in return_tracks:
                    r_idx = int(rt["index"])
                    r_ref = f"return:{r_idx}"
                    prev_solo = bool(rt.get("solo", False))
                    saved_solos.append({"track_ref": r_ref, "solo": prev_solo})
                    should_solo = r_idx in matched_return
                    if should_solo != prev_solo:
                        solo_updates.append({"track_ref": r_ref, "solo": should_solo})
                if solo_updates:
                    ctx.client.send_command("set_mixer", {"updates": solo_updates}, timeout_sec=10.0)

            playback_state: dict[str, Any] = {}

            try:
                # For Arrangement captures, stop clips, clear back_to_arranger, and lock playhead
                # at exact start_bar BEFORE opening the WASAPI loopback stream.
                if is_arr:
                    prep_res = ctx.client.send_command(
                        "play_section",
                        {**play_payload, "action": "prepare"},
                        timeout_sec=10.0,
                    )
                    if prep_res.get("action") == "prepare":
                        play_payload["prepared"] = True
                        play_payload["stop_first"] = False

                def _trigger_live():
                    res = ctx.client.send_command("play_section", play_payload, timeout_sec=10.0)
                    playback_state.update(res)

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
            if playback_state:
                result["playback"] = playback_state
            if solo_tracks:
                result["solo_tracks"] = list(solo_tracks)
            return result

        return run_tool(_op)
