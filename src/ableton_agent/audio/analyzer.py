"""Fast acoustic mix analyzer (LUFS, 4x True Peak, 5-band energy, crest factor, stereo phase, genre coaching)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyloudnorm as pyln
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt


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


GENRE_TARGETS: dict[str, GenreTarget] = {
    "lofi_hiphop": GenreTarget(
        name="Lo-fi Hip-Hop / Chillhop",
        lufs_min=-15.0,
        lufs_max=-10.5,
        true_peak_max=-1.0,
        crest_min=7.0,
        sub_max_pct=24.0,
        bass_min_pct=18.0,
        bass_max_pct=48.0,
        low_mid_max_pct=34.0,
        high_min_pct=2.0,
        high_max_pct=18.0,
    ),
    "synthwave": GenreTarget(
        name="Synthwave",
        lufs_min=-13.0,
        lufs_max=-8.5,
        true_peak_max=-1.0,
        crest_min=6.0,
        sub_max_pct=25.0,
        bass_min_pct=20.0,
        bass_max_pct=45.0,
        low_mid_max_pct=30.0,
        high_min_pct=6.0,
        high_max_pct=26.0,
    ),
    "deep_house": GenreTarget(
        name="Deep House / Techno",
        lufs_min=-12.0,
        lufs_max=-7.5,
        true_peak_max=-1.0,
        crest_min=5.5,
        sub_max_pct=30.0,
        bass_min_pct=22.0,
        bass_max_pct=48.0,
        low_mid_max_pct=28.0,
        high_min_pct=5.0,
        high_max_pct=24.0,
    ),
    "ambient": GenreTarget(
        name="Ambient / Score",
        lufs_min=-20.0,
        lufs_max=-13.0,
        true_peak_max=-1.0,
        crest_min=9.0,
        sub_max_pct=25.0,
        bass_min_pct=12.0,
        bass_max_pct=42.0,
        low_mid_max_pct=36.0,
        high_min_pct=2.0,
        high_max_pct=22.0,
    ),
    "chillstep": GenreTarget(
        name="Chillstep",
        lufs_min=-13.5,
        lufs_max=-9.5,
        true_peak_max=-1.0,
        crest_min=7.0,
        sub_max_pct=34.0,
        bass_min_pct=20.0,
        bass_max_pct=48.0,
        low_mid_max_pct=30.0,
        high_min_pct=4.0,
        high_max_pct=20.0,
    ),
    "melodic_techno": GenreTarget(
        name="Melodic Techno",
        lufs_min=-11.0,
        lufs_max=-6.5,
        true_peak_max=-1.0,
        crest_min=5.0,
        sub_max_pct=34.0,
        bass_min_pct=22.0,
        bass_max_pct=50.0,
        low_mid_max_pct=26.0,
        high_min_pct=6.0,
        high_max_pct=25.0,
    ),
    "uk_garage": GenreTarget(
        name="UK Garage (2-Step)",
        lufs_min=-11.5,
        lufs_max=-7.5,
        true_peak_max=-1.0,
        crest_min=6.0,
        sub_max_pct=32.0,
        bass_min_pct=22.0,
        bass_max_pct=48.0,
        low_mid_max_pct=28.0,
        high_min_pct=6.0,
        high_max_pct=26.0,
    ),
    "liquid_dnb": GenreTarget(
        name="Liquid Drum & Bass",
        lufs_min=-10.5,
        lufs_max=-6.5,
        true_peak_max=-1.0,
        crest_min=5.5,
        sub_max_pct=34.0,
        bass_min_pct=18.0,
        bass_max_pct=45.0,
        low_mid_max_pct=26.0,
        high_min_pct=8.0,
        high_max_pct=30.0,
    ),
    "future_bass": GenreTarget(
        name="Future Bass",
        lufs_min=-10.5,
        lufs_max=-6.0,
        true_peak_max=-1.0,
        crest_min=5.0,
        sub_max_pct=32.0,
        bass_min_pct=18.0,
        bass_max_pct=45.0,
        low_mid_max_pct=28.0,
        high_min_pct=8.0,
        high_max_pct=30.0,
    ),
    "dubstep": GenreTarget(
        name="Dubstep / Melodic Dubstep",
        lufs_min=-9.5,
        lufs_max=-5.5,
        true_peak_max=-1.0,
        crest_min=4.5,
        sub_max_pct=36.0,
        bass_min_pct=20.0,
        bass_max_pct=48.0,
        low_mid_max_pct=26.0,
        high_min_pct=8.0,
        high_max_pct=32.0,
    ),
    "general": GenreTarget(
        name="General Streaming",
        lufs_min=-15.0,
        lufs_max=-9.0,
        true_peak_max=-1.0,
        crest_min=6.0,
        sub_max_pct=28.0,
        bass_min_pct=16.0,
        bass_max_pct=48.0,
        low_mid_max_pct=34.0,
        high_min_pct=3.0,
        high_max_pct=25.0,
    ),
}

GENRE_ALIASES: dict[str, str] = {
    "lofi": "lofi_hiphop",
    "lo_fi": "lofi_hiphop",
    "chillhop": "lofi_hiphop",
    "game_score": "ambient",
    "score": "ambient",
    "cinematic": "ambient",
    "chill_step": "chillstep",
    "chill_dubstep": "chillstep",
    "melodic_house": "deep_house",
    "house": "deep_house",
    "outrun": "synthwave",
    "retrowave": "synthwave",
    "techno": "melodic_techno",
    "ukg": "uk_garage",
    "2step": "uk_garage",
    "2_step": "uk_garage",
    "garage": "uk_garage",
    "dnb": "liquid_dnb",
    "drum_and_bass": "liquid_dnb",
    "liquid_drum_and_bass": "liquid_dnb",
    "drum_&_bass": "liquid_dnb",
    "futurebass": "future_bass",
    "melodic_dubstep": "dubstep",
    "riddim": "dubstep",
    "brostep": "dubstep",
}


def resolve_genre_target(genre: str) -> tuple[str, GenreTarget]:
    """Normalize genre keys/aliases to a canonical key and GenreTarget."""
    norm = genre.strip().lower().replace("-", "_").replace(" ", "_").replace("/", "_")
    while "__" in norm:
        norm = norm.replace("__", "_")
    canon = GENRE_ALIASES.get(norm, norm)
    if canon in GENRE_TARGETS:
        return canon, GENRE_TARGETS[canon]
    return "general", GENRE_TARGETS["general"]

BAND_DEFS: tuple[tuple[str, float, float], ...] = (
    ("sub", 20.0, 60.0),
    ("bass", 60.0, 250.0),
    ("low_mid", 250.0, 800.0),
    ("mid", 800.0, 4000.0),
    ("high", 4000.0, 20000.0),
)


def _to_dbfs(linear: float) -> float:
    if linear <= 1e-10:
        return -100.0
    return round(20.0 * math.log10(linear), 2)


def _load_wav_float64(wav_path: Path) -> tuple[int, np.ndarray]:
    sr, data = wavfile.read(str(wav_path))
    if np.issubdtype(data.dtype, np.integer):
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
    if n_samples >= 16 and not silence_detected:
        upsampled = resample_poly(stereo, 4, 1, axis=0)
        true_peak_linear = float(np.max(np.abs(upsampled)))
        true_peak_dbtp = _to_dbfs(true_peak_linear)
    else:
        true_peak_dbtp = sample_peak_dbfs

    # Integrated & max short-term LUFS
    integrated_lufs: float | None = None
    short_term_lufs_max: float | None = None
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
            for start in range(0, n_samples - win + 1, hop):
                try:
                    v = float(meter.integrated_loudness(stereo[start : start + win]))
                    if math.isfinite(v):
                        st_vals.append(v)
                except Exception:
                    continue
            if st_vals:
                short_term_lufs_max = round(max(st_vals), 2)

    crest_factor_db = round(true_peak_dbtp - rms_dbfs, 2) if not silence_detected else 0.0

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

    band_pct, band_db = _band_energy_profile(mono, sample_rate)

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

    return {
        "genre_key": genre_key,
        "genre_profile": target.name,
        "duration_sec": round(duration_sec, 2),
        "sample_rate": sample_rate,
        "silence_detected": silence_detected,
        "clipping_risk": true_peak_dbtp > target.true_peak_max,
        "integrated_lufs": integrated_lufs,
        "short_term_lufs_max": short_term_lufs_max,
        "true_peak_dbtp": true_peak_dbtp,
        "sample_peak_dbfs": sample_peak_dbfs,
        "rms_dbfs": rms_dbfs,
        "crest_factor_db": crest_factor_db,
        "stereo_correlation": stereo_correlation,
        "mono_compatibility_loss_db": mono_loss_db,
        "band_energy_pct": band_pct,
        "band_rms_db": band_db,
        "warnings": warnings,
        "suggestions": suggestions,
        "mix_ready": (not silence_detected) and len(warnings) == 0,
    }


def analyze_wav_file(wav_path: Path, *, genre: str = "lofi_hiphop") -> dict[str, Any]:
    sr, audio = _load_wav_float64(Path(wav_path))
    report = analyze_audio_array(audio, sr, genre=genre)
    report["wav_path"] = str(wav_path)
    return report
