"""Fast acoustic mix analyzer (LUFS, 4x True Peak, 5-band energy, crest factor, stereo phase, genre coaching)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyloudnorm as pyln
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt, stft, welch

from ableton_agent.genres.registry import GenreSpec, get_genre_registry


@dataclass(frozen=True)
class GenreTarget:
    name: str
    lufs_min: float
    lufs_max: float
    true_peak_max: float
    crest_min: float
    sub_max_pct: float
    bass_min_pct: float
    bass_max_pct: float
    low_mid_max_pct: float
    high_min_pct: float
    high_max_pct: float


def _spec_to_genre_target(spec: GenreSpec) -> GenreTarget:
    t = spec.acoustic_targets
    return GenreTarget(
        name=spec.name,
        lufs_min=t.lufs_min,
        lufs_max=t.lufs_max,
        true_peak_max=t.true_peak_max,
        crest_min=t.crest_min,
        sub_max_pct=t.sub_max_pct,
        bass_min_pct=t.bass_min_pct,
        bass_max_pct=t.bass_max_pct,
        low_mid_max_pct=t.low_mid_max_pct,
        high_min_pct=t.high_min_pct,
        high_max_pct=t.high_max_pct,
    )


def _load_initial_targets() -> tuple[dict[str, GenreTarget], dict[str, str]]:
    reg = get_genre_registry()
    targets = {k: _spec_to_genre_target(spec) for k, spec in reg.genres.items()}
    return targets, dict(reg.aliases)


GENRE_TARGETS, GENRE_ALIASES = _load_initial_targets()


def resolve_genre_target(genre: str) -> tuple[str, GenreTarget]:
    """Normalize genre keys/aliases against the live YAML registry (supports user custom genres)."""
    reg = get_genre_registry()
    canon = reg.resolve_key(genre)
    spec = reg.genres[canon]
    return canon, _spec_to_genre_target(spec)

BAND_DEFS: tuple[tuple[str, float, float], ...] = (
    ("sub", 20.0, 60.0),
    ("bass", 60.0, 250.0),
    ("low_mid", 250.0, 800.0),
    ("mid", 800.0, 4000.0),
    ("high", 4000.0, 20000.0),
)

# Standard 29 ISO 1/3-octave center frequencies (25 Hz .. 16 kHz)
ISO_THIRD_OCTAVE_CENTERS: tuple[float, ...] = (
    25.0, 31.5, 40.0, 50.0, 63.0, 80.0, 100.0, 125.0, 160.0, 200.0,
    250.0, 315.0, 400.0, 500.0, 630.0, 800.0, 1000.0, 1250.0, 1600.0, 2000.0,
    2500.0, 3150.0, 4000.0, 5000.0, 6300.0, 8000.0, 10000.0, 12500.0, 16000.0,
)
_THIRD_OCTAVE_HALF_FACTOR = 2.0 ** (1.0 / 6.0)


def _format_freq_label(freq_hz: float) -> str:
    if freq_hz >= 1000.0:
        khz = freq_hz / 1000.0
        return f"{khz:g}k"
    return f"{freq_hz:g}"


def compute_third_octave_spectrum(
    mono: np.ndarray,
    sample_rate: int,
) -> tuple[dict[str, float], float]:
    """Compute 29-band ISO 1/3-octave RMS levels (dBFS) and spectral tilt (dB/octave over 63 Hz..12.5 kHz)."""
    if len(mono) < 256 or sample_rate <= 0:
        return ({_format_freq_label(fc): -100.0 for fc in ISO_THIRD_OCTAVE_CENTERS}, 0.0)

    target_nperseg = 32768 if sample_rate >= 88200 else (16384 if sample_rate >= 44100 else 8192)
    nperseg = min(len(mono), target_nperseg)
    freqs, psd = welch(mono, fs=sample_rate, window="hann", nperseg=nperseg, scaling="spectrum")

    levels_db: dict[str, float] = {}
    tilt_x: list[float] = []
    tilt_y: list[float] = []
    for fc in ISO_THIRD_OCTAVE_CENTERS:
        f_lo = fc / _THIRD_OCTAVE_HALF_FACTOR
        f_hi = fc * _THIRD_OCTAVE_HALF_FACTOR
        mask = (freqs >= f_lo) & (freqs < f_hi)
        if np.any(mask):
            band_pow = float(np.sum(psd[mask]))
            db = _to_dbfs(math.sqrt(max(0.0, band_pow)))
        else:
            db = -100.0
        levels_db[_format_freq_label(fc)] = db
        if 63.0 <= fc <= 12500.0 and db > -85.0:
            tilt_x.append(math.log2(fc))
            tilt_y.append(db)

    if len(tilt_x) >= 3:
        slope = float(np.polyfit(np.array(tilt_x), np.array(tilt_y), 1)[0])
        spectral_tilt = round(slope, 2) if math.isfinite(slope) else 0.0
    else:
        spectral_tilt = 0.0
    return levels_db, spectral_tilt


def _compute_low_end_stereo_correlation(
    left: np.ndarray,
    right: np.ndarray,
    sample_rate: int,
    cutoff_hz: float = 120.0,
) -> float:
    """Measure L/R phase correlation strictly below `cutoff_hz` (catches wide sub/bass phase cancellation)."""
    if len(left) < 128 or sample_rate <= 0:
        return 1.0
    nyq = sample_rate * 0.5
    norm_cut = min(0.95, max(10.0, cutoff_hz) / nyq)
    sos = butter(4, norm_cut, btype="lowpass", output="sos")
    try:
        l_lo = sosfiltfilt(sos, left)
        r_lo = sosfiltfilt(sos, right)
    except ValueError:
        return 1.0
    rms_lo = math.sqrt(0.5 * (float(np.mean(l_lo * l_lo)) + float(np.mean(r_lo * r_lo))))
    if _to_dbfs(rms_lo) < -55.0:
        return 1.0
    l_std = float(np.std(l_lo))
    r_std = float(np.std(r_lo))
    if l_std <= 1e-9 or r_std <= 1e-9:
        return 1.0
    corr = float(np.corrcoef(l_lo, r_lo)[0, 1])
    return round(corr if math.isfinite(corr) else 1.0, 3)


def _to_dbfs(linear: float) -> float:
    if linear <= 1e-10:
        return -100.0
    return round(20.0 * math.log10(linear), 2)


def _load_wav_float64(wav_path: Path) -> tuple[int, np.ndarray]:
    sr, data = wavfile.read(str(wav_path))
    if data.dtype == np.uint8:
        audio = (data.astype(np.float64) - 128.0) / 128.0
    elif np.issubdtype(data.dtype, np.integer):
        info = np.iinfo(data.dtype)
        scale = float(max(abs(info.min), info.max))
        audio = data.astype(np.float64) / scale
    else:
        audio = data.astype(np.float64)
    if audio.ndim == 1:
        audio = np.stack([audio, audio], axis=1)
    elif audio.shape[1] > 2:
        audio = audio[:, :2]
    return int(sr), audio


def _band_energy_profile(mono: np.ndarray, sample_rate: int) -> tuple[dict[str, float], dict[str, float]]:
    nyq = sample_rate * 0.5
    band_power: dict[str, float] = {}
    band_db: dict[str, float] = {}

    if len(mono) < 64:
        return (
            {name: 0.0 for name, _, _ in BAND_DEFS},
            {name: -100.0 for name, _, _ in BAND_DEFS},
        )

    for name, f_lo, f_hi in BAND_DEFS:
        lo = max(10.0, f_lo) / nyq
        hi = min(nyq * 0.96, f_hi) / nyq
        if lo >= hi or hi >= 1.0:
            band_power[name] = 0.0
            band_db[name] = -100.0
            continue
        sos = butter(4, [lo, hi], btype="bandpass", output="sos")
        try:
            filtered = sosfiltfilt(sos, mono)
        except ValueError:
            filtered = mono
        rms = float(np.sqrt(np.mean(filtered * filtered)))
        band_power[name] = rms * rms
        band_db[name] = _to_dbfs(rms)

    total_power = sum(band_power.values())
    if total_power <= 1e-15:
        pct = {name: 0.0 for name, _, _ in BAND_DEFS}
    else:
        pct = {name: round(100.0 * p / total_power, 1) for name, p in band_power.items()}
    return pct, band_db


def analyze_audio_array(
    audio: np.ndarray,
    sample_rate: int,
    *,
    genre: str = "lofi_hiphop",
) -> dict[str, Any]:
    """Analyze stereo float audio array [-1..1] and produce compact mixing diagnostics."""
    if audio.ndim == 1:
        stereo = np.stack([audio, audio], axis=1).astype(np.float64)
    else:
        stereo = audio[:, :2].astype(np.float64)

    n_samples = stereo.shape[0]
    duration_sec = n_samples / float(sample_rate) if sample_rate > 0 else 0.0

    # Trim brief pre-playback silence (< -65 dBFS, up to 0.5s) so WASAPI startup cushion never skews LUFS/RMS
    if n_samples > 0 and sample_rate > 0:
        max_trim = min(int(0.5 * sample_rate), max(0, n_samples - int(0.45 * sample_rate)))
        if max_trim > 0:
            amp = np.max(np.abs(stereo[:max_trim]), axis=1)
            active_idx = np.flatnonzero(amp >= 5.6e-4)  # ~ -65 dBFS
            if active_idx.size > 0 and int(active_idx[0]) > 0:
                stereo = stereo[int(active_idx[0]) :]
                n_samples = stereo.shape[0]
                duration_sec = n_samples / float(sample_rate)

    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])

    rms_linear = float(np.sqrt(np.mean(stereo * stereo))) if n_samples else 0.0
    rms_dbfs = _to_dbfs(rms_linear)
    sample_peak = float(np.max(np.abs(stereo))) if n_samples else 0.0
    sample_peak_dbfs = _to_dbfs(sample_peak)
    silence_detected = rms_dbfs < -60.0 or sample_peak < 1e-4

    # 4x oversampled True Peak estimation (ITU-R BS.1770)
    upsampled: np.ndarray | None = None
    if n_samples >= 16 and not silence_detected:
        upsampled = resample_poly(stereo, 4, 1, axis=0)
        true_peak_linear = float(np.max(np.abs(upsampled)))
        true_peak_dbtp = _to_dbfs(true_peak_linear)
    else:
        true_peak_dbtp = sample_peak_dbfs

    # Integrated & short-term LUFS + PSR (Peak-to-Short-Term-Loudness Ratio)
    integrated_lufs: float | None = None
    short_term_lufs_max: float | None = None
    short_term_lufs_median: float | None = None
    psr_min_db: float | None = None
    loudness_measurement_scope = "integrated" if duration_sec >= 15.0 else "excerpt_short_term"
    if not silence_detected and duration_sec >= 0.45:
        meter = pyln.Meter(sample_rate)
        try:
            lufs_val = float(meter.integrated_loudness(stereo))
            if math.isfinite(lufs_val):
                integrated_lufs = round(lufs_val, 2)
        except Exception:
            integrated_lufs = None

        win = int(3.0 * sample_rate)
        hop = max(1, int(0.5 * sample_rate))
        if n_samples >= win:
            st_vals = []
            psr_vals = []
            for start in range(0, n_samples - win + 1, hop):
                seg = stereo[start : start + win]
                try:
                    v = float(meter.integrated_loudness(seg))
                    if math.isfinite(v):
                        st_vals.append(v)
                        if upsampled is not None:
                            seg_up = upsampled[start * 4 : (start + win) * 4]
                            seg_pk_db = (
                                _to_dbfs(float(np.max(np.abs(seg_up))))
                                if seg_up.size
                                else _to_dbfs(float(np.max(np.abs(seg))))
                            )
                        else:
                            seg_pk_db = _to_dbfs(float(np.max(np.abs(seg))))
                        psr_vals.append(seg_pk_db - v)
                except Exception:
                    continue
            if st_vals:
                short_term_lufs_max = round(max(st_vals), 2)
                short_term_lufs_median = round(float(np.median(st_vals)), 2)
            if psr_vals:
                psr_min_db = round(min(psr_vals), 2)
        if short_term_lufs_median is None and integrated_lufs is not None:
            short_term_lufs_median = integrated_lufs

    crest_factor_db = round(true_peak_dbtp - rms_dbfs, 2) if not silence_detected else 0.0
    plr_db = (
        round(true_peak_dbtp - integrated_lufs, 2)
        if (not silence_detected and integrated_lufs is not None)
        else None
    )

    # Stereo phase correlation & mono compatibility
    left = stereo[:, 0]
    right = stereo[:, 1]
    l_std = float(np.std(left))
    r_std = float(np.std(right))
    if l_std > 1e-9 and r_std > 1e-9:
        corr = float(np.corrcoef(left, right)[0, 1])
        stereo_correlation = round(corr if math.isfinite(corr) else 0.0, 3)
    else:
        stereo_correlation = 1.0 if not silence_detected else 0.0

    mono_rms = float(np.sqrt(np.mean(mono * mono))) if n_samples else 0.0
    mono_loss_db = round(rms_dbfs - _to_dbfs(mono_rms), 2) if not silence_detected else 0.0
    low_end_stereo_correlation = (
        _compute_low_end_stereo_correlation(left, right, sample_rate, cutoff_hz=120.0)
        if not silence_detected
        else 1.0
    )

    band_pct, band_db = _band_energy_profile(mono, sample_rate)
    third_octave_db, spectral_tilt_db_per_oct = (
        compute_third_octave_spectrum(mono, sample_rate)
        if not silence_detected
        else ({_format_freq_label(fc): -100.0 for fc in ISO_THIRD_OCTAVE_CENTERS}, 0.0)
    )

    # Genre-aware diagnostics
    genre_key, target = resolve_genre_target(genre)
    warnings: list[str] = []
    suggestions: list[str] = []

    if silence_detected:
        warnings.append("SILENCE_DETECTED: Captured audio is silent (< -60 dBFS).")
        suggestions.append(
            "Check that Live 12 is outputting to the Windows default playback device, "
            "tracks are not muted, and Arrangement clips exist in the requested bar range."
        )
    else:
        if true_peak_dbtp > target.true_peak_max:
            warnings.append(
                f"CLIPPING_RISK: True Peak is {true_peak_dbtp} dBTP (limit <= {target.true_peak_max} dBTP)."
            )
            suggestions.append(
                "Apply or tighten `master_chain` with `ceiling_db=-1.0` and lower track volumes by 2-3 dB."
            )
        if integrated_lufs is not None:
            if integrated_lufs < target.lufs_min:
                warnings.append(
                    f"TOO_QUIET: Integrated loudness {integrated_lufs} LUFS is below {target.name} target ({target.lufs_min}..{target.lufs_max} LUFS)."
                )
                suggestions.append(
                    "Increase `master_chain` `loudness` slightly or bring core tracks (Drums/Bass/Keys) up while keeping True Peak <= -1.0 dBTP."
                )
            elif integrated_lufs > target.lufs_max:
                warnings.append(
                    f"OVER_COMPRESSED_LOUD: Integrated loudness {integrated_lufs} LUFS exceeds {target.name} target ({target.lufs_min}..{target.lufs_max} LUFS)."
                )
                suggestions.append(
                    "Back off `master_chain` `loudness` and `glue` so drums and chords retain breathing room."
                )
        if crest_factor_db < target.crest_min:
            warnings.append(
                f"LOW_DYNAMICS: Crest factor {crest_factor_db} dB is tight (recommended >= {target.crest_min} dB)."
            )
            suggestions.append("Reduce compression `punch`/`glue` or Master Limiter push to restore transient dynamics.")
        if stereo_correlation < 0.0:
            warnings.append(
                f"PHASE_ISSUE: Negative stereo correlation ({stereo_correlation}) causes cancellation in mono."
            )
            suggestions.append("Narrow `stereo_width` (<= 110%) on wide pads/keys and keep Bass/Kick centered.")
        elif stereo_correlation < 0.2:
            warnings.append(
                f"LOW_STEREO_CORRELATION: Stereo correlation ({stereo_correlation}) is below release threshold (> 0.2)."
            )
            suggestions.append(
                "Keep Bass/Kick centered (`stereo_width=0..95`) and trim excessive widening on chords/pads/reverb."
            )
        if low_end_stereo_correlation < 0.5 and stereo_correlation >= 0.0:
            warnings.append(
                f"LOW_END_PHASE_ISSUE: Sub/Bass (<120 Hz) stereo correlation is {low_end_stereo_correlation} (< 0.5)."
            )
            suggestions.append(
                "Mono the low end: set `stereo_width=0` on Sub/Bass or enable Bass Mono on Master Utility."
            )
        if band_pct["low_mid"] > target.low_mid_max_pct:
            warnings.append(
                f"MUDDY_LOW_MIDS: 250-800 Hz energy is {band_pct['low_mid']}% (target <= {target.low_mid_max_pct}%)."
            )
            suggestions.append(
                "Raise `low_cut_hz` to 140-200 Hz on chords/pads/melody via `apply_semantic_chain` to clear low-mid mud."
            )
        if band_pct["sub"] > target.sub_max_pct:
            warnings.append(
                f"EXCESS_SUB: 20-60 Hz energy is {band_pct['sub']}% (target <= {target.sub_max_pct}%)."
            )
            suggestions.append("High-pass non-bass tracks above 100 Hz and trim sub-bass track volume by 1.5-3 dB.")
        if band_pct["bass"] > target.bass_max_pct:
            warnings.append(
                f"BOOMY_BASS: 60-250 Hz energy is {band_pct['bass']}% (target <= {target.bass_max_pct}% for {target.name})."
            )
            suggestions.append("Trim Bass/Kick mid-bass (100-180 Hz) or lower Bass fader by 1.5-2.5 dB.")
        elif (
            band_pct["bass"] < target.bass_min_pct
            and (band_pct["sub"] + band_pct["bass"]) < target.bass_min_pct
        ):
            warnings.append(
                f"THIN_BASS: 60-250 Hz energy is {band_pct['bass']}% (target >= {target.bass_min_pct}% for {target.name})."
            )
            suggestions.append("Add `warmth` on Bass/Kick `channel_strip` or boost Bass/Kick track by 1.5-3 dB.")
        if band_pct["high"] > target.high_max_pct:
            warnings.append(
                f"HARSH_HIGHS: 4-20 kHz energy is {band_pct['high']}% (target <= {target.high_max_pct}% for {target.name})."
            )
            suggestions.append("Tame `presence`/`air` or lower hi-hat volume by 2-3 dB for warmer tone.")
        elif band_pct["high"] < target.high_min_pct:
            warnings.append(
                f"DULL_MIX: 4-20 kHz energy is only {band_pct['high']}% (target >= {target.high_min_pct}%)."
            )
            if genre_key in ("future_bass", "dubstep", "liquid_dnb"):
                suggestions.append(
                    "Apply `ott_polish` (`amount=30..55`) on Leads/Supersaw chords or add +1 to +2 dB `air` on `master_chain`."
                )
            else:
                suggestions.append("Add subtle +1 to +2 dB `air` on `master_chain` or raise hi-hat/percussion presence.")

    report: dict[str, Any] = {
        "genre_key": genre_key,
        "genre_profile": target.name,
        "duration_sec": round(duration_sec, 2),
        "sample_rate": sample_rate,
        "silence_detected": silence_detected,
        "clipping_risk": true_peak_dbtp > target.true_peak_max,
        "loudness_measurement_scope": loudness_measurement_scope,
        "integrated_lufs": integrated_lufs,
        "short_term_lufs_median": short_term_lufs_median,
        "short_term_lufs_max": short_term_lufs_max,
        "true_peak_dbtp": true_peak_dbtp,
        "sample_peak_dbfs": sample_peak_dbfs,
        "rms_dbfs": rms_dbfs,
        "crest_factor_db": crest_factor_db,
        "plr_db": plr_db,
        "psr_min_db": psr_min_db,
        "stereo_correlation": stereo_correlation,
        "low_end_stereo_correlation": low_end_stereo_correlation,
        "mono_compatibility_loss_db": mono_loss_db,
        "band_energy_pct": band_pct,
        "band_rms_db": band_db,
        "third_octave_db": third_octave_db,
        "spectral_tilt_db_per_oct": spectral_tilt_db_per_oct,
        "warnings": warnings,
        "suggestions": suggestions,
        "mix_ready": (not silence_detected) and len(warnings) == 0,
    }
    if loudness_measurement_scope == "excerpt_short_term":
        report["loudness_note"] = (
            "Short excerpt (<15s): `integrated_lufs` / `short_term_lufs_median` reflect section loudness; "
            "verify multiple sections or full arrangement before final release."
        )
    return report


def analyze_wav_file(wav_path: Path, *, genre: str = "lofi_hiphop") -> dict[str, Any]:
    sr, audio = _load_wav_float64(Path(wav_path))
    report = analyze_audio_array(audio, sr, genre=genre)
    report["wav_path"] = str(wav_path)
    return report


def compute_energy_metrics(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Compute section energy descriptors: loudness, crest, onset density (Hz), and spectral centroid (Hz)."""
    stereo = (
        np.stack([audio, audio], axis=1).astype(np.float64)
        if audio.ndim == 1
        else audio[:, :2].astype(np.float64)
    )
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    rep = analyze_audio_array(stereo, sample_rate, genre="general")
    if rep["silence_detected"] or len(mono) < 512 or sample_rate <= 0:
        return {
            "silence_detected": True,
            "lufs": None,
            "rms_dbfs": -100.0,
            "crest_factor_db": 0.0,
            "onset_density_hz": 0.0,
            "spectral_centroid_hz": 0.0,
        }

    nperseg = min(1024, len(mono))
    noverlap = nperseg // 2
    freqs, times, zxx = stft(mono, fs=sample_rate, nperseg=nperseg, noverlap=noverlap)
    mag = np.abs(zxx)
    power = mag * mag

    # Spectral centroid (power-weighted mean frequency)
    total_pow = float(np.sum(power))
    if total_pow > 1e-12:
        centroid = float(np.sum(freqs[:, None] * power) / total_pow)
    else:
        centroid = 0.0

    # Half-wave rectified spectral flux onset rate (peaks per second)
    onset_density_hz = 0.0
    if mag.shape[1] >= 4:
        diff = np.maximum(0.0, np.diff(mag, axis=1))
        flux = np.sum(diff, axis=0)
        med = float(np.median(flux))
        std = float(np.std(flux))
        thresh = med + max(1.5 * std, 1e-6)
        peaks = 0
        for i in range(1, len(flux) - 1):
            if flux[i] > thresh and flux[i] >= flux[i - 1] and flux[i] > flux[i + 1]:
                peaks += 1
        dur_s = max(0.25, len(mono) / float(sample_rate))
        onset_density_hz = round(peaks / dur_s, 2)

    lufs = rep["short_term_lufs_median"] if rep["short_term_lufs_median"] is not None else rep["integrated_lufs"]
    return {
        "silence_detected": False,
        "lufs": lufs,
        "rms_dbfs": rep["rms_dbfs"],
        "crest_factor_db": rep["crest_factor_db"],
        "onset_density_hz": onset_density_hz,
        "spectral_centroid_hz": round(centroid, 1),
    }


