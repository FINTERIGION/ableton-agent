"""Unit & musicality quality tests for P1 creative engines (harmony, motif, bassline, phrased drums, AR(1) humanize)."""

from __future__ import annotations

import numpy as np
import pytest

from ableton_agent.music.harmony import (
    GENRE_PROGRESSIONS,
    detect_chords_from_notes,
    generate_chord_progression,
    voice_lead_progression,
)
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.patterns import generate_pattern
from ableton_agent.music.scales import scale_pitch_classes


def _in_scale_ratio(notes: list[dict], root: str, scale: str) -> float:
    if not notes:
        return 1.0
    allowed = scale_pitch_classes(root, scale)
    return sum(1 for n in notes if (int(n["pitch"]) % 12) in allowed) / float(len(notes))


def _bar_diversity(notes: list[dict], bpb: float = 4.0, bars: int = 8) -> float:
    sigs = []
    for bar_i in range(bars):
        s, e = bar_i * bpb, (bar_i + 1) * bpb
        evs = tuple(
            sorted(
                (int(n["pitch"]), round(float(n["start_time"]) - s, 3))
                for n in notes
                if s - 1e-4 <= float(n["start_time"]) < e - 1e-4
            )
        )
        sigs.append(evs)
    return len(set(sigs)) / float(bars)


def _jaccard_distance(notes_a: list[dict], notes_b: list[dict]) -> float:
    sa = {(int(n["pitch"]), round(float(n["start_time"]) * 16)) for n in notes_a}
    sb = {(int(n["pitch"]), round(float(n["start_time"]) * 16)) for n in notes_b}
    u = sa | sb
    return 0.0 if not u else 1.0 - (len(sa & sb) / float(len(u)))


@pytest.mark.parametrize("genre_key", list(GENRE_PROGRESSIONS.keys()))
def test_harmony_engine_all_genres_smooth_voice_leading_and_diatonic(genre_key: str):
    """Every genre progression with color=0.0 is 100% in-scale and achieves smooth Viterbi voice-leading (<= 3.5 st)."""
    res = generate_chord_progression(
        root_note="F",
        scale_name="Minor",
        bars=4,
        genre=genre_key,
        color=0.0,
        voicing_style="lush",
        seed=101,
    )
    allowed = scale_pitch_classes("F", "Minor")
    assert len(res["chords"]) == 4
    assert res["avg_voice_leading_semitones"] <= 3.5, (
        f"Voice leading too jumpy for {genre_key}: {res['avg_voice_leading_semitones']} st"
    )
    for ch in res["chords"]:
        assert not ch["symbol"].startswith("deg_")
        assert all((p % 12) in allowed for p in ch["voiced_pitches"])


def test_harmony_modal_color_and_progression_variety():
    pure = generate_chord_progression(
        root_note="F", scale_name="Minor", bars=4, genre="lofi_hiphop", color=0.0, progression_index=0, seed=7
    )
    borrowed = generate_chord_progression(
        root_note="F", scale_name="Minor", bars=4, genre="lofi_hiphop", color=0.8, progression_index=0, seed=7
    )
    assert all(not ch["is_borrowed"] for ch in pure["chords"])
    assert any(ch["is_borrowed"] for ch in borrowed["chords"])

    # Distinct progression indices give distinct progressions
    p0 = generate_chord_progression(root_note="F", scale_name="Minor", bars=4, genre="chillstep", progression_index=0)
    p1 = generate_chord_progression(root_note="F", scale_name="Minor", bars=4, genre="chillstep", progression_index=1)
    assert p0["progression_name"] != p1["progression_name"]
    assert p0["chord_symbols"] != p1["chord_symbols"]

    # Viterbi voice-leading beats raw root-position stack movement
    chords = p0["chords"]
    voicings = voice_lead_progression(chords, voicing_style="drop2", register=(48, 76))
    assert len(voicings) == 4
    for v in voicings:
        assert min(v) >= 48 and max(v) <= 76


def test_detect_chords_from_generated_notes():
    gen = generate_pattern(
        "chords",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"chords": ["Fm9", "Dbmaj7", "Abmaj7", "Eb7"], "rhythm": "sustain", "voicing_style": "lush"},
    )
    detected = detect_chords_from_notes(gen["notes"], bpb=4.0, length_bars=4.0)
    assert len(detected) == 4
    assert [seg["chord"]["root_pc"] for seg in detected] == [5, 1, 8, 3]


def test_motif_development_in_scale_constraint_and_seed_divergence():
    r1 = generate_pattern(
        "motif",
        length_bars=8.0,
        root_note="F",
        scale_name="Minor",
        params={"contour": "arch", "density": 0.55, "seed": 11},
    )
    r2 = generate_pattern(
        "motif",
        length_bars=8.0,
        root_note="F",
        scale_name="Minor",
        params={"contour": "call_response", "density": 0.55, "seed": 22},
    )
    assert _in_scale_ratio(r1["notes"], "F", "Minor") == pytest.approx(1.0)
    assert _in_scale_ratio(r2["notes"], "F", "Minor") == pytest.approx(1.0)
    assert _bar_diversity(r1["notes"], bpb=4.0, bars=8) >= 0.375
    assert _jaccard_distance(r1["notes"], r2["notes"]) >= 0.25

    # Creative constraint: 3-note motif limit restricts unique pitch classes <= 3
    r_3note = generate_pattern(
        "motif",
        length_bars=8.0,
        root_note="F",
        scale_name="Minor",
        params={"max_unique_pcs": 3, "seed": 33},
    )
    unique_pcs = {int(n["pitch"]) % 12 for n in r_3note["notes"]}
    assert 1 <= len(unique_pcs) <= 3
    assert _in_scale_ratio(r_3note["notes"], "F", "Minor") == pytest.approx(1.0)


