"""Unit tests for musical units, scale_lock, automation curve interpolation, and humanization."""

from __future__ import annotations

import pytest

from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.scales import apply_scale_lock, canonical_scale_name
from ableton_agent.music.units import (
    bar_to_beat,
    bars_to_beats,
    beat_to_bar,
    interpolate_automation_curve,
    normalize_note_input,
    parse_pitch,
    parse_root_note,
    pitch_to_name,
)


def test_bar_beat_and_pitch_conversions():
    assert bar_to_beat(1.0, 4, 4) == 0.0
    assert bar_to_beat(5.0, 4, 4) == 16.0
    assert bar_to_beat(3.0, 3, 4) == 6.0
    assert bars_to_beats(8.0, 4, 4) == 32.0
    assert beat_to_bar(16.0, 4, 4) == 5.0

    assert parse_pitch("C4") == 60
    assert parse_pitch("F#3") == 54
    assert parse_pitch("Bb2") == 46
    assert pitch_to_name(60) == "C4"
    assert parse_root_note("F") == 5
    assert parse_root_note("Bb") == 10

    note = normalize_note_input({"pitch": "F3", "bar": 2, "beat": 2.5, "duration_beats": 1.0, "velocity": 85})
    assert note["pitch"] == 53
    assert note["start_time"] == pytest.approx(5.5)


def test_scale_lock_snap_and_warn():
    assert canonical_scale_name("natural minor") == "Minor"
    # F Minor = F, G, Ab, Bb, C, Db, Eb (pitch classes 5,7,8,10,0,1,3). E (4) is out of scale.
    notes = [
        {"pitch": 65, "start_time": 0.0, "duration": 1.0, "velocity": 90},  # F4 (in)
        {"pitch": 64, "start_time": 1.0, "duration": 1.0, "velocity": 90},  # E4 (out -> snaps to Eb4=63 or F4=65)
    ]
    snapped, report = apply_scale_lock(notes, root_note="F", scale_name="Minor", mode="snap")
    assert len(report) == 1
    assert snapped[0]["pitch"] == 65
    assert snapped[1]["pitch"] in (63, 65)

    warned, w_report = apply_scale_lock(notes, root_note="F", scale_name="Minor", mode="warn")
    assert warned[1]["pitch"] == 64
    assert len(w_report) == 1
    assert w_report[0]["action"] == "out_of_scale_warning"


def test_lofi_dilla_humanize_deterministic_and_musical():
    # 3-note chord at beat 0 + snare (38) at beat 1.0 + off-beat 16th hat (42) at 0.25
    notes = [
        {"pitch": 53, "start_time": 0.0, "duration": 2.0, "velocity": 80, "velocity_deviation": 0.0},
        {"pitch": 56, "start_time": 0.0, "duration": 2.0, "velocity": 80, "velocity_deviation": 0.0},
        {"pitch": 60, "start_time": 0.0, "duration": 2.0, "velocity": 80, "velocity_deviation": 0.0},
        {"pitch": 38, "start_time": 1.0, "duration": 0.25, "velocity": 95, "velocity_deviation": 0.0},
        {"pitch": 42, "start_time": 0.25, "duration": 0.25, "velocity": 75, "velocity_deviation": 0.0},
    ]
    out1 = apply_humanize(notes, bpm=82.0, clip_length_beats=16.0, spec="lofi_dilla")
    out2 = apply_humanize(notes, bpm=82.0, clip_length_beats=16.0, spec="lofi_dilla")
    assert out1 == out2  # Deterministic by seed

    # Snare lays back slightly behind beat 1.0
    snare = out1[3]
    assert snare["start_time"] > 1.0
    # Offbeat 16th hi-hat swings later than 0.25
    hat = out1[4]
    assert hat["start_time"] > 0.27
    # Live 12 velocity_deviation populated
    assert snare["velocity_deviation"] == 5.0
    # All notes stay clamped inside [0, 16)
    assert all(0.0 <= n["start_time"] < 16.0 for n in out1)


def test_interpolate_automation_curve_smoothness():
    steps = interpolate_automation_curve(
        [{"time_beats": 0.0, "value": 0.1}, {"time_beats": 4.0, "value": 0.9}],
        curve="s_curve",
        step_beats=0.25,
    )
    assert len(steps) == 16
    assert steps[0]["value"] > 0.1
    assert steps[-1]["value"] < 0.9
    # Monotonically increasing
    values = [s["value"] for s in steps]
    assert values == sorted(values)
