"""Deterministic MIDI humanization engine (Lo-fi Dilla swing, layback, chord strum, Live 12 micro-dynamics)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HumanizeProfile:
    timing_ms: float = 0.0
    swing: float = 0.0  # 0.0 .. 0.35 shift on off-beat 16ths (or 8ths)
    swing_grid: float = 0.25  # 0.25 = 16th-note swing, 0.5 = 8th-note swing
    velocity_jitter: float = 0.0
    snare_layback_ms: float = 0.0
    snare_pitches: tuple[int, ...] = (38, 40)
    hat_pitches: tuple[int, ...] = (42, 44, 46)
    hat_groove_accent: float = 0.0  # velocity difference between on-beat and off-beat hats
    chord_strum_ms: float = 0.0
    velocity_deviation: float = 0.0  # Live 12 native per-playback velocity randomization
    seed: int = 42


HUMANIZE_PRESETS: dict[str, HumanizeProfile] = {
    "off": HumanizeProfile(),
    "subtle": HumanizeProfile(
        timing_ms=4.0,
        swing=0.06,
        velocity_jitter=4.0,
        chord_strum_ms=8.0,
        velocity_deviation=3.0,
    ),
    "lofi_dilla": HumanizeProfile(
        timing_ms=6.5,
        swing=0.18,
        swing_grid=0.25,
        velocity_jitter=7.0,
        snare_layback_ms=11.0,
        hat_groove_accent=12.0,
        chord_strum_ms=18.0,
        velocity_deviation=5.0,
    ),
    "jazzy_keys": HumanizeProfile(
        timing_ms=7.0,
        swing=0.12,
        swing_grid=0.5,
        velocity_jitter=8.0,
        chord_strum_ms=22.0,
        velocity_deviation=4.0,
    ),
    "tight_electronic": HumanizeProfile(
        timing_ms=1.5,
        swing=0.04,
        velocity_jitter=3.0,
        chord_strum_ms=4.0,
        velocity_deviation=2.0,
    ),
    "ukg_2step": HumanizeProfile(
        timing_ms=3.0,
        swing=0.22,
        swing_grid=0.25,
        velocity_jitter=6.0,
        snare_layback_ms=4.0,
        hat_groove_accent=14.0,
        chord_strum_ms=10.0,
        velocity_deviation=4.0,
    ),
    "halftime_heavy": HumanizeProfile(
        timing_ms=1.5,
        swing=0.05,
        swing_grid=0.25,
        velocity_jitter=4.0,
        snare_layback_ms=0.0,
        hat_groove_accent=8.0,
        chord_strum_ms=10.0,
        velocity_deviation=2.0,
    ),
    "chillstep_lush": HumanizeProfile(
        timing_ms=5.0,
        swing=0.08,
        swing_grid=0.25,
        velocity_jitter=6.0,
        snare_layback_ms=7.0,
        hat_groove_accent=10.0,
        chord_strum_ms=26.0,
        velocity_deviation=4.0,
    ),
    "liquid_dnb": HumanizeProfile(
        timing_ms=1.2,
        swing=0.06,
        swing_grid=0.25,
        velocity_jitter=5.0,
        snare_layback_ms=0.0,
        hat_groove_accent=15.0,
        chord_strum_ms=8.0,
        velocity_deviation=3.0,
    ),
}


def resolve_humanize_profile(spec: str | dict[str, Any] | None) -> HumanizeProfile:
    if spec is None:
        return HUMANIZE_PRESETS["off"]
    if isinstance(spec, str):
        key = spec.strip().lower()
        if key not in HUMANIZE_PRESETS:
            raise ValueError(
                f"Unknown humanize preset {spec!r}. Choose from: {', '.join(HUMANIZE_PRESETS)}"
            )
        return HUMANIZE_PRESETS[key]
    if isinstance(spec, dict):
        preset_name = str(spec.get("preset", "subtle")).strip().lower()
        base = HUMANIZE_PRESETS.get(preset_name, HUMANIZE_PRESETS["subtle"])
        return HumanizeProfile(
            timing_ms=float(spec.get("timing_ms", base.timing_ms)),
            swing=max(0.0, min(0.45, float(spec.get("swing", base.swing)))),
            swing_grid=float(spec.get("swing_grid", base.swing_grid)),
            velocity_jitter=float(spec.get("velocity_jitter", base.velocity_jitter)),
            snare_layback_ms=float(spec.get("snare_layback_ms", base.snare_layback_ms)),
            snare_pitches=tuple(int(p) for p in spec.get("snare_pitches", base.snare_pitches)),
            hat_pitches=tuple(int(p) for p in spec.get("hat_pitches", base.hat_pitches)),
            hat_groove_accent=float(spec.get("hat_groove_accent", base.hat_groove_accent)),
            chord_strum_ms=float(spec.get("chord_strum_ms", base.chord_strum_ms)),
            velocity_deviation=float(spec.get("velocity_deviation", base.velocity_deviation)),
            seed=int(spec.get("seed", base.seed)),
        )
    raise ValueError("humanize must be a preset string, a dict, or None.")


def _ms_to_beats(ms: float, bpm: float) -> float:
    return (ms / 1000.0) * (bpm / 60.0)


def apply_humanize(
    notes: list[dict[str, Any]],
    *,
    bpm: float,
    clip_length_beats: float,
    spec: str | dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Apply musical swing, snare layback, chord strum, microtiming, and velocity dynamics."""
    profile = resolve_humanize_profile(spec)
    if (
        profile.timing_ms == 0.0
        and profile.swing == 0.0
        and profile.velocity_jitter == 0.0
        and profile.snare_layback_ms == 0.0
        and profile.chord_strum_ms == 0.0
        and profile.hat_groove_accent == 0.0
        and profile.velocity_deviation == 0.0
    ):
        return [dict(n) for n in notes]

    rng = random.Random(profile.seed)

    # Group simultaneous notes (within 0.02 beats) to detect chords for natural strum
    indexed = [dict(n) for n in notes]
    time_groups: dict[int, list[int]] = {}
    for idx, n in enumerate(indexed):
        bucket = int(round(float(n["start_time"]) / 0.02))
        time_groups.setdefault(bucket, []).append(idx)

    strum_offsets: dict[int, float] = {}
    if profile.chord_strum_ms > 0.0:
        for indices in time_groups.values():
            if len(indices) >= 3:
                # Sort bottom-to-top pitch for natural upward piano/guitar strum
                ordered = sorted(indices, key=lambda i: int(indexed[i]["pitch"]))
                per_note_beats = _ms_to_beats(profile.chord_strum_ms / len(ordered), bpm)
                for rank, i in enumerate(ordered):
                    strum_offsets[i] = rank * per_note_beats

    result: list[dict[str, Any]] = []
    for idx, n in enumerate(indexed):
        t = float(n["start_time"])
        dur = float(n["duration"])
        vel = float(n["velocity"])
        pitch = int(n["pitch"])

        # 1. Swing on odd grid subdivisions (16th or 8th)
        if profile.swing > 0.0 and profile.swing_grid > 0.0:
            grid_pos = t / profile.swing_grid
            nearest_step = round(grid_pos)
            if abs(grid_pos - nearest_step) < 0.15 and (nearest_step % 2 == 1):
                t += profile.swing * profile.swing_grid

        # 2. Snare layback (classic Dilla / Boom-bap pocket)
        if profile.snare_layback_ms != 0.0 and pitch in profile.snare_pitches:
            t += _ms_to_beats(profile.snare_layback_ms, bpm)

        # 3. Chord strum
        t += strum_offsets.get(idx, 0.0)

        # 4. Random microtiming jitter
        if profile.timing_ms > 0.0:
            t += _ms_to_beats(rng.uniform(-profile.timing_ms, profile.timing_ms), bpm)

        # 5. Hi-hat groove accent (downbeats stronger, offbeats softer)
        if profile.hat_groove_accent > 0.0 and pitch in profile.hat_pitches:
            beat_frac = t % 1.0
            if beat_frac < 0.12 or beat_frac > 0.88:
                vel += profile.hat_groove_accent * 0.4
            else:
                vel -= profile.hat_groove_accent * 0.6

        # 6. Velocity jitter
        if profile.velocity_jitter > 0.0:
            vel += rng.uniform(-profile.velocity_jitter, profile.velocity_jitter)

        # Clamp safely within clip boundaries (never push note start < 0 or >= clip_length)
        t = max(0.0, min(max(0.0, clip_length_beats - 0.03125), t))
        if t + dur > clip_length_beats:
            dur = max(0.03125, clip_length_beats - t)

        n["start_time"] = round(t, 5)
        n["duration"] = round(dur, 5)
        n["velocity"] = round(max(1.0, min(127.0, vel)), 1)
        if float(n.get("velocity_deviation", 0.0)) == 0.0 and profile.velocity_deviation > 0.0:
            n["velocity_deviation"] = round(profile.velocity_deviation, 1)
        result.append(n)

    return result