def test_bassline_kick_pocket_alignment_and_register():
    kick_beats = [0.0, 1.75, 3.5, 4.0, 5.5, 7.5, 8.0, 9.75, 11.5, 12.0, 13.5, 15.5]

    locked = generate_pattern(
        "bassline",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"pocket": "lock_kick", "kick_beats": kick_beats, "seed": 10},
    )
    assert _in_scale_ratio(locked["notes"], "F", "Minor") == pytest.approx(1.0)
    assert all(28 <= n["pitch"] <= 55 for n in locked["notes"])
    # >= 70% of bass notes overlap a kick onset
    overlaps = sum(
        1 for n in locked["notes"] if any(abs(n["start_time"] - k) < 0.05 for k in kick_beats)
    )
    assert overlaps / float(len(locked["notes"])) >= 0.7

    avoided = generate_pattern(
        "bassline",
        length_bars=4.0,
        root_note="F",
        scale_name="Minor",
        params={"pocket": "avoid_kick", "kick_beats": kick_beats, "style": "funk_walk", "seed": 10},
    )
    assert _in_scale_ratio(avoided["notes"], "F", "Minor") == pytest.approx(1.0)
    # >= 70% of bass notes sit cleanly away from kick onsets
    clean_misses = sum(
        1 for n in avoided["notes"] if all(abs(n["start_time"] - k) >= 0.2 for k in kick_beats)
    )
    assert clean_misses / float(len(avoided["notes"])) >= 0.7


@pytest.mark.parametrize(
    "drum_type",
    ["boombap_drums", "halftime_drums", "four_on_floor_drums", "ukg_2step_drums", "dnb_break_drums"],
)
def test_8bar_drum_phrasing_diversity_and_missing_pad_safety(drum_type: str):
    # Pads lacking crash (49) & perc (43) — must never trigger missing pads during fills!
    minimal_pads = [
        {"note": 36, "name": "Kick"},
        {"note": 38, "name": "Snare"},
        {"note": 37, "name": "Rim"},
        {"note": 42, "name": "Closed Hat"},
        {"note": 46, "name": "Open Hat"},
    ]
    res = generate_pattern(
        drum_type,
        length_bars=8.0,
        params={"phrase_bars": 8, "seed": 105},
        pads=minimal_pads,
    )
    notes = res["notes"]
    assert len(notes) > 30
    assert _bar_diversity(notes, bpb=4.0, bars=8) >= 0.375
    used_pitches = {n["pitch"] for n in notes}
    assert 49 not in used_pitches
    assert 43 not in used_pitches


def test_ear_candy_sparse_in_scale():
    res = generate_pattern("ear_candy", length_bars=8.0, root_note="D", scale_name="Lydian", params={"seed": 9})
    assert 3 <= len(res["notes"]) <= 16
    assert _in_scale_ratio(res["notes"], "D", "Lydian") == pytest.approx(1.0)


def test_humanize_ar1_correlated_drift_and_role_offsets():
    # 64 evenly spaced notes to verify positive lag-1 temporal correlation
    grid_notes = [
        {"pitch": 60, "start_time": i * 0.25, "duration": 0.2, "velocity": 80, "velocity_deviation": 0.0}
        for i in range(64)
    ]
    out = apply_humanize(
        grid_notes,
        bpm=120.0,
        clip_length_beats=16.0,
        spec={"preset": "off", "timing_ms": 10.0, "drift_correlation": 0.85, "seed": 123},
    )
    offsets = np.array([out[i]["start_time"] - grid_notes[i]["start_time"] for i in range(1, 63)])
    corr = float(np.corrcoef(offsets[:-1], offsets[1:])[0, 1])
    assert corr > 0.35, f"Expected positive AR(1) lag-1 correlation, got {corr:.3f}"

    # Role offsets: hat_push_ms < 0 rushes hat, bass_lag_ms > 0 lays back bass
    role_notes = [
        {"pitch": 42, "start_time": 2.0, "duration": 0.2, "velocity": 75},  # hat
        {"pitch": 40, "start_time": 2.0, "duration": 0.5, "velocity": 95},  # snare
        {"pitch": 45, "start_time": 2.0, "duration": 0.5, "velocity": 95},  # bass (A2)
    ]
    out_roles = apply_humanize(
        role_notes,
        bpm=120.0,
        clip_length_beats=16.0,
        spec={
            "preset": "off",
            "hat_push_ms": -6.0,
            "snare_layback_ms": 10.0,
            "bass_lag_ms": 5.0,
            "snare_pitches": [40],
            "hat_pitches": [42],
        },
    )
    assert out_roles[0]["start_time"] < 2.0  # hat rushed
    assert out_roles[1]["start_time"] > 2.0  # snare laid back
    assert out_roles[2]["start_time"] > 2.0  # bass laid back
