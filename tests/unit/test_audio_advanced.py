"""Unit tests for P2 advanced audio diagnostics, masking matrix, reference matching, and true sidechain chains."""

from __future__ import annotations

import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ableton_agent.audio.analyzer import analyze_audio_array, compute_third_octave_spectrum
from ableton_agent.audio.masking import analyze_stem_masking
from ableton_agent.audio.reference import compare_mix_to_reference
from ableton_agent.music.semantic_chains import apply_semantic_chain, compute_native_param_plan

REMOTE_HANDLERS_PARENT = Path(__file__).resolve().parents[2] / "remote_script"
if str(REMOTE_HANDLERS_PARENT) not in sys.path:
    sys.path.insert(0, str(REMOTE_HANDLERS_PARENT))

from AbletonAgent.handlers.common import CommandError  # noqa: E402
from AbletonAgent.handlers.devices import handle_set_device_routing  # noqa: E402


def _write_wav(path: Path, stereo: np.ndarray, sr: int = 48000) -> None:
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def test_third_octave_spectrum_tilt_plr_and_low_end_phase():
    sr = 48000
    t = np.linspace(0.0, 4.0, sr * 4, endpoint=False)

    # 1 kHz pure tone peaks cleanly in the 1k 1/3-octave band
    tone_1k = 0.25 * np.sin(2.0 * np.pi * 1000.0 * t)
    spec_1k, _ = compute_third_octave_spectrum(tone_1k, sr)
    assert len(spec_1k) == 29
    assert max(spec_1k, key=lambda k: spec_1k[k]) == "1k"

    # Low-end (<120 Hz) anti-phase hidden inside an overall positively correlated midrange mix!
    sub = 0.15 * np.sin(2.0 * np.pi * 60.0 * t)
    mid = 0.30 * np.sin(2.0 * np.pi * 800.0 * t)
    left = mid + sub
    right = mid - sub  # sub is anti-phase, mid is mono -> overall correlation > 0, low-end < 0
    rep = analyze_audio_array(np.stack([left, right], axis=1), sr, genre="chillstep")
    assert rep["stereo_correlation"] > 0.3
    assert rep["low_end_stereo_correlation"] < -0.8
    assert any("LOW_END_PHASE_ISSUE" in w for w in rep["warnings"])
    assert rep["plr_db"] is not None
    assert rep["psr_min_db"] is not None
    assert len(rep["third_octave_db"]) == 29


def test_stem_masking_detects_low_end_clash_and_clean_separation():
    sr = 48000
    t = np.linspace(0.0, 3.0, sr * 3, endpoint=False)

    # Kick & Bass both heavy at 80 Hz -> strong low-end masking conflict
    kick = 0.3 * np.sin(2.0 * np.pi * 80.0 * t)
    bass = 0.28 * np.sin(2.0 * np.pi * 82.0 * t)
    lead = 0.22 * np.sin(2.0 * np.pi * 2500.0 * t)

    clashing = analyze_stem_masking(
        {
            "Kick": (sr, np.stack([kick, kick], axis=1)),
            "Bass": (sr, np.stack([bass, bass], axis=1)),
            "Lead": (sr, np.stack([lead, lead], axis=1)),
        },
        genre="dubstep",
    )
    assert clashing["stem_count"] == 3
    assert clashing["clean_separation"] is False
    top = clashing["masking_conflicts"][0]
    assert set(top["pair"]) == {"Kick", "Bass"}
    assert top["overlap_pct"] >= 70.0
    assert top["freq_range_hz"][0] <= 100.0
    assert "sidechain" in top["recommendation"].lower()

    # Well-separated Kick (80 Hz) vs Lead (2500 Hz) -> clean
    clean = analyze_stem_masking(
        {
            "Kick": (sr, np.stack([kick, kick], axis=1)),
            "Lead": (sr, np.stack([lead, lead], axis=1)),
        }
    )
    assert clean["clean_separation"] is True
    assert clean["conflict_count"] == 0


