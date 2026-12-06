"""Module 7 MCP tools: audition playback, WASAPI self-listening, stem masking, reference matching, and master calibration."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ableton_agent.audio.analyzer import (
    _load_wav_float64,
    analyze_wav_file,
    compute_energy_metrics,
    evaluate_arrangement_energy_arc,
    resolve_genre_target,
)
from ableton_agent.audio.capture import record_loopback_wav
from ableton_agent.audio.masking import analyze_stem_masking
from ableton_agent.audio.reference import compare_mix_to_reference
from ableton_agent.config import validate_local_audio_path
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.semantic_chains import apply_semantic_chain as run_semantic_chain
from ableton_agent.music.units import bar_to_beat, bars_to_beats


@contextmanager
def _solo_session_guard(
    ctx: ServiceContext,
    overview: dict[str, Any],
    solo_tracks: list[int | str] | None,
) -> Iterator[None]:
    """Temporarily solo requested tracks/returns and guarantee full state restoration in finally."""
    if not solo_tracks:
        yield
        return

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

    # Co-solo any downstream Audio Bus tracks receiving output from soloed tracks (e.g. bus_glue routing)
    name_to_idx = {str(tr["name"]).strip().lower(): int(tr["index"]) for tr in regular_tracks}
    has_audio_bus = any(str(tr.get("type", "")).lower() == "audio" for tr in regular_tracks)
    if matched_regular and has_audio_bus:
        frontier = list(matched_regular)
        visited = set(matched_regular)
        for _ in range(4):
            if not frontier:
                break
            next_frontier: list[int] = []
            for t_idx in frontier:
                try:
                    det = ctx.client.send_command("get_track_detail", {"track_ref": t_idx}, timeout_sec=5.0)
                    out_type = str((det.get("routing") or {}).get("output_type") or "").strip().lower()
                    bus_idx = name_to_idx.get(out_type)
                    if bus_idx is not None and bus_idx not in visited:
                        visited.add(bus_idx)
                        matched_regular.add(bus_idx)
                        next_frontier.append(bus_idx)
                except Exception:
                    continue
            frontier = next_frontier

    saved_solos: list[dict[str, Any]] = []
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
    try:
        yield
    finally:
        if saved_solos:
            try:
                ctx.client.send_command("set_mixer", {"updates": saved_solos}, timeout_sec=10.0)
            except Exception:
                pass


def _capture_live_wav(
    ctx: ServiceContext,
    *,
    overview: dict[str, Any],
    mode: str,
    start_bar: float,
    bars: float,
    scene_index: int | None,
    audio_device: str | None,
    stop_after: bool = True,
    tag: str = "capture",
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    mode_norm = mode.strip().lower()
    if mode_norm not in ("arrangement", "session"):
        raise ValueError(f"Unsupported mode {mode!r}. Choose 'arrangement' or 'session'.")
    if bars <= 0.0 or bars > 32.0:
        raise ValueError(f"bars must be between 0 (exclusive) and 32.0, got {bars}.")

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
    wav_path = ctx.config.captures_dir / f"{tag}_{ts}_{ms:03d}.wav"
    playback_state: dict[str, Any] = {}

    try:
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

    return wav_path, capture_meta, playback_state


def register_audio_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def play_section(
        action: str = "play",
        mode: str = "arrangement",
        start_bar: float | None = None,
        end_bar: float | None = None,
        loop: bool = False,
        scene_index: int | None = None,
        stop_clips: bool = False,
    ) -> str:
        """Control Live playback for auditioning. mode='session' triggers Session Scene/Slots;
        mode='arrangement' clears Session clips/back_to_arranger and seeks to 1-indexed start_bar..end_bar.
        action='stop' stops transport (optionally stopping Session clips).
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            payload: dict[str, Any] = {
                "action": action,
                "mode": mode,
                "loop": loop,
                "stop_clips": stop_clips,
            }
            if scene_index is not None:
                payload["scene_index"] = scene_index
            if mode.lower() == "arrangement":
                if start_bar is not None:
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
        """Record live playback via WASAPI loopback and return acoustic diagnostics: LUFS (with excerpt scope),
        4x True Peak (dBTP), PLR/PSR, 5-band + 29-band 1/3-octave spectrum, spectral tilt, broadband & <120 Hz
        low-end stereo phase, and genre-specific mix suggestions. Optionally solo_tracks=['Drums', 'Bass'].
        """

        def _op():
            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            with _solo_session_guard(ctx, overview, solo_tracks):
                wav_path, capture_meta, playback_state = _capture_live_wav(
                    ctx,
                    overview=overview,
                    mode=mode,
                    start_bar=start_bar,
                    bars=bars,
                    scene_index=scene_index,
                    audio_device=audio_device,
                    stop_after=stop_after,
                    tag="capture",
                )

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

    @mcp.tool()
    def diagnose_stems(
        tracks: list[int | str] | None = None,
        mode: str = "arrangement",
        start_bar: float = 1.0,
        bars: float = 4.0,
        scene_index: int | None = None,
        genre: str = "general",
        audio_device: str | None = None,
    ) -> str:
        """Sequentially solo each target track (guaranteeing full solo restoration), capture WASAPI loopback,
        and compute a per-stem spectral report plus a pairwise 1/3-octave frequency masking conflict matrix
        with concrete EQ/sidechain separation fixes.
        """

        def _op():
            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            reg_tracks = list(overview.get("tracks") or [])
            skipped_bus_tracks: list[str] = []
            if tracks:
                targets = list(tracks)
            else:
                active_tracks = [t for t in reg_tracks if not bool(t.get("mute", False))]
                bus_names: set[str] = set()
                has_audio_tracks = any(str(t.get("type", "")).lower() == "audio" for t in reg_tracks)
                if has_audio_tracks and len(active_tracks) > 1:
                    name_set = {str(t.get("name", "")).strip().lower() for t in reg_tracks}
                    for tr in active_tracks:
                        try:
                            det = ctx.client.send_command(
                                "get_track_detail", {"track_ref": int(tr["index"])}, timeout_sec=5.0
                            )
                            out_type = str((det.get("routing") or {}).get("output_type") or "").strip().lower()
                            if out_type and out_type in name_set and out_type != str(tr.get("name", "")).strip().lower():
                                bus_names.add(out_type)
                        except Exception:
                            continue
                filtered: list[str] = []
                for t in active_tracks:
                    tname = str(t["name"])
                    if tname.strip().lower() in bus_names:
                        skipped_bus_tracks.append(tname)
                    else:
                        filtered.append(tname)
                if not filtered:
                    filtered = [str(t["name"]) for t in active_tracks]
                    skipped_bus_tracks.clear()
                targets = filtered[:8]
            if not targets:
                raise ValueError("No active tracks found to diagnose.")

            stem_arrays: dict[str, tuple[int, Any]] = {}
            for tref in targets:
                label = str(tref)
                with _solo_session_guard(ctx, overview, [tref]):
                    wav_path, _, _ = _capture_live_wav(
                        ctx,
                        overview=overview,
                        mode=mode,
                        start_bar=start_bar,
                        bars=bars,
                        scene_index=scene_index,
                        audio_device=audio_device,
                        stop_after=True,
                        tag="stem",
                    )
                sr, audio = _load_wav_float64(wav_path)
                stem_arrays[label] = (sr, audio)

            report = analyze_stem_masking(stem_arrays, genre=genre)
            report["mode"] = mode
            report["bars"] = bars
            if skipped_bus_tracks:
                report["skipped_bus_tracks"] = skipped_bus_tracks
            return report

        return run_tool(_op)

    @mcp.tool()
    def compare_to_reference(
        reference_wav: str,
        mode: str = "arrangement",
        start_bar: float = 1.0,
        bars: float = 4.0,
        scene_index: int | None = None,
        genre: str = "general",
        audio_device: str | None = None,
    ) -> str:
        """Compare live Ableton playback against a user-supplied reference WAV track (cached on disk),
        returning loudness, dynamics, stereo, and loudness-matched 5-band / 1/3-octave tonal deltas with fixes.
        """

        def _op():
            ref_path = validate_local_audio_path(
                reference_wav,
                allowed_extensions=frozenset({".wav"}),
                label="Reference WAV file",
            )
            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            wav_path, capture_meta, playback_state = _capture_live_wav(
                ctx,
                overview=overview,
                mode=mode,
                start_bar=start_bar,
                bars=bars,
                scene_index=scene_index,
                audio_device=audio_device,
                stop_after=True,
                tag="refcmp",
            )
            sr, mix_audio = _load_wav_float64(wav_path)
            comparison = compare_mix_to_reference(
                mix_audio,
                sr,
                ref_path,
                cache_dir=ctx.config.data_dir,
                genre=genre,
            )
            comparison["capture"] = capture_meta
            if playback_state:
                comparison["playback"] = playback_state
            return comparison

        return run_tool(_op)

    @mcp.tool()
    def calibrate_master_loudness(
        genre: str = "lofi_hiphop",
        target_lufs: float | None = None,
        ceiling_db: float = -1.0,
        mode: str = "arrangement",
        start_bar: float = 1.0,
        bars: float = 4.0,
        scene_index: int | None = None,
        max_iterations: int = 4,
        audio_device: str | None = None,
    ) -> str:
        """Closed-loop master loudness calibration: binary-searches `[AI:MC] Limiter` loudness (0..100) while
        enforcing `ceiling_db <= -1.0` and genre `crest_min`, converging within +/- 0.7 LU of target_lufs.
        """

        def _op():
            genre_key, g_target = resolve_genre_target(genre)
            eff_target_lufs = (
                float(target_lufs)
                if target_lufs is not None
                else round(0.5 * (g_target.lufs_min + g_target.lufs_max), 2)
            )
            eff_ceiling = min(-1.0, max(-6.0, float(ceiling_db)))
            n_iters = max(1, min(6, int(max_iterations)))

            def _apply_master(loudness_val: float) -> dict[str, Any]:
                def _get_detail(tref: int | str) -> dict[str, Any]:
                    return ctx.client.send_command("get_track_detail", {"track_ref": tref}, timeout_sec=10.0)

                def _search_uri(query: str, cat: str | None) -> str | None:
                    uri = ctx.store.find_exact_device_uri(query, category=cat)
                    if uri:
                        return uri
                    hits = ctx.store.search(query, category=cat, limit=3)
                    q_low = query.strip().lower()
                    for hit in hits:
                        if q_low in str(hit.get("name", "")).lower():
                            return str(hit["uri"])
                    return None

                def _load_dev(tref: int | str, uri: str, rename_to: str | None) -> dict[str, Any]:
                    payload: dict[str, Any] = {"track_ref": tref, "uri": uri, "position": "end"}
                    item = ctx.store.get_item_by_uri(uri)
                    if item and item.get("category"):
                        payload["category_hint"] = str(item["category"])
                    if rename_to:
                        payload["rename_to"] = rename_to
                    return ctx.load_device_with_warmup(payload, timeout_sec=20.0)

                def _set_params(
                    tref: int | str,
                    dref: int | str,
                    params: dict[str, float | str],
                    normalized: bool,
                ) -> dict[str, Any]:
                    return ctx.client.send_command(
                        "set_device_params",
                        {"track_ref": tref, "device_ref": dref, "params": params, "normalized": normalized},
                        timeout_sec=10.0,
                    )

                return run_semantic_chain(
                    track_ref="master",
                    chain_type="master_chain",
                    controls={"loudness": round(loudness_val, 1), "ceiling_db": eff_ceiling},
                    get_track_detail_fn=_get_detail,
                    search_uri_fn=_search_uri,
                    load_device_fn=_load_dev,
                    set_params_fn=_set_params,
                )

            lo, hi = 0.0, 100.0
            cur_loudness = 45.0
            history: list[dict[str, Any]] = []
            final_analysis: dict[str, Any] = {}
            converged = False
            best_safe: dict[str, Any] | None = None
            last_safe = False
            rolled_back_to_safe = False

            for step in range(1, n_iters + 1):
                _apply_master(cur_loudness)
                overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
                wav_path, _, _ = _capture_live_wav(
                    ctx,
                    overview=overview,
                    mode=mode,
                    start_bar=start_bar,
                    bars=bars,
                    scene_index=scene_index,
                    audio_device=audio_device,
                    stop_after=True,
                    tag="cal",
                )
                analysis = analyze_wav_file(wav_path, genre=genre_key)
                final_analysis = analysis
                measured = (
                    analysis["short_term_lufs_median"]
                    if analysis["short_term_lufs_median"] is not None
                    else analysis["integrated_lufs"]
                )
                tp = float(analysis["true_peak_dbtp"])
                crest = float(analysis["crest_factor_db"])

                entry = {
                    "iteration": step,
                    "loudness_control": round(cur_loudness, 1),
                    "measured_lufs": measured,
                    "true_peak_dbtp": tp,
                    "crest_factor_db": crest,
                }
                history.append(entry)

                if analysis["silence_detected"] or measured is None:
                    last_safe = False
                    break

                tp_ok = tp <= eff_ceiling + 0.05
                crest_ok = crest >= g_target.crest_min
                err = measured - eff_target_lufs
                last_safe = tp_ok and crest_ok
                if last_safe:
                    if best_safe is None or abs(err) < float(best_safe["abs_err"]):
                        best_safe = {
                            "loudness_control": entry["loudness_control"],
                            "abs_err": abs(err),
                            "analysis": analysis,
                        }

                if tp_ok and crest_ok and abs(err) <= 0.7:
                    converged = True
                    break

                if not tp_ok or not crest_ok or err > 0.7:
                    hi = cur_loudness
                    cur_loudness = 0.5 * (lo + hi)
                else:
                    lo = cur_loudness
                    cur_loudness = 0.5 * (lo + hi)

            final_loudness = history[-1]["loudness_control"] if history else cur_loudness
            warning: str | None = None
            if not converged and not last_safe:
                if best_safe is not None:
                    _apply_master(float(best_safe["loudness_control"]))
                    final_loudness = best_safe["loudness_control"]
                    final_analysis = best_safe["analysis"]
                    rolled_back_to_safe = True
                elif history and not final_analysis.get("silence_detected"):
                    warning = (
                        "No calibration iteration satisfied both ceiling and crest-factor constraints; "
                        "lower hot track faders or reduce bus compression before re-running calibration."
                    )

            result: dict[str, Any] = {
                "genre_key": genre_key,
                "target_lufs": eff_target_lufs,
                "ceiling_db": eff_ceiling,
                "converged": converged,
                "final_loudness_control": final_loudness,
                "rolled_back_to_safe": rolled_back_to_safe,
                "iterations": history,
                "final_analysis": final_analysis,
            }
            if warning:
                result["warning"] = warning
            return result

        return run_tool(_op)

    @mcp.tool()
    def analyze_arrangement_energy(
        bars_per_section: float = 4.0,
        sections: list[str] | None = None,
        audio_device: str | None = None,
    ) -> str:
        """Sample each Arrangement locator section (Intro, Verse, Build, Drop, Breakdown, Outro) via WASAPI
        loopback and validate macro energy arc: Drop vs Build loudness contrast, Breakdown relief, onset
        density, and spectral centroid progression.
        """

        def _op():
            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            locators = list(overview.get("locators") or [])
            if not locators:
                raise ValueError(
                    "No Arrangement locators found. Run batch_arrange(..., create_locators=True) or set_locators() first."
                )

            wanted = {s.strip().lower() for s in sections} if sections else None
            selected_locs = [
                loc
                for loc in locators
                if wanted is None or str(loc.get("name", "")).strip().lower() in wanted
            ][:10]
            if not selected_locs:
                raise ValueError("None of the requested section names matched Arrangement locators.")

            measured_sections: list[dict[str, Any]] = []
            for loc in selected_locs:
                start_bar = float(loc.get("bar", 1.0))
                wav_path, _, _ = _capture_live_wav(
                    ctx,
                    overview=overview,
                    mode="arrangement",
                    start_bar=start_bar,
                    bars=bars_per_section,
                    scene_index=None,
                    audio_device=audio_device,
                    stop_after=True,
                    tag="arc",
                )
                sr, audio = _load_wav_float64(wav_path)
                metrics = compute_energy_metrics(audio, sr)
                measured_sections.append(
                    {
                        "name": str(loc.get("name", f"Bar {start_bar:g}")),
                        "start_bar": start_bar,
                        **metrics,
                    }
                )

            return evaluate_arrangement_energy_arc(measured_sections)

        return run_tool(_op)
