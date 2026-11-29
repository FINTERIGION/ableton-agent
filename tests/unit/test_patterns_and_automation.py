"""Unit tests for deterministic MIDI pattern generators, humanization presets, and automation templates."""

from __future__ import annotations

import pytest

from ableton_agent.music.automation import (
    AUTOMATION_TEMPLATES,
    MAX_AUTOMATION_STEPS,
    generate_automation_template,
)
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.patterns import (
    PATTERN_TYPES,
    default_progression_for_scale,
    generate_pattern,
    infer_drum_map_from_pads,
    parse_chord_symbol,
)


def test_chord_parser_and_diatonic_fallback():
    fm9 = parse_chord_symbol("Fm9")
    assert fm9["root_pc"] == 5
    assert fm9["intervals"] == (0, 3, 7, 10, 14)

    slash = parse_chord_symbol("Abmaj7/C")
    assert slash["root_pc"] == 8
    assert slash["bass_pitch"] % 12 == 0
    assert slash["bass_pitch"] < min(slash["pitches"])

    sus = parse_chord_symbol("Ebsus2")
    assert sus["intervals"] == (0, 2, 7)

    prog = default_progression_for_scale("F", "Minor", bars=4)
    assert len(prog) == 4
    assert all(len(ch["pitches"]) >= 3 for ch in prog)


def test_infer_drum_map_from_non_gm_pads_and_overrides():
    pads = [
        {"note": 48, "name": "808 Kick Sub"},
        {"note": 50, "name": "Snare Heavy"},
        {"note": 51, "name": "Rim Click"},
        {"note": 54, "name": "Closed Hat Crisp"},
        {"note": 56, "name": "Open HH Wash"},
    ]
    dmap, src = infer_drum_map_from_pads(pads)
    assert src == "drum_rack"
    assert dmap["kick"] == 48
    assert dmap["snare"] == 50
    assert dmap["rim"] == 51
    assert dmap["closed_hat"] == 54
    assert dmap["open_hat"] == 56

    dmap_ov, src_ov = infer_drum_map_from_pads(
        pads, overrides={"kick": "C2", "snare": 40, "closed_hat": 44}
    )
    assert src_ov == "overrides"
    assert dmap_ov["kick"] == 36
    assert dmap_ov["snare"] == 40
    assert dmap_ov["closed_hat"] == 44

    dmap_gm, src_gm = infer_drum_map_from_pads(None)
    assert src_gm == "gm_fallback"
    assert dmap_gm["kick"] == 36


@pytest.mark.parametrize("pattern_type", PATTERN_TYPES)
def test_all_9_pattern_generators_valid_and_deterministic(pattern_type):
    params = {}
    if pattern_type == "halftime_drums":
        params = {"style": "chillstep"}
    elif pattern_type == "arpeggio":
        params = {"pattern": "octave_bass", "rate": "1/16"}
    elif pattern_type == "supersaw_chords":
        params = {"chords": ["Fm9", "Dbmaj9", "Abmaj7", "Eb"], "rhythm": "future_bass_stabs"}

    r1 = generate_pattern(
        pattern_type,
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params=params,
    )
    r2 = generate_pattern(
        pattern_type,
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params=params,
    )
    assert r1 == r2
    notes = r1["notes"]
    assert len(notes) > 0
    total_beats = 16.0
    for n in notes:
        assert 0 <= n["pitch"] <= 127
        assert 0.0 <= n["start_time"] < total_beats
        assert n["duration"] >= 0.03125
        assert n["start_time"] + n["duration"] <= total_beats + 1e-4


def test_buildup_snare_roll_accelerates_with_pre_drop_gap():
    res = generate_pattern(
        "buildup_snare_roll",
        length_bars=4.0,
        params={"pre_drop_gap_beats": 1.0, "start_velocity": 50, "end_velocity": 124},
    )
    notes = res["notes"]
    assert all(n["start_time"] < 15.0 for n in notes)
    assert notes[-1]["velocity"] > notes[0]["velocity"]
    assert len(notes) > 20


def test_new_v02_humanize_presets():
    notes = [
        {"pitch": 53, "start_time": 0.0, "duration": 2.0, "velocity": 82, "velocity_deviation": 0.0},
        {"pitch": 56, "start_time": 0.0, "duration": 2.0, "velocity": 82, "velocity_deviation": 0.0},
        {"pitch": 60, "start_time": 0.0, "duration": 2.0, "velocity": 82, "velocity_deviation": 0.0},
        {"pitch": 42, "start_time": 0.25, "duration": 0.2, "velocity": 72, "velocity_deviation": 0.0},
    ]
    for preset in ("ukg_2step", "halftime_heavy", "chillstep_lush", "liquid_dnb"):
        out = apply_humanize(notes, bpm=140.0, clip_length_beats=16.0, spec=preset)
        assert len(out) == 4
        assert all(0.0 <= n["start_time"] < 16.0 for n in out)
    # ukg_2step has strong 16th-note swing on off-beat hat at 0.25
    ukg_out = apply_humanize(notes, bpm=132.0, clip_length_beats=16.0, spec="ukg_2step")
    assert ukg_out[3]["start_time"] > 0.28