def test_reference_comparison_deltas_and_disk_cache(tmp_path):
    sr = 48000
    t = np.linspace(0.0, 4.0, sr * 4, endpoint=False)

    # Bright, louder reference
    ref_sig = 0.32 * np.sin(2.0 * np.pi * 120.0 * t) + 0.24 * np.sin(2.0 * np.pi * 6000.0 * t)
    ref_wav = tmp_path / "reference.wav"
    _write_wav(ref_wav, np.stack([ref_sig, ref_sig * 0.85], axis=1), sr=sr)

    # Darker, quieter mix
    mix_sig = 0.14 * np.sin(2.0 * np.pi * 120.0 * t) + 0.02 * np.sin(2.0 * np.pi * 6000.0 * t)
    mix_stereo = np.stack([mix_sig, mix_sig], axis=1)

    cmp1 = compare_mix_to_reference(mix_stereo, sr, ref_wav, cache_dir=tmp_path, genre="future_bass")
    assert cmp1["deltas"]["lufs"] is not None and cmp1["deltas"]["lufs"] < -4.0
    assert cmp1["deltas"]["five_band_rel_db"]["high"] < -5.0
    assert any("quieter" in r.lower() for r in cmp1["recommendations"])
    assert any("darker" in r.lower() for r in cmp1["recommendations"])
    assert (tmp_path / "ref_cache.json").is_file()

    # Second run reuses cached reference cleanly
    cmp2 = compare_mix_to_reference(mix_stereo, sr, ref_wav, cache_dir=tmp_path, genre="future_bass")
    assert cmp2["deltas"]["lufs"] == cmp1["deltas"]["lufs"]


def test_semantic_chains_sidechain_fallback_space_send_and_bus_glue():
    # 1. sidechain_duck param plan computes BPM-synced release ms
    plan_sc = compute_native_param_plan("sidechain_duck", {"duck_amount": 60, "release_rate": "1/8"}, bpm=140.0)
    assert "[AI:SC] Compressor" in plan_sc
    assert plan_sc["[AI:SC] Compressor"]["raw"]["Attack"] == "1.00 ms"
    assert plan_sc["[AI:SC] Compressor"]["raw"]["Release"].endswith(" ms")

    # 2. sidechain_duck true sidechain success vs automatic fallback to pump_duck
    devices_list: list[dict[str, Any]] = []

    def _load(_tref, uri, rename_to):
        idx = len(devices_list)
        cls = "Compressor2" if "comp" in uri else ("AutoPan2" if "pan" in uri else "AudioFx")
        d = {"index": idx, "name": rename_to, "class_name": cls}
        devices_list.append(d)
        return {"added_devices": [d]}

    routed_calls: list[tuple[Any, Any, str, str]] = []
    res_ok = apply_semantic_chain(
        track_ref="Chords",
        chain_type="sidechain_duck",
        controls={"source_track": "Drums", "tap_point": "Post FX", "duck_amount": 55},
        get_track_detail_fn=lambda _: {"name": "Chords", "devices": list(devices_list), "session_clips": []},
        search_uri_fn=lambda q, cat: None if cat == "user_library" else f"uri:{q.lower().replace(' ', '_')}",
        load_device_fn=_load,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        set_device_routing_fn=lambda t, d, s, tp: (
            routed_calls.append((t, d, s, tp)) or {"input_routing_type": s, "input_routing_channel": tp, "warnings": []}
        ),
        bpm=140.0,
    )
    assert res_ok["mode"] == "true_sidechain"
    assert routed_calls == [("Chords", 0, "Drums", "Post FX")]

    # When LOM routing fails, gracefully falls back to Auto Pan pump_duck
    def _fail_route(*_a):
        raise RuntimeError("ERR_LOM_UNSUPPORTED: legacy Live build")

    res_fb = apply_semantic_chain(
        track_ref="Chords",
        chain_type="sidechain_duck",
        controls={"source_track": "Drums", "duck_amount": 50},
        get_track_detail_fn=lambda _: {"name": "Chords", "devices": list(devices_list), "session_clips": []},
        search_uri_fn=lambda q, cat: None if cat == "user_library" else f"uri:{q.lower().replace(' ', '_')}",
        load_device_fn=_load,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        set_device_routing_fn=_fail_route,
        bpm=140.0,
    )
    assert res_fb["mode"] == "pump_duck_fallback"
    assert res_fb["requested_chain_type"] == "sidechain_duck"
    assert "[AI:PD] Auto Pan" in res_fb["device_indices"]

    # 3. space_send applies pre-EQ + Hybrid Reverb + batch source sends
    sends_seen: list[Any] = []
    ret_devs: list[dict[str, Any]] = []

    def _load_ret(_tref, uri, rename_to):
        d = {"index": len(ret_devs), "name": rename_to, "class_name": "Hybrid" if "reverb" in uri else "Eq8"}
        ret_devs.append(d)
        return {"added_devices": [d]}

    res_sp = apply_semantic_chain(
        track_ref="return:0",
        chain_type="space_send",
        controls={"low_cut_hz": 280, "decay_sec": 3.0, "predelay_sync": "1/32", "source_sends": {"Chords": -10.0}},
        get_track_detail_fn=lambda _: {"name": "A-Reverb", "kind": "return", "index": 0, "devices": list(ret_devs)},
        search_uri_fn=lambda q, cat: None if cat == "user_library" else f"uri:{q.lower().replace(' ', '_')}",
        load_device_fn=_load_ret,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        set_mixer_fn=lambda u: sends_seen.append(u) or {"updated": len(u)},
        bpm=120.0,
    )
    assert "[AI:SP] EQ Eight" in res_sp["device_indices"]
    assert "[AI:SP] Space FX" in res_sp["device_indices"]
    assert sends_seen[0] == [{"track_ref": "Chords", "sends": {"0": -10.0}}]

    # Verify Hybrid Reverb vs legacy Reverb param plans match real Live 12.4 LOM names
    plan_hybrid = compute_native_param_plan(
        "space_send",
        {"decay_sec": 2.8, "predelay_sync": "1/32"},
        device_classes={"[AI:SP] Space FX": "Hybrid"},
        bpm=140.0,
    )
    assert plan_hybrid["[AI:SP] Space FX"]["raw"]["Predelay Sync"] == 0.0
    assert plan_hybrid["[AI:SP] Space FX"]["raw"]["Decay"] == "2.80 s"
    assert "Decay Time" not in plan_hybrid["[AI:SP] Space FX"]["raw"]

    plan_legacy_rev = compute_native_param_plan(
        "space_send",
        {"decay_sec": 2.8, "predelay_sync": "1/32"},
        device_classes={"[AI:SP] Space FX": "Reverb"},
        bpm=140.0,
    )
    assert plan_legacy_rev["[AI:SP] Space FX"]["raw"]["Decay Time"] == "2.80 s"

    # 4. bus_glue routes source_tracks and sets bus monitor='in'
    route_log: list[tuple[Any, Any, Any]] = []
    bus_devs: list[dict[str, Any]] = []

    def _load_bus(_tref, uri, rename_to):
        d = {"index": len(bus_devs), "name": rename_to, "class_name": "AudioFx"}
        bus_devs.append(d)
        return {"added_devices": [d]}

    res_bus = apply_semantic_chain(
        track_ref="Drum Bus",
        chain_type="bus_glue",
        controls={"glue": 40, "warmth": 25, "source_tracks": ["Kick", "Snare"]},
        get_track_detail_fn=lambda _: {"name": "Drum Bus", "kind": "track", "index": 5, "devices": list(bus_devs)},
        search_uri_fn=lambda q, cat: None if cat == "user_library" else f"uri:{q.lower().replace(' ', '_')}",
        load_device_fn=_load_bus,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        set_track_routing_fn=lambda t, out_r, mon: route_log.append((t, out_r, mon)) or {},
    )
    assert res_bus["routed_source_tracks"] == ["Kick", "Snare"]
    assert ("Drum Bus", None, "in") in route_log
    assert ("Kick", "Drum Bus", None) in route_log


