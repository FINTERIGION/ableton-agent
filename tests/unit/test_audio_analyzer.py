"""Unit tests for the numpy/scipy/pyloudnorm acoustic mix analyzer."""

from __future__ import annotations

import numpy as np

from ableton_agent.audio.analyzer import GENRE_TARGETS, analyze_audio_array, resolve_genre_target


def test_analyzer_detects_silence():
    sr = 48000
    silent = np.zeros((sr * 2, 2), dtype=np.float64)
    report = analyze_audio_array(silent, sr, genre="lofi_hiphop")
    assert report["silence_detected"] is True
    assert report["mix_ready"] is False
    assert any("SILENCE_DETECTED" in w for w in report["warnings"])


def test_analyzer_detects_clipping_and_phase_inversion():
    sr = 48000
    t = np.linspace(0.0, 2.0, sr * 2, endpoint=False)
    sig = 0.98 * np.sin(2.0 * np.pi * 440.0 * t)
    # Anti-phase stereo (R = -L) near full scale
    anti_phase = np.stack([sig, -sig], axis=1)
    report = analyze_audio_array(anti_phase, sr, genre="lofi_hiphop")
    assert report["silence_detected"] is False
    assert report["clipping_risk"] is True
    assert report["true_peak_dbtp"] > -1.0
    assert report["stereo_correlation"] < -0.95
    assert any("CLIPPING_RISK" in w for w in report["warnings"])
    assert any("PHASE_ISSUE" in w for w in report["warnings"])


def test_analyzer_band_energy_identifies_excess_sub():
    sr = 48000
    t = np.linspace(0.0, 2.0, sr * 2, endpoint=False)
    sub_sine = 0.25 * np.sin(2.0 * np.pi * 40.0 * t)
    stereo = np.stack([sub_sine, sub_sine], axis=1)
    report = analyze_audio_array(stereo, sr, genre="lofi_hiphop")
    assert report["band_energy_pct"]["sub"] > 80.0
    assert any("EXCESS_SUB" in w for w in report["warnings"])
    assert report["stereo_correlation"] > 0.99
    assert report["integrated_lufs"] is not None


def test_all_10_genres_and_aliases_present_and_valid():
    expected_genres = {
        "lofi_hiphop",
        "ambient",
        "chillstep",
        "deep_house",
        "synthwave",
        "melodic_techno",
        "uk_garage",
        "liquid_dnb",
        "future_bass",
        "dubstep",
        "general",
    }
    assert expected_genres.issubset(set(GENRE_TARGETS.keys()))
    for key in expected_genres:
        t = GENRE_TARGETS[key]
        assert t.lufs_min < t.lufs_max
        assert t.true_peak_max <= -1.0
        assert t.bass_min_pct < t.bass_max_pct
        assert t.high_min_pct < t.high_max_pct

    assert resolve_genre_target("chill-step")[0] == "chillstep"
    assert resolve_genre_target("Melodic Dubstep")[0] == "dubstep"
    assert resolve_genre_target("ukg")[0] == "uk_garage"
    assert resolve_genre_target("dnb")[0] == "liquid_dnb"


def test_genre_differentiation_chillstep_vs_dubstep_vs_ambient():
    sr = 48000
    t = np.linspace(0.0, 2.0, sr * 2, endpoint=False)
    # Lush bass + midrange pad (~ -11.5 LUFS, right inside Chillstep -13.5..-9.5,
    # quieter than Dubstep -9.5..-5.5, and louder than Ambient -20..-13)
    sig = (
        0.22 * np.sin(2.0 * np.pi * 110.0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 440.0 * t)
        + 0.05 * np.sin(2.0 * np.pi * 6000.0 * t)
    )
    stereo = np.stack([sig, sig * 0.92], axis=1)

    r_chill = analyze_audio_array(stereo, sr, genre="chillstep")
    r_dub = analyze_audio_array(stereo, sr, genre="dubstep")
    r_amb = analyze_audio_array(stereo, sr, genre="ambient")

    assert r_chill["genre_key"] == "chillstep"
    assert not any("TOO_QUIET" in w for w in r_chill["warnings"])
    assert any("TOO_QUIET" in w for w in r_dub["warnings"])
    assert any("OVER_COMPRESSED_LOUD" in w for w in r_amb["warnings"])
