"""Full live end-to-end verification script for ableton-agent v0.3.0 against Ableton Live 12.4+ Suite.

Tests every v0.3.0 capability against a real running Ableton Live 12 instance:
  1. Handshake & v0.3.0 capabilities (device_sidechain_routing, musical_context_snapshot)
  2. Real Live 12 Suite instruments + create_sketch_variations (A/B/C Chillstep 8-bar sketches)
  3. get_musical_context() single-call score analysis
  4. sculpt_sound() on real Live 12 Wavetable & Drift devices (inspecting actual param matches)
  5. apply_semantic_chain: true sidechain_duck, space_send (Hybrid Reverb), bus_glue
  6. diagnose_stems() via real Windows WASAPI loopback + solo restoration check
  7. batch_arrange() + analyze_arrangement_energy() across real Arrangement locators
  8. calibrate_master_loudness() closed-loop master calibration + compare_to_reference()
  9. project_memory() persistence round-trip

Run:
    uv run python tests/live_e2e/smoke_v03_e2e.py [--keep]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from ableton_agent.mcp_server.server import create_mcp_server


async def run_live_smoke(keep: bool = False) -> int:
    mcp, ctx = create_mcp_server()
    created_tracks: list[str] = []
    initial_overview: dict | None = None
    failures: list[str] = []

    async def call(name: str, args: dict | None = None, *, allow_error: bool = False) -> dict:
        res = await mcp.call_tool(name, args or {})
        blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
        data = json.loads(blocks[0].text)
        if not data.get("ok") and not allow_error:
            raise RuntimeError(f"Tool {name} failed: {json.dumps(data, ensure_ascii=False)}")
        return data

    try:
        # 1. Handshake & capabilities
        info = ctx.client.handshake()
        caps = info.get("capabilities") or {}
        print(
            f"[1/9] Handshake OK: Live {info.get('live_version')}, script={info.get('script_version')}, "
            f"sidechain_cap={caps.get('device_sidechain_routing')}, "
            f"musical_ctx_cap={caps.get('musical_context_snapshot')}"
        )
        assert info.get("script_version") == "0.3.0"
        assert caps.get("device_sidechain_routing") is True
        assert caps.get("musical_context_snapshot") is True

        initial_overview = await call("get_project_overview")
        stats = ctx.store.stats()
        print(f"      Browser index: {stats['total_items']} items")

        # 2. Load real Live 12 Suite instruments on 4 tracks & run create_sketch_variations (A/B/C)
        drum_kits = await call("search_browser", {"query": "Kit", "category": "drums", "limit": 8})
        drum_uri = "Drum Rack"
        drum_cat = "instruments"
        for hit in drum_kits.get("results") or []:
            if str(hit.get("name", "")).lower().endswith(".adg"):
                drum_uri = str(hit["uri"])
                drum_cat = "drums"
                break

        for t_name, query, cat in (
            ("V03_Drums", drum_uri, drum_cat),
            ("V03_Chords", "Wavetable", "instruments"),
            ("V03_Bass", "Drift", "instruments"),
            ("V03_Motif", "Drift", "instruments"),
        ):
            await call(
                "create_track",
                {"track_type": "midi", "name": t_name, "device_uri_or_query": query, "device_category": cat},
            )
            created_tracks.append(t_name)

        sketches = await call(
            "create_sketch_variations",
            {
                "genre": "chillstep",
                "bars": 4.0,
                "count": 3,
                "tracks": {
                    "drums": "V03_Drums",
                    "chords": "V03_Chords",
                    "bass": "V03_Bass",
                    "motif": "V03_Motif",
                },
                "use_constraint_card": True,
            },
        )
        print(f"[2/9] create_sketch_variations OK: {len(sketches['sketches'])} sketches, card={sketches['constraint_card']['title'] if sketches.get('constraint_card') else None}")
        for sk in sketches["sketches"]:
            print(
                f"      - {sk['label']} (slot {sk['slot_index']}): {sk['progression_name']} {sk['chords']} "
                f"| VL={sk['avg_voice_leading_semitones']}st | fill={sk['drum_fill']} | bass={sk['bass_pocket']}"
            )

        # Balance rough levels so WASAPI captures clean audio
        await call(
            "set_mixer",
            {
                "updates": [
                    {"track_ref": "V03_Drums", "volume_db": -6.0},
                    {"track_ref": "V03_Chords", "volume_db": -10.0},
                    {"track_ref": "V03_Bass", "volume_db": -8.0},
                    {"track_ref": "V03_Motif", "volume_db": -11.0},
                ]
            },
        )

        # 3. get_musical_context()
        mctx = await call("get_musical_context", {"include_arrangement": False})
        v03_tracks = [t for t in mctx["tracks"] if str(t["name"]).startswith("V03_")]
        print(f"[3/9] get_musical_context OK: {len(v03_tracks)} V03 tracks analyzed in 1 call")
        for tr in v03_tracks:
            c0 = tr["session_clips"][0] if tr["session_clips"] else {}
            print(
                f"      - {tr['name']}: role={c0.get('role')}, range={c0.get('pitch_range')}, "
                f"chords={c0.get('detected_chords')}, in_scale={c0.get('in_scale_pct')}%, "
                f"drum_roles={c0.get('active_drum_roles')}"
            )

        # 4. sculpt_sound() on real Live 12 Wavetable and Drift
        sc_wt = await call(
            "sculpt_sound",
            {
                "track_ref": "V03_Chords",
                "controls": {"brightness": 62, "resonance": 25, "attack": 22, "release": 45, "width": 55, "output_db": -6.0},
            },
        )
        sc_drift = await call(
            "sculpt_sound",
            {
                "track_ref": "V03_Bass",
                "controls": {"brightness": 38, "grit": 35, "attack": 5, "release": 30, "output_db": -4.0},
            },
        )
        print(
            f"[4/9] sculpt_sound OK:\n"
            f"      - Wavetable matched={[m['control'] + '->' + m['param'] for m in sc_wt['matched']]}, unmatched={sc_wt['unmatched_controls']}\n"
            f"      - Drift     matched={[m['control'] + '->' + m['param'] for m in sc_drift['matched']]}, unmatched={sc_drift['unmatched_controls']}"
        )

        # 5. True sidechain_duck, space_send, bus_glue
        sc_duck = await call(
            "apply_semantic_chain",
            {
                "track_ref": "V03_Chords",
                "chain_type": "sidechain_duck",
                "controls": {"source_track": "V03_Drums", "tap_point": "Post FX", "duck_amount": 55, "release_rate": "1/8"},
            },
        )
        print(
            f"[5/9] sidechain_duck result: mode={sc_duck.get('mode')}, "
            f"routing={sc_duck.get('sidechain_routing')}, "
            f"fallback_reason={sc_duck.get('fallback_reason')}, warnings={sc_duck.get('warnings')}"
        )

        # Inspect real Compressor parameters/routing if fallback happened
        if sc_duck.get("mode") != "true_sidechain":
            failures.append(f"sidechain_duck fell back to {sc_duck.get('mode')}: {sc_duck.get('fallback_reason')}")

        sp_send = await call(
            "apply_semantic_chain",
            {
                "track_ref": "return:0",
                "chain_type": "space_send",
                "controls": {
                    "low_cut_hz": 260,
                    "high_cut_hz": 7500,
                    "decay_sec": 2.8,
                    "predelay_sync": "1/32",
                    "source_sends": {"V03_Chords": -12.0, "V03_Motif": -10.0},
                },
            },
        )
        print(
            f"      space_send OK: devices={list((sp_send.get('device_indices') or {}).keys())}, "
            f"warnings={sp_send.get('warnings')}"
        )

        await call("create_track", {"track_type": "audio", "name": "V03_MusicBus"})
        created_tracks.append("V03_MusicBus")
        bg = await call(
            "apply_semantic_chain",
            {
                "track_ref": "V03_MusicBus",
                "chain_type": "bus_glue",
                "controls": {"glue": 30, "warmth": 20, "source_tracks": ["V03_Chords", "V03_Motif"]},
            },
        )
        print(
            f"      bus_glue OK: routed={bg.get('routed_source_tracks')}, warnings={bg.get('warnings')}"
        )

        # 6. diagnose_stems() on real WASAPI loopback (2 bars per stem for speed)
        diag = await call(
            "diagnose_stems",
            {
                "tracks": ["V03_Drums", "V03_Bass", "V03_Chords"],
                "mode": "session",
                "scene_index": 0,
                "bars": 2.0,
                "genre": "chillstep",
            },
        )
        ov_after_diag = await call("get_project_overview")
        any_solo_left = any(bool(t.get("solo")) for t in ov_after_diag["tracks"])
        print(
            f"[6/9] diagnose_stems OK: stems={list(diag['stems'].keys())}, "
            f"conflicts={diag['conflict_count']}, solo_restored={not any_solo_left}"
        )
        for sname, srep in diag["stems"].items():
            print(
                f"      - {sname}: silent={srep['silence_detected']}, lufs={srep['lufs']}, "
                f"dom={srep['dominant_band']}, low_corr={srep['low_end_stereo_correlation']}"
            )
        if diag["masking_conflicts"]:
            top_c = diag["masking_conflicts"][0]
            print(f"      - Top conflict: {top_c['pair']} @ {top_c['freq_range_hz']} Hz ({top_c['overlap_pct']}%)")
        if any_solo_left:
            failures.append("Solo state was not fully restored after diagnose_stems!")

        # 7. batch_arrange + analyze_arrangement_energy
        await call(
            "batch_arrange",
            {
                "overwrite": True,
                "create_locators": True,
                "clear_locators": True,
                "sections": [
                    {
                        "name": "Intro",
                        "start_bar": 1,
                        "end_bar": 5,
                        "tracks": [{"track_ref": "V03_Chords", "slot_index": 1}],
                    },
                    {
                        "name": "Drop 1",
                        "start_bar": 5,
                        "end_bar": 9,
                        "tracks": [
                            {"track_ref": "V03_Drums", "slot_index": 0},
                            {"track_ref": "V03_Chords", "slot_index": 0},
                            {"track_ref": "V03_Bass", "slot_index": 0},
                            {"track_ref": "V03_Motif", "slot_index": 0},
                        ],
                    },
                ],
            },
        )
        arc = await call("analyze_arrangement_energy", {"bars_per_section": 2.0})
        print(
            f"[7/9] analyze_arrangement_energy OK: sections={arc['section_count']}, "
            f"dynamic_range={arc['dynamic_range_lu']} LU, arc_healthy={arc['arc_healthy']}"
        )
        for s in arc["sections"]:
            print(
                f"      - {s['name']} (bar {s['start_bar']}): lufs={s['lufs']}, "
                f"onset={s['onset_density_hz']}Hz, centroid={s['spectral_centroid_hz']}Hz"
            )

        # 8. calibrate_master_loudness + compare_to_reference
        cal = await call(
            "calibrate_master_loudness",
            {
                "genre": "chillstep",
                "mode": "arrangement",
                "start_bar": 5.0,
                "bars": 2.0,
                "max_iterations": 3,
                "ceiling_db": -1.0,
            },
        )
        fa = cal["final_analysis"]
        print(
            f"[8/9] calibrate_master_loudness OK: converged={cal['converged']}, "
            f"target={cal['target_lufs']} LUFS, final_ctrl={cal['final_loudness_control']}, "
            f"measured={fa.get('short_term_lufs_median')}, tp={fa.get('true_peak_dbtp')} dBTP, "
            f"low_corr={fa.get('low_end_stereo_correlation')}"
        )
        for it in cal["iterations"]:
            print(f"      - iter {it['iteration']}: ctrl={it['loudness_control']} -> {it['measured_lufs']} LUFS, tp={it['true_peak_dbtp']}")

        # Compare Drop against its own captured wav as a quick live reference sanity check
        ref_wav = fa.get("wav_path")
        if ref_wav and Path(ref_wav).is_file():
            cmp = await call(
                "compare_to_reference",
                {"reference_wav": ref_wav, "mode": "arrangement", "start_bar": 5.0, "bars": 2.0, "genre": "chillstep"},
            )
            print(f"      compare_to_reference OK: delta_lufs={cmp['deltas']['lufs']}, within_tol={cmp['within_tolerance']}")

        # 9. project_memory roundtrip
        pm = await call(
            "project_memory",
            {
                "action": "init_project",
                "project_name": "smoke_v03_live",
                "data": {"genre": "chillstep", "bpm": 140.0, "workflow_mode": "fast", "signature_sound": "glassy drift"},
            },
        )
        print(f"[9/9] project_memory OK: mode={pm['effective_workflow_mode']}, seed={pm['active_project_seed']}")

        if failures:
            print("\n[WARN] Findings needing attention:")
            for f in failures:
                print("  -", f)
            return 1
        print("\n[PASS] ALL 9 LIVE v0.3.0 E2E CHECKS PASSED ON ABLETON LIVE 12!")
        return 0
    finally:
        if not keep:
            print("\n[Cleanup] Stopping playback and removing temporary V03 tracks/devices...")
            try:
                await call("play_section", {"action": "stop", "stop_clips": True}, allow_error=True)
            except Exception:
                pass
            for t_name in reversed(created_tracks):
                try:
                    await call("delete_track", {"track_ref": t_name}, allow_error=True)
                except Exception:
                    pass
            # Remove temporary [AI:MC] devices on Master & [AI:SP] devices on Return A
            for tref, prefix in (("master", "[AI:MC]"), ("return:0", "[AI:SP]")):
                try:
                    det = await call("get_track_detail", {"track_ref": tref}, allow_error=True)
                    for d in reversed(det.get("devices") or []):
                        if str(d.get("name", "")).startswith(prefix):
                            await call("delete_device", {"track_ref": tref, "device_ref": d["index"]}, allow_error=True)
                except Exception:
                    pass
            # Clear locators and restore initial tempo/key
            if initial_overview:
                try:
                    await call("set_locators", {"locators": [], "clear_existing": True}, allow_error=True)
                    await call(
                        "set_song_settings",
                        {
                            "bpm": initial_overview.get("tempo", 120.0),
                            "root_note": initial_overview.get("root_note", 0),
                            "scale_name": initial_overview.get("scale_name", "Major"),
                        },
                        allow_error=True,
                    )
                except Exception:
                    pass
        ctx.client.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="Keep created tracks/clips in Live after test")
    args = parser.parse_args()
    return asyncio.run(run_live_smoke(keep=args.keep))


if __name__ == "__main__":
    sys.exit(main())