def test_remote_handler_set_device_routing_success_and_unsupported():
    rt_drums = SimpleNamespace(display_name="1-Drums")
    rt_bass = SimpleNamespace(display_name="2-Bass")
    ch_pre = SimpleNamespace(display_name="Pre FX")
    ch_post = SimpleNamespace(display_name="Post FX")
    sc_param = SimpleNamespace(name="S/C On", value=0.0, min=0.0, max=1.0, is_enabled=True)

    comp = SimpleNamespace(
        name="[AI:SC] Compressor",
        class_name="Compressor2",
        parameters=[sc_param],
        available_input_routing_types=[rt_drums, rt_bass],
        input_routing_type=rt_bass,
        available_input_routing_channels=[ch_pre, ch_post],
        input_routing_channel=ch_pre,
    )
    eq = SimpleNamespace(name="EQ Eight", class_name="Eq8", parameters=[])
    track = SimpleNamespace(name="Chords", devices=[comp, eq])
    song = SimpleNamespace(tracks=[track], return_tracks=[], master_track=SimpleNamespace(name="Master", devices=[]))
    ctx = SimpleNamespace(get_song=lambda: song)

    res = handle_set_device_routing(
        ctx,
        {"track_ref": "Chords", "device_ref": 0, "source_track": "Drums", "tap_point": "Post FX"},
    )
    assert res["sidechain_enabled"] is True
    assert sc_param.value == 1.0
    assert res["input_routing_type"] == "1-Drums"
    assert res["input_routing_channel"] == "Post FX"

    with pytest.raises(CommandError) as exc_info:
        handle_set_device_routing(
            ctx,
            {"track_ref": "Chords", "device_ref": 1, "source_track": "Drums"},
        )
    assert exc_info.value.code == "ERR_LOM_UNSUPPORTED"
