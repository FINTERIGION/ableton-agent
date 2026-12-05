"""Unit tests for P4: semantic instrument sound-sculpting and arrangement energy arc evaluation."""

from __future__ import annotations

import numpy as np

from ableton_agent.audio.analyzer import compute_energy_metrics, evaluate_arrangement_energy_arc
from ableton_agent.music.sound_sculpt import build_sound_sculpt_plan


def test_sound_sculpt_known_synths_absolute_and_relative_modes():
    wt_params = [
        {"index": 0, "name": "Device On", "normalized_value": 1.0, "is_enabled": True},
        {"index": 10, "name": "Filter 1 Freq", "normalized_value": 0.40, "is_enabled": True},
        {"index": 11, "name": "Filter 1 Res", "normalized_value": 0.20, "is_enabled": True},
        {"index": 12, "name": "Amp Attack", "normalized_value": 0.10, "is_enabled": True},
        {"index": 13, "name": "Amp Release", "normalized_value": 0.30, "is_enabled": True},
        {"index": 14, "name": "Filter 1 Drive", "normalized_value": 0.0, "is_enabled": True},
        {"index": 15, "name": "Unison Amount", "normalized_value": 0.25, "is_enabled": True},
        {"index": 16, "name": "Osc 1 Pos", "normalized_value": 0.15, "is_enabled": True},
        {"index": 17, "name": "Volume", "normalized_value": 0.70, "is_enabled": True},
    ]

    plan_abs = build_sound_sculpt_plan(
        class_name="InstrumentVector",
        dev_params=wt_params,
        controls={"brightness": 75, "resonance": 100, "width": 60, "output_db": -6.0},
        mode="absolute",
    )
    assert plan_abs["normalized_updates"]["Filter 1 Freq"] == 0.75
    # Resonance capped at 0.85 to protect against harsh self-oscillation
    assert plan_abs["normalized_updates"]["Filter 1 Res"] == 0.85
    assert plan_abs["normalized_updates"]["Unison Amount"] == 0.6
    assert plan_abs["raw_updates"]["Volume"] == "-6.0 dB"
    assert plan_abs["unmatched_controls"] == []

    # Relative mode nudges from existing normalized_value
    plan_rel = build_sound_sculpt_plan(
        class_name="InstrumentVector",
        dev_params=wt_params,
        controls={"brightness": +20, "attack": -5},
        mode="relative",
    )
    assert plan_rel["normalized_updates"]["Filter 1 Freq"] == 0.6
    assert plan_rel["normalized_updates"]["Amp Attack"] == 0.05


def test_sound_sculpt_fuzzy_fallback_on_unknown_rack():
    rack_params = [
        {"index": 0, "name": "Macro Cutoff", "normalized_value": 0.5, "is_enabled": True},
        {"index": 1, "name": "Analog Drive", "normalized_value": 0.2, "is_enabled": True},
        {"index": 2, "name": "Disabled Resonance", "normalized_value": 0.1, "is_enabled": False},
    ]
    plan = build_sound_sculpt_plan(
        class_name="InstrumentGroupDevice",
        dev_params=rack_params,
        controls={"brightness": 80, "grit": 50, "resonance": 40, "nonexistent_knob": 50},
    )
    assert plan["normalized_updates"]["Macro Cutoff"] == 0.8
    assert plan["normalized_updates"]["Analog Drive"] == 0.5
    assert "resonance" in plan["unmatched_controls"]
    assert "nonexistent_knob" in plan["unmatched_controls"]


def test_energy_metrics_and_arrangement_energy_arc_warnings():
    sr = 48000
    t = np.linspace(0.0, 3.0, sr * 3, endpoint=False)

    # Quiet dark pad vs bright punchy pulsing drop
    pad = 0.06 * np.sin(2.0 * np.pi * 220.0 * t)
    # 4 Hz pulse envelope on bright chord -> high onset density & higher centroid
    env = 0.5 + 0.5 * np.sign(np.sin(2.0 * np.pi * 4.0 * t))
    drop = env * (0.28 * np.sin(2.0 * np.pi * 110.0 * t) + 0.18 * np.sin(2.0 * np.pi * 3500.0 * t))

    m_pad = compute_energy_metrics(np.stack([pad, pad], axis=1), sr)
    m_drop = compute_energy_metrics(np.stack([drop, drop], axis=1), sr)
    assert m_drop["lufs"] > m_pad["lufs"] + 4.0
    assert m_drop["spectral_centroid_hz"] > m_pad["spectral_centroid_hz"]
    assert m_drop["onset_density_hz"] > m_pad["onset_density_hz"]

    # Healthy arc: Intro (-18) -> Build (-14) -> Drop 1 (-8) -> Breakdown (-16)
    healthy = evaluate_arrangement_energy_arc(
        [
            {"name": "Intro", "start_bar": 1, "lufs": -18.0, "silence_detected": False},
            {"name": "Build-Up", "start_bar": 9, "lufs": -14.0, "silence_detected": False},
            {"name": "Drop 1", "start_bar": 17, "lufs": -8.0, "silence_detected": False},
            {"name": "Breakdown", "start_bar": 33, "lufs": -16.0, "silence_detected": False},
        ]
    )
    assert healthy["arc_healthy"] is True
    assert healthy["dynamic_range_lu"] == 10.0
    assert healthy["warnings"] == []

    # Flat arc: Build (-9.5) -> Drop (-9.0) -> Breakdown (-9.2) triggers both warnings
    flat = evaluate_arrangement_energy_arc(
        [
            {"name": "Build-Up", "start_bar": 1, "lufs": -9.5, "silence_detected": False},
            {"name": "Drop 1", "start_bar": 9, "lufs": -9.0, "silence_detected": False},
            {"name": "Breakdown", "start_bar": 25, "lufs": -9.2, "silence_detected": False},
        ]
    )
    assert flat["arc_healthy"] is False
    assert any("FLAT_DROP_CONTRAST" in w for w in flat["warnings"])
    assert any("NO_BREAKDOWN_RELIEF" in w for w in flat["warnings"])
    assert any("FLAT_OVERALL_ARC" in w for w in flat["warnings"])
