"""Module 5 MCP tools: batch Arrangement stamping, locators, and smooth clip automation envelopes."""

from __future__ import annotations

from typing import Any

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.automation import generate_automation_template
from ableton_agent.music.units import bar_to_beat, interpolate_automation_curve


def register_arrange_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def batch_arrange(
        sections: list[dict[str, Any]],
        overwrite: bool = False,
        repeat_to_fill: bool = True,
        create_locators: bool = True,
        clear_locators: bool = False,
        expected_revision: int | None = None,
    ) -> str:
        """Stamp an entire song arrangement onto the Arrangement timeline in ONE atomic Undo step.
        Each section dict has:
          - name: section label (e.g. 'Intro', 'Verse 1', 'Hook', 'Outro')
          - start_bar: 1-indexed start bar (e.g. 1)
          - end_bar: 1-indexed exclusive end bar (e.g. 9 for an 8-bar section)
          - tracks: list of {track_ref: index|name, slot_index: int} specifying which Session clip plays.
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            placements: list[dict[str, Any]] = []
            locators: list[dict[str, Any]] = []

            for sec in sections:
                start_bar = float(sec["start_bar"])
                end_bar = float(sec["end_bar"])
                start_beat = bar_to_beat(start_bar, song_info.sig_num, song_info.sig_den)
                end_beat = bar_to_beat(end_bar, song_info.sig_num, song_info.sig_den)
                if end_beat <= start_beat:
                    raise ValueError(f"Section {sec.get('name')!r} has end_bar <= start_bar.")

                if create_locators and sec.get("name"):
                    locators.append({"name": str(sec["name"]), "time_beats": start_beat})

                for tr in sec.get("tracks") or []:
                    placements.append(
                        {
                            "track_ref": tr["track_ref"],
                            "slot_index": int(tr.get("slot_index", 0)),
                            "start_beat": start_beat,
                            "end_beat": end_beat,
                        }
                    )

            payload: dict[str, Any] = {
                "placements": placements,
                "overwrite": overwrite,
                "repeat_to_fill": repeat_to_fill,
                "locators": locators,
                "clear_locators": clear_locators,
            }
            if expected_revision is not None:
                payload["expected_revision"] = expected_revision
            res = ctx.client.send_command("batch_arrange", payload, timeout_sec=30.0)
            if int(res.get("stamped_clips", 0)) > 0:
                ctx.update_guard_state(arrangement_clip_count=int(res["stamped_clips"]))
            return res

        return run_tool(_op)

    @mcp.tool()
    def set_locators(
        locators: list[dict[str, Any]],
        clear_existing: bool = False,
    ) -> str:
        """Create or rename Arrangement Cue Points (locators) safely without accidentally deleting duplicates.
        Each item: {name: 'Hook', bar: 17} (1-indexed bar) or {name: 'Hook', time_beats: 64.0}.
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            converted = []
            for item in locators:
                if "time_beats" in item:
                    t_beats = float(item["time_beats"])
                elif "bar" in item:
                    t_beats = bar_to_beat(float(item["bar"]), song_info.sig_num, song_info.sig_den)
                else:
                    raise ValueError("Each locator must provide 'bar' or 'time_beats'.")
                converted.append({"name": str(item["name"]), "time_beats": t_beats})
            return ctx.client.send_command(
                "set_locators",
                {"locators": converted, "clear_existing": clear_existing},
                timeout_sec=15.0,
            )

        return run_tool(_op)

    @mcp.tool()
    def write_clip_automation(
        track_ref: int | str,
        device_ref: int | str,
        param_name: str,
        points: list[dict[str, float]] | None = None,
        slot_index: int = 0,
        curve: str = "linear",
        step_beats: float | None = None,
        normalized: bool = True,
        clear_existing: bool = True,
        template: str | None = None,
        template_params: dict[str, Any] | None = None,
        length_bars: float | None = None,
    ) -> str:
        """Write smooth Session Clip automation (filter sweeps, rhythmic Wobbles, fade-ins/outs)
        either from explicit breakpoint `points` OR a deterministic `template`:
        - templates: 'wobble' (1/2..1/16T + rate_sequence, sine/triangle/saw_down/sharkfin/square),
          'filter_sweep' (up/down/arch), 'riser_sweep' (exp + pre_drop_cut_beats),
          'pump_envelope' (beat-synced ducking), 'stutter_gate' (rhythmic slicing).
        When `template` is used and `length_bars` is omitted, automatically matches the target Session clip's length.
        device_ref can be a device index/name OR 'mixer' (with param_name='volume'|'pan'|'send:0'|'send:A').
        Each point: {bar: 1.0, value: 0.2} (1-indexed bar within clip) or {time_beats: 0.0, value: 0.2}.
        """

        def _op():
            song_info = ctx.ensure_song_cache()
            tmpl_meta: dict[str, Any] | None = None
            if template:
                eff_length_bars = length_bars
                if eff_length_bars is None:
                    try:
                        det = ctx.client.send_command(
                            "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
                        )
                        bpb = float(song_info.sig_num) * (4.0 / float(song_info.sig_den))
                        for sc in det.get("session_clips") or []:
                            if int(sc.get("slot_index", -1)) == int(slot_index):
                                clip_beats = float(sc.get("length_beats", 0.0))
                                if clip_beats > 0.0 and bpb > 0.0:
                                    eff_length_bars = clip_beats / bpb
                                break
                    except Exception:
                        pass
                if eff_length_bars is None:
                    eff_length_bars = 4.0

                gen = generate_automation_template(
                    template,
                    length_bars=eff_length_bars,
                    sig_num=song_info.sig_num,
                    sig_den=song_info.sig_den,
                    params=template_params,
                    step_beats=step_beats,
                    normalized=normalized,
                )
                steps = gen["steps"]
                tmpl_meta = gen["metadata"]
            elif points:
                beat_points = []
                for pt in points:
                    if "time_beats" in pt:
                        t_val = float(pt["time_beats"])
                    elif "bar" in pt:
                        t_val = bar_to_beat(float(pt["bar"]), song_info.sig_num, song_info.sig_den)
                    else:
                        raise ValueError("Each automation point requires 'bar' or 'time_beats'.")
                    beat_points.append({"time_beats": t_val, "value": float(pt["value"])})

                steps = interpolate_automation_curve(
                    beat_points,
                    curve=curve,
                    step_beats=0.25 if step_beats is None else step_beats,
                )
            else:
                raise ValueError("Provide either `points` or `template`.")

            res = ctx.client.send_command(
                "write_clip_automation",
                {
                    "track_ref": track_ref,
                    "clip_target": {"view": "session", "slot_index": slot_index},
                    "device_ref": device_ref,
                    "param_name": param_name,
                    "steps": steps,
                    "normalized": normalized,
                    "clear_existing": clear_existing,
                },
                timeout_sec=15.0,
            )
            if template:
                res["template"] = template
                res["template_metadata"] = tmpl_meta or {}
                if (
                    template.strip().lower() == "riser_sweep"
                    and tmpl_meta
                    and float(tmpl_meta.get("pre_drop_cut_beats", 0.0)) > 0.0
                    and tmpl_meta.get("cut_behavior") == "drop"
                    and any(tok in param_name.lower() for tok in ("freq", "cutoff", "filter"))
                ):
                    res["hint"] = (
                        "Filter riser_sweep with cut_behavior='drop' closes the cutoff abruptly at the pre-drop gap; "
                        "if sustaining MIDI notes are still active, pass pre_drop_gap_beats (or edit_clip_notes trim_end) "
                        "and/or use cut_behavior='hold' (cutting mixer volume instead) to avoid a low-end thump."
                    )
            return res

        return run_tool(_op)