@pytest.mark.parametrize("template", AUTOMATION_TEMPLATES)
def test_automation_templates_bounds_and_wobble_multi_rate(template):
    params = {}
    if template == "wobble":
        params = {
            "waveform": "sharkfin",
            "min_val": 0.15,
            "max_val": 0.85,
            "rate_sequence": [
                {"bars": 1, "rate": "1/4"},
                {"bars": 1, "rate": "1/8"},
                {"bars": 1, "rate": "1/8T"},
                {"bars": 1, "rate": "1/16"},
            ],
        }
    elif template == "riser_sweep":
        params = {"pre_drop_cut_beats": 0.5, "cut_val": 0.05}

    out = generate_automation_template(template, length_bars=4.0, params=params)
    steps = out["steps"]
    assert 0 < len(steps) <= MAX_AUTOMATION_STEPS
    for s in steps:
        assert s["time"] >= 0.0
        assert s["length"] >= 0.015625
        assert 0.0 <= s["value"] <= 1.0

    if template == "riser_sweep":
        assert steps[-1]["value"] == pytest.approx(0.05)


def test_wobble_respects_max_automation_steps_cap():
    out = generate_automation_template(
        "wobble",
        length_bars=16.0,
        params={"rate": "1/16T", "waveform": "sine"},
    )
    assert len(out["steps"]) <= MAX_AUTOMATION_STEPS


def test_drum_map_skips_absent_crash_pad_like_traperator_kit():
    # Simulates TraPERATOR Kit where pad 49 is 'Digi Doo' (NOT a crash cymbal!)
    traperator_pads = [
        {"note": 36, "name": "808 Kick"},
        {"note": 38, "name": "808 Snare"},
        {"note": 42, "name": "Closed Hat"},
        {"note": 46, "name": "Open Hat"},
        {"note": 49, "name": "Digi Doo"},
    ]
    dmap, src = infer_drum_map_from_pads(traperator_pads)
    assert src == "drum_rack"
    assert "crash" not in dmap
    assert "perc" not in dmap

    res = generate_pattern(
        "halftime_drums",
        length_bars=4.0,
        params={"style": "dubstep"},
        pads=traperator_pads,
    )
    pitches = {n["pitch"] for n in res["notes"]}
    assert 49 not in pitches
    assert "crash" in res["metadata"]["skipped_missing_roles"]


def test_buildup_snare_pitch_ramp_supersaw_gap_riser_styles_and_cut_behavior():
    # Pitch-ramping snare roll on a Simpler snare track (MIDI 60 = unity pitch in Ableton Simpler)
    roll = generate_pattern(
        "buildup_snare_roll",
        length_bars=4.0,
        params={
            "snare_pitch": 60,
            "pitch_ramp_semitones": 12,
            "pitch_ramp_start_fraction": 0.25,
            "pre_drop_gap_beats": 1.0,
        },
    )
    roll_notes = roll["notes"]
    assert roll_notes[0]["pitch"] == 60
    assert roll_notes[-1]["pitch"] >= 70
    assert all(n["start_time"] < 15.0 for n in roll_notes)

    # Supersaw chords and arpeggio with pre_drop_gap_beats cleanly truncate before drop
    ch = generate_pattern(
        "supersaw_chords",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"rhythm": "melodic_dubstep_swell", "pre_drop_gap_beats": 1.0},
    )
    assert ch["notes"]
    assert all(n["start_time"] + n["duration"] <= 15.0 + 1e-4 for n in ch["notes"])

    arp = generate_pattern(
        "arpeggio",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"rate": "1/16", "pre_drop_gap_beats": 1.0},
    )
    assert arp["notes"]
    assert all(n["start_time"] + n["duration"] <= 15.0 + 1e-4 for n in arp["notes"])

    # Riser octave_riser style builds layered notes with clean pre-drop gap
    riser = generate_pattern(
        "riser",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"style": "octave_riser", "pre_drop_gap_beats": 1.0},
    )
    assert len(riser["notes"]) == 4
    assert all(n["start_time"] + n["duration"] <= 15.0 + 1e-4 for n in riser["notes"])

    # riser_sweep cut_behavior='hold' prevents abrupt cutoff drop thump
    hold_sweep = generate_automation_template(
        "riser_sweep",
        length_bars=4.0,
        params={"min_val": 0.2, "max_val": 0.92, "pre_drop_cut_beats": 1.0, "cut_behavior": "hold"},
    )
    assert hold_sweep["steps"][-1]["value"] == pytest.approx(0.92)
    assert hold_sweep["metadata"]["cut_behavior"] == "hold"

    ramp_sweep = generate_automation_template(
        "riser_sweep",
        length_bars=4.0,
        params={"min_val": 0.2, "max_val": 0.92, "pre_drop_cut_beats": 1.0, "cut_val": 0.0, "cut_behavior": "ramp_down"},
    )
    assert ramp_sweep["steps"][-1]["value"] == pytest.approx(0.0)
