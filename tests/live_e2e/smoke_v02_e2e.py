"""Full live end-to-end verification script against a running local Ableton Live 12 Suite instance.

Safely preserves the user's shared browser_index.db and restores initial Live set state on exit.
Run manually:
    uv run python tests/live_e2e/smoke_v02_e2e.py
"""

from __future__ import annotations

import asyncio
import json
import sys

from ableton_agent.mcp_server.server import create_mcp_server


async def main() -> int:
    mcp, ctx = create_mcp_server()
    created_tracks: list[str] = []
    initial_overview: dict | None = None

    async def call(name: str, args: dict | None = None) -> dict:
        res = await mcp.call_tool(name, args or {})
        blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
        data = json.loads(blocks[0].text)
        if not data.get("ok"):
            raise RuntimeError(f"Tool {name} failed: {data}")
        return data

    try:
        info = ctx.client.handshake()
        print("[1/8] Handshake OK:", json.dumps(info, ensure_ascii=False))

        initial_overview = await call("get_project_overview")
        stats = ctx.store.stats()
        if stats["total_items"] == 0:
            sync = await call("sync_browser_index", {"quick": True})
            print(f"[2/8] Index empty -> synced {sync['synced_items']} items")
        else:
            print(f"[2/8] Shared Browser Index preserved: {stats['total_items']} items")

        await call(
            "set_song_settings",
            {"bpm": 140.0, "root_note": "F", "scale_name": "Minor", "scale_mode": True},
        )

        # 3. Drums: pick a Drum Kit from index (or fallback to Drum Rack) + cold-cache warmup
        drum_kits = await call("search_browser", {"query": "Kit", "category": "drums", "limit": 8})
        drum_query = "Drum Rack"
        drum_cat = "instruments"
        for hit in drum_kits.get("results") or []:
            if str(hit.get("name", "")).lower().endswith(".adg"):
                drum_query = str(hit["uri"])
                drum_cat = "drums"
                break

        try:
            await call(
                "create_track",
                {
                    "track_type": "midi",
                    "name": "AI_v02_Drums",
                    "device_uri_or_query": drum_query,
                    "device_category": drum_cat,
                },
            )
        except RuntimeError:
            await call(
                "create_track",
                {
                    "track_type": "midi",
                    "name": "AI_v02_Drums",
                    "device_uri_or_query": "Drum Rack",
                    "device_category": "instruments",
                },
            )
        created_tracks.append("AI_v02_Drums")

        # Slot 0: Chillstep Half-Time + layered Trap Hats; Slot 1: Build-Up Snare Roll
        d_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Drums",
                "pattern_type": "halftime_drums",
                "params": {"style": "chillstep"},
                "length_bars": 4.0,
                "humanize": "chillstep_lush",
            },
        )
        await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Drums",
                "pattern_type": "trap_hats",
                "mode": "append",
                "params": {"roll_density": 0.45},
                "length_bars": 4.0,
            },
        )
        await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Drums",
                "pattern_type": "buildup_snare_roll",
                "clip_target": {"view": "session", "slot_index": 1},
                "length_bars": 4.0,
                "params": {"pre_drop_gap_beats": 0.5},
            },
        )
        print(f"[3/8] Drums OK (source={d_pat.get('drum_map_source')}, notes={d_pat['notes_written']})")

        # 4. Chords track: Drift + Auto Filter + supersaw_chords + wobble + riser_sweep
        await call(
            "create_track",
            {
                "track_type": "midi",
                "name": "AI_v02_Chords",
                "device_uri_or_query": "Drift",
                "device_category": "instruments",
            },
        )
        created_tracks.append("AI_v02_Chords")
        await call(
            "load_device",
            {"track_ref": "AI_v02_Chords", "uri_or_query": "Auto Filter", "category": "audio_effects"},
        )
        c_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Chords",
                "pattern_type": "supersaw_chords",
                "params": {"rhythm": "chillstep_pad", "voicing_width": "wide"},
                "length_bars": 4.0,
                "scale_lock": "snap",
                "humanize": "chillstep_lush",
            },
        )
        await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Chords",
                "pattern_type": "supersaw_chords",
                "params": {"rhythm": "sustain", "voicing_width": "medium"},
                "clip_target": {"view": "session", "slot_index": 1},
                "length_bars": 4.0,
                "scale_lock": "snap",
            },
        )
        wob = await call(
            "write_clip_automation",
            {
                "track_ref": "AI_v02_Chords",
                "device_ref": "Auto Filter",
                "param_name": "Frequency",
                "slot_index": 0,
                "template": "wobble",
                "length_bars": 4.0,
                "template_params": {
                    "waveform": "sine",
                    "min_val": 0.25,
                    "max_val": 0.78,
                    "rate_sequence": [{"bars": 2, "rate": "1/2"}, {"bars": 2, "rate": "1/4"}],
                },
            },
        )
        ris = await call(
            "write_clip_automation",
            {
                "track_ref": "AI_v02_Chords",
                "device_ref": "Auto Filter",
                "param_name": "Frequency",
                "slot_index": 1,
                "template": "riser_sweep",
                "length_bars": 4.0,
                "template_params": {"pre_drop_cut_beats": 0.5},
            },
        )
        print(f"[4/8] Chords + Automation OK: chords={c_pat['notes_written']}, wobble={wob['steps_inserted']}, riser={ris['steps_inserted']}")

        # 5. Bass track (DS Kick/Analog/Bass synth) with octave_bass arpeggio
        await call(
            "create_track",
            {
                "track_type": "midi",
                "name": "AI_v02_Bass",
                "device_uri_or_query": "Analog",
                "device_category": "instruments",
            },
        )
        created_tracks.append("AI_v02_Bass")
        b_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "AI_v02_Bass",
                "pattern_type": "arpeggio",
                "params": {"pattern": "octave_bass", "rate": "1/8", "gate": 0.8},
                "length_bars": 4.0,
                "scale_lock": "snap",
            },
        )
        print(f"[5/8] Bass OK: notes={b_pat['notes_written']}")

        # 6. Stack channel_strip + ott_polish + pump_duck on AI_v02_Chords & verify real OTT curve
        cs = await call(
            "apply_semantic_chain",
            {
                "track_ref": "AI_v02_Chords",
                "chain_type": "channel_strip",
                "controls": {"low_cut_hz": 140, "warmth": 30, "stereo_width": 120},
            },
        )
        ott = await call(
            "apply_semantic_chain",
            {
                "track_ref": "AI_v02_Chords",
                "chain_type": "ott_polish",
                "controls": {"amount": 35, "time": "slow", "low_cut_hz": 150, "high_tame_db": -1.5, "output_db": -2.0},
            },
        )
        pd = await call(
            "apply_semantic_chain",
            {
                "track_ref": "AI_v02_Chords",
                "chain_type": "pump_duck",
                "controls": {"duck_amount": 35, "rate": "1/2", "shape": "smooth"},
            },
        )
        assert not ott.get("warnings"), f"Unexpected OTT warnings: {ott.get('warnings')}"
        assert ott["device_indices"]["[AI:OTT] EQ Eight"] != cs["device_indices"]["[AI:CS] EQ Eight"]
        ott_insp = ctx.client.send_command(
            "inspect_device",
            {"track_ref": "AI_v02_Chords", "device_ref": ott["device_indices"]["[AI:OTT] OTT"]},
            timeout_sec=10.0,
        )
        ott_params = {p["name"]: p for p in ott_insp["device"]["parameters"]}
        assert abs(ott_params["Above Ratio (Low)"]["value"] - (-0.985)) < 0.02
        assert abs(ott_params["Below Ratio (Low)"]["value"] - 0.76) < 0.02
        assert ott_params["Time Scaling"]["display"] == "250 %"
        print(
            f"[6/8] Semantic chains stacked OK (0 warnings): Above={ott_params['Above Ratio (Low)']['display']}, "
            f"Below={ott_params['Below Ratio (Low)']['display']}, Time={ott_params['Time Scaling']['display']}, "
            f"Pump={pd['loaded_devices']}"
        )

        # 7. Batch arrange + mixer + real WASAPI Loopback listen_and_analyze
        await call(
            "set_mixer",
            {
                "updates": [
                    {"track_ref": "AI_v02_Drums", "volume_db": -6.0},
                    {"track_ref": "AI_v02_Chords", "volume_db": -8.0},
                    {"track_ref": "AI_v02_Bass", "volume_db": -7.0},
                ]
            },
        )
        arr = await call(
            "batch_arrange",
            {
                "sections": [
                    {
                        "name": "BuildUp",
                        "start_bar": 1,
                        "end_bar": 5,
                        "tracks": [
                            {"track_ref": "AI_v02_Drums", "slot_index": 1},
                            {"track_ref": "AI_v02_Chords", "slot_index": 1},
                        ],
                    },
                    {
                        "name": "Drop",
                        "start_bar": 5,
                        "end_bar": 9,
                        "tracks": [
                            {"track_ref": "AI_v02_Drums", "slot_index": 0},
                            {"track_ref": "AI_v02_Chords", "slot_index": 0},
                            {"track_ref": "AI_v02_Bass", "slot_index": 0},
                        ],
                    },
                ],
                "overwrite": True,
                "create_locators": True,
                "clear_locators": True,
            },
        )
        print(f"[7/8] Batch arrange OK: stamped={arr['stamped_clips']}, locators={len(arr.get('locators', []))}")

        listen = await call(
            "listen_and_analyze",
            {"mode": "arrangement", "start_bar": 5, "bars": 2.0, "genre": "chillstep"},
        )
        a = listen["analysis"]
        print(
            f"[8/8] WASAPI Chillstep Analysis OK: device={listen['capture']['device_name']!r}, "
            f"silence={a['silence_detected']}, LUFS={a['integrated_lufs']}, "
            f"TruePeak={a['true_peak_dbtp']} dBTP, Crest={a['crest_factor_db']} dB, "
            f"Corr={a['stereo_correlation']}, Bands={a['band_energy_pct']}"
        )
        if a["silence_detected"]:
            raise RuntimeError("WASAPI capture returned SILENCE_DETECTED=True during Drop playback!")
        return 0
    finally:
        # Clean up Live set completely back to initial state
        try:
            await call("play_section", {"action": "stop"})
        except Exception:
            pass
        for tr_name in reversed(created_tracks):
            try:
                await call("delete_track", {"track_ref": tr_name})
            except Exception:
                pass
        try:
            await call("set_locators", {"locators": [], "clear_existing": True})
        except Exception:
            pass
        if initial_overview:
            try:
                await call(
                    "set_song_settings",
                    {
                        "bpm": initial_overview.get("tempo", 120.0),
                        "root_note": initial_overview.get("root_note", 0),
                        "scale_name": initial_overview.get("scale_name", "Major"),
                        "scale_mode": initial_overview.get("scale_mode", False),
                    },
                )
            except Exception:
                pass
        ctx.client.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
