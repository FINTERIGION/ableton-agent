"""Reference track comparison with on-disk profile caching and actionable EQ/dynamics deltas."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from ableton_agent.audio.analyzer import (
    _load_wav_float64,
    analyze_audio_array,
)


def _load_or_analyze_reference(
    ref_path: Path,
    *,
    cache_dir: Path | None,
    genre: str,
) -> dict[str, Any]:
    resolved = ref_path.expanduser().resolve()
    if not resolved.is_file():
        raise ValueError(f"Reference WAV file not found: {resolved}")
    if resolved.suffix.lower() != ".wav":
        raise ValueError(
            f"Reference file '{resolved.name}' must be a .wav file (convert MP3/FLAC to WAV first)."
        )

    stat = resolved.stat()
    cache_key = f"{resolved}|{stat.st_mtime_ns}|{stat.st_size}"
    cache_file = (cache_dir / "ref_cache.json") if cache_dir is not None else None

    if cache_file is not None and cache_file.is_file():
        try:
            cache_data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cache_data, dict) and cache_key in cache_data:
                cached_entry = dict(cache_data[cache_key])
                if float(cached_entry.get("rms_dbfs", -100.0)) >= -60.0:
                    return cached_entry
        except Exception:
            pass

    sr, audio = _load_wav_float64(resolved)
    ref_report = analyze_audio_array(audio, sr, genre=genre)
    if ref_report["silence_detected"]:
        raise ValueError(
            f"Reference WAV file '{resolved.name}' is silent (< -60 dBFS); cannot compare tonal balance."
        )
    compact_ref = {
        "path": str(resolved),
        "sample_rate": sr,
        "duration_sec": ref_report["duration_sec"],
        "integrated_lufs": ref_report["integrated_lufs"],
        "short_term_lufs_median": ref_report["short_term_lufs_median"],
        "true_peak_dbtp": ref_report["true_peak_dbtp"],
        "rms_dbfs": ref_report["rms_dbfs"],
        "crest_factor_db": ref_report["crest_factor_db"],
        "plr_db": ref_report["plr_db"],
        "stereo_correlation": ref_report["stereo_correlation"],
        "low_end_stereo_correlation": ref_report["low_end_stereo_correlation"],
        "spectral_tilt_db_per_oct": ref_report["spectral_tilt_db_per_oct"],
        "band_rms_db": ref_report["band_rms_db"],
        "band_energy_pct": ref_report["band_energy_pct"],
        "third_octave_db": ref_report["third_octave_db"],
    }

    if cache_file is not None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            existing = (
                json.loads(cache_file.read_text(encoding="utf-8"))
                if cache_file.is_file()
                else {}
            )
            if not isinstance(existing, dict):
                existing = {}
            # Cap cache at 32 recent references
            if len(existing) >= 32:
                oldest = next(iter(existing))
                existing.pop(oldest, None)
            existing[cache_key] = compact_ref
            fd, tmp_name = tempfile.mkstemp(
                dir=str(cache_file.parent), prefix=".ref_cache.", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(existing, indent=2))
                os.replace(tmp_name, cache_file)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        except Exception:
            pass

    return compact_ref


def compare_mix_to_reference(
    mix_audio: np.ndarray,
    mix_sr: int,
    reference_wav_path: str | Path,
    *,
    cache_dir: Path | None = None,
    genre: str = "general",
) -> dict[str, Any]:
    """Compare current mix array against a reference WAV on loudness, dynamics, stereo, and loudness-matched tonal balance."""
    mix_rep = analyze_audio_array(mix_audio, mix_sr, genre=genre)
    ref_rep = _load_or_analyze_reference(Path(reference_wav_path), cache_dir=cache_dir, genre=genre)

    mix_lufs = mix_rep["short_term_lufs_median"] if mix_rep["short_term_lufs_median"] is not None else mix_rep["integrated_lufs"]
    ref_lufs = ref_rep["short_term_lufs_median"] if ref_rep["short_term_lufs_median"] is not None else ref_rep["integrated_lufs"]

    delta_lufs = round(mix_lufs - ref_lufs, 2) if (mix_lufs is not None and ref_lufs is not None) else None
    delta_crest = round(mix_rep["crest_factor_db"] - ref_rep["crest_factor_db"], 2)
    delta_plr = (
        round(mix_rep["plr_db"] - ref_rep["plr_db"], 2)
        if (mix_rep["plr_db"] is not None and ref_rep["plr_db"] is not None)
        else None
    )
    delta_stereo = round(mix_rep["stereo_correlation"] - ref_rep["stereo_correlation"], 3)
    delta_tilt = round(mix_rep["spectral_tilt_db_per_oct"] - ref_rep["spectral_tilt_db_per_oct"], 2)

    # Loudness-normalize band spectra by overall RMS so tonal deltas isolate EQ shape from volume
    mix_rms = float(mix_rep["rms_dbfs"])
    ref_rms = float(ref_rep["rms_dbfs"])
    delta_5band_db: dict[str, float] = {}
    for band in ("sub", "bass", "low_mid", "mid", "high"):
        m_rel = float(mix_rep["band_rms_db"][band]) - mix_rms
        r_rel = float(ref_rep["band_rms_db"][band]) - ref_rms
        delta_5band_db[band] = round(m_rel - r_rel, 2)

    delta_third_oct_db: dict[str, float] = {}
    for k, m_val in mix_rep["third_octave_db"].items():
        if k in ref_rep["third_octave_db"]:
            m_rel = float(m_val) - mix_rms
            r_rel = float(ref_rep["third_octave_db"][k]) - ref_rms
            delta_third_oct_db[k] = round(m_rel - r_rel, 2)

    recommendations: list[str] = []
    if mix_rep["silence_detected"]:
        recommendations.append("Captured mix is silent; verify playback routing before matching reference.")
    else:
        if delta_lufs is not None:
            if delta_lufs < -1.5:
                recommendations.append(
                    f"Mix is {abs(delta_lufs):.1f} LU quieter than reference: run `calibrate_master_loudness(target_lufs={ref_lufs:.1f})` or raise `master_chain` loudness."
                )
            elif delta_lufs > 1.5:
                recommendations.append(
                    f"Mix is {delta_lufs:.1f} LU louder than reference: back off `master_chain` loudness to preserve dynamics."
                )
        if delta_5band_db["sub"] > 2.5:
            recommendations.append(
                f"Sub (20-60 Hz) is +{delta_5band_db['sub']:.1f} dB heavier than reference: trim sub track by ~{min(4.0, delta_5band_db['sub'] * 0.7):.1f} dB or high-pass non-sub tracks."
            )
        elif delta_5band_db["sub"] < -2.5:
            recommendations.append(
                f"Sub (20-60 Hz) is {delta_5band_db['sub']:.1f} dB lighter than reference: boost sub-bass track or add low-end warmth."
            )
        if delta_5band_db["low_mid"] > 2.5:
            recommendations.append(
                f"Low-mids (250-800 Hz) are +{delta_5band_db['low_mid']:.1f} dB thicker than reference: raise `low_cut_hz` on chords/pads/reverb or cut ~350 Hz by 2 dB."
            )
        if delta_5band_db["high"] > 2.5:
            recommendations.append(
                f"Highs (4-20 kHz) are +{delta_5band_db['high']:.1f} dB brighter than reference: lower `air`/`presence` or tame hi-hats."
            )
        elif delta_5band_db["high"] < -2.5:
            recommendations.append(
                f"Highs (4-20 kHz) are {delta_5band_db['high']:.1f} dB darker than reference: lift `master_chain` `air` (+1.5 dB) or add subtle `ott_polish` on leads/chords."
            )
        if delta_stereo > 0.25:
            recommendations.append(
                f"Mix is narrower than reference (corr delta +{delta_stereo:.2f}): widen pads/chords (`stereo_width=120..140`) or add stereo reverb/chorus."
            )
        elif delta_stereo < -0.25:
            recommendations.append(
                f"Mix is wider/less correlated than reference (corr delta {delta_stereo:.2f}): center bass/drums (`stereo_width=0..95`) and pull back pad width."
            )
        if not recommendations:
            recommendations.append("Mix tonal balance, loudness, and stereo image closely match the reference track.")

    return {
        "reference": {
            "path": ref_rep["path"],
            "lufs": ref_lufs,
            "crest_factor_db": ref_rep["crest_factor_db"],
            "stereo_correlation": ref_rep["stereo_correlation"],
            "spectral_tilt_db_per_oct": ref_rep["spectral_tilt_db_per_oct"],
        },
        "mix": {
            "lufs": mix_lufs,
            "true_peak_dbtp": mix_rep["true_peak_dbtp"],
            "crest_factor_db": mix_rep["crest_factor_db"],
            "stereo_correlation": mix_rep["stereo_correlation"],
            "low_end_stereo_correlation": mix_rep["low_end_stereo_correlation"],
            "spectral_tilt_db_per_oct": mix_rep["spectral_tilt_db_per_oct"],
        },
        "deltas": {
            "lufs": delta_lufs,
            "crest_factor_db": delta_crest,
            "plr_db": delta_plr,
            "stereo_correlation": delta_stereo,
            "spectral_tilt_db_per_oct": delta_tilt,
            "five_band_rel_db": delta_5band_db,
            "third_octave_rel_db": delta_third_oct_db,
        },
        "recommendations": recommendations,
        "within_tolerance": (
            not mix_rep["silence_detected"]
            and (delta_lufs is None or abs(delta_lufs) <= 2.0)
            and all(abs(v) <= 3.0 for v in delta_5band_db.values())
        ),
    }