def _classify_section_role(name: str) -> str:
    low = name.strip().lower()
    if any(tok in low for tok in ("drop", "hook", "chorus", "peak", "climax")):
        return "drop"
    if any(tok in low for tok in ("build", "pre-drop", "riser")):
        return "build"
    if any(tok in low for tok in ("break", "bridge")):
        return "breakdown"
    if "intro" in low:
        return "intro"
    if "outro" in low:
        return "outro"
    if "verse" in low:
        return "verse"
    return "section"


def evaluate_arrangement_energy_arc(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate macro energy contrast across arrangement sections (Drop impact, Breakdown relief, overall arc)."""
    warnings: list[str] = []
    suggestions: list[str] = []
    enriched: list[dict[str, Any]] = []

    for sec in sections:
        item = dict(sec)
        item["role"] = _classify_section_role(str(sec.get("name", "")))
        enriched.append(item)

    valid_lufs = [float(s["lufs"]) for s in enriched if s.get("lufs") is not None and not s.get("silence_detected")]
    dynamic_range_lu = round(max(valid_lufs) - min(valid_lufs), 2) if len(valid_lufs) >= 2 else 0.0

    for idx in range(1, len(enriched)):
        prev = enriched[idx - 1]
        curr = enriched[idx]
        if prev.get("lufs") is None or curr.get("lufs") is None:
            continue
        delta_lu = round(float(curr["lufs"]) - float(prev["lufs"]), 2)
        curr["delta_lufs_from_prev"] = delta_lu

        if curr["role"] == "drop" and prev["role"] in ("build", "verse", "intro", "breakdown"):
            if delta_lu < 2.0:
                warnings.append(
                    f"FLAT_DROP_CONTRAST: '{curr['name']}' is only {delta_lu:+.1f} LU vs '{prev['name']}' (target >= +2.5 LU)."
                )
                suggestions.append(
                    f"Create contrast before '{curr['name']}': high-pass/trim '{prev['name']}' by 2-3 dB, add a pre-drop gap, or widen Drop layers."
                )
        elif curr["role"] == "breakdown" and prev["role"] == "drop":
            if delta_lu > -1.8:
                warnings.append(
                    f"NO_BREAKDOWN_RELIEF: '{curr['name']}' only drops {delta_lu:+.1f} LU from '{prev['name']}' (target <= -2.0 LU)."
                )
                suggestions.append(
                    f"Strip kick/sub in '{curr['name']}' and low-pass chords to give the listener emotional breathing room before the next build."
                )

    if len(valid_lufs) >= 3 and dynamic_range_lu < 2.5:
        warnings.append(
            f"FLAT_OVERALL_ARC: Entire arrangement spans only {dynamic_range_lu:.1f} LU across {len(valid_lufs)} sections."
        )
        suggestions.append("Automate filter sweeps, mute drums in Intro/Breakdown, and reserve full layering for Drops/Hooks.")

    return {
        "section_count": len(enriched),
        "dynamic_range_lu": dynamic_range_lu,
        "sections": enriched,
        "warnings": warnings,
        "suggestions": suggestions,
        "arc_healthy": len(warnings) == 0 and len(valid_lufs) > 0,
    }
