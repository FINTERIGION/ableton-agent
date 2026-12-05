"""Per-stem spectral profiling and pairwise frequency masking conflict detector."""

from __future__ import annotations

from typing import Any

import numpy as np

from ableton_agent.audio.analyzer import (
    ISO_THIRD_OCTAVE_CENTERS,
    _format_freq_label,
    analyze_audio_array,
    compute_third_octave_spectrum,
)


def _recommend_fix(stem_a: str, stem_b: str, low_hz: float, high_hz: float) -> str:
    if high_hz <= 140.0:
        return (
            f"Low-end collision ({low_hz:g}-{high_hz:g} Hz) between '{stem_a}' and '{stem_b}': "
            f"apply `sidechain_duck` (or `pump_duck`) on bass/chords triggered by kick, or high-pass non-sub track above {int(high_hz)} Hz."
        )
    if high_hz <= 800.0:
        return (
            f"Low-mid buildup ({low_hz:g}-{high_hz:g} Hz) between '{stem_a}' and '{stem_b}': "
            f"raise `low_cut_hz` or make a complementary -2 to -3 dB EQ Eight bell cut around {int((low_hz + high_hz) / 2)} Hz on the secondary track."
        )
    if high_hz <= 4000.0:
        return (
            f"Midrange presence clash ({low_hz:g}-{high_hz:g} Hz) between '{stem_a}' and '{stem_b}': "
            f"carve -2 dB at {int((low_hz + high_hz) / 2)} Hz on the background layer or separate them with gentle L/R panning."
        )
    return (
        f"High-frequency competition ({low_hz:g}-{high_hz:g} Hz) between '{stem_a}' and '{stem_b}': "
        "tame `presence`/high shelf on the supporting layer so transients/leads stay crisp."
    )


def analyze_stem_masking(
    stems: dict[str, tuple[int, np.ndarray]],
    *,
    genre: str = "general",
    min_overlap_pct: float = 45.0,
) -> dict[str, Any]:
    """Compute per-stem acoustic summaries and rank pairwise 1/3-octave frequency masking conflicts."""
    stem_reports: dict[str, dict[str, Any]] = {}
    stem_spectra: dict[str, dict[str, float]] = {}
    stem_peaks: dict[str, float] = {}

    for name, (sr, audio) in stems.items():
        stereo = np.stack([audio, audio], axis=1).astype(np.float64) if audio.ndim == 1 else audio[:, :2].astype(np.float64)
        mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
        rep = analyze_audio_array(stereo, sr, genre=genre)
        spec, tilt = compute_third_octave_spectrum(mono, sr)
        stem_spectra[name] = spec
        peak_band_db = max(spec.values()) if spec else -100.0
        stem_peaks[name] = peak_band_db
        dom_band = max(rep["band_energy_pct"], key=lambda k: rep["band_energy_pct"][k]) if not rep["silence_detected"] else "silent"
        stem_reports[name] = {
            "silence_detected": rep["silence_detected"],
            "lufs": rep["short_term_lufs_median"] if rep["short_term_lufs_median"] is not None else rep["integrated_lufs"],
            "rms_dbfs": rep["rms_dbfs"],
            "true_peak_dbtp": rep["true_peak_dbtp"],
            "stereo_correlation": rep["stereo_correlation"],
            "low_end_stereo_correlation": rep["low_end_stereo_correlation"],
            "spectral_tilt_db_per_oct": tilt,
            "dominant_band": dom_band,
            "band_energy_pct": rep["band_energy_pct"],
        }

    names = list(stems.keys())
    conflicts: list[dict[str, Any]] = []
    labels = [_format_freq_label(fc) for fc in ISO_THIRD_OCTAVE_CENTERS]

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            na, nb = names[i], names[j]
            if stem_reports[na]["silence_detected"] or stem_reports[nb]["silence_detected"]:
                continue
            sa, sb = stem_spectra[na], stem_spectra[nb]
            pa, pb = stem_peaks[na], stem_peaks[nb]

            # Find clashing 1/3-octave bands where both stems carry meaningful energy within 9 dB of each other
            clashing_indices: list[tuple[int, float, float]] = []
            for idx, (_fc, lbl) in enumerate(zip(ISO_THIRD_OCTAVE_CENTERS, labels, strict=False)):
                da, db = sa[lbl], sb[lbl]
                if da < max(pa - 22.0, -56.0) or db < max(pb - 22.0, -56.0):
                    continue
                diff = abs(da - db)
                if diff > 9.0:
                    continue
                overlap_pct = 100.0 * (10.0 ** (-diff / 20.0))
                if overlap_pct >= min_overlap_pct:
                    # Severity weights louder absolute energy higher
                    avg_db = 0.5 * (da + db)
                    energy_weight = max(0.05, min(1.0, (avg_db + 55.0) / 45.0))
                    clashing_indices.append((idx, overlap_pct, overlap_pct * energy_weight))

            if not clashing_indices:
                continue

            # Group contiguous 1/3-octave indices into readable conflict zones
            zones: list[list[tuple[int, float, float]]] = [[clashing_indices[0]]]
            for item in clashing_indices[1:]:
                if item[0] <= zones[-1][-1][0] + 1:
                    zones[-1].append(item)
                else:
                    zones.append([item])

            for z in zones:
                low_hz = ISO_THIRD_OCTAVE_CENTERS[z[0][0]]
                high_hz = ISO_THIRD_OCTAVE_CENTERS[z[-1][0]]
                max_overlap = round(max(x[1] for x in z), 1)
                severity = round(max(x[2] for x in z), 1)
                conflicts.append(
                    {
                        "pair": [na, nb],
                        "freq_range_hz": [low_hz, high_hz],
                        "bands": [labels[x[0]] for x in z],
                        "overlap_pct": max_overlap,
                        "severity": severity,
                        "recommendation": _recommend_fix(na, nb, low_hz, high_hz),
                    }
                )

    conflicts.sort(key=lambda c: (c["severity"], c["overlap_pct"]), reverse=True)
    return {
        "stem_count": len(names),
        "stems": stem_reports,
        "masking_conflicts": conflicts[:12],
        "conflict_count": len(conflicts),
        "clean_separation": len(conflicts) == 0,
    }
