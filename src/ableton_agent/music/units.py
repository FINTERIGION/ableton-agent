"""Human-intuitive musical unit conversions (bars, beats, pitch names, automation curves)."""

from __future__ import annotations

import math
import re
from typing import Any

NOTE_TO_SEMITONE: dict[str, int] = {
    "C": 0,
    "C#": 1,
    "DB": 1,
    "D": 2,
    "D#": 3,
    "EB": 3,
    "E": 4,
    "FB": 4,
    "E#": 5,
    "F": 5,
    "F#": 6,
    "GB": 6,
    "G": 7,
    "G#": 8,
    "AB": 8,
    "A": 9,
    "A#": 10,
    "BB": 10,
    "B": 11,
    "CB": 11,
    "B#": 0,
}

SEMITONE_TO_NAME = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
_PITCH_RE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d)$")


def beats_per_bar(sig_num: int = 4, sig_den: int = 4) -> float:
    return float(sig_num) * (4.0 / float(sig_den))


def bar_to_beat(bar: float, sig_num: int = 4, sig_den: int = 4) -> float:
    """Convert 1-indexed musical bar position (e.g. bar 1.0 -> beat 0.0) to beats."""
    return max(0.0, (float(bar) - 1.0) * beats_per_bar(sig_num, sig_den))


def bars_to_beats(bars: float, sig_num: int = 4, sig_den: int = 4) -> float:
    """Convert a duration in bars (e.g. 8 bars -> 32 beats in 4/4) to beats."""
    return float(bars) * beats_per_bar(sig_num, sig_den)


def beat_to_bar(beat: float, sig_num: int = 4, sig_den: int = 4) -> float:
    """Convert 0-indexed beat position to 1-indexed musical bar."""
    return round(float(beat) / beats_per_bar(sig_num, sig_den) + 1.0, 4)


def parse_root_note(root: int | str) -> int:
    """Parse root note ('C', 'F#', 'Bb', or 0..11) to Ableton Live root_note int 0..11."""
    if isinstance(root, int):
        if 0 <= root <= 11:
            return root
        raise ValueError(f"root_note integer must be 0..11, got {root}")
    cleaned = str(root).strip().upper()
    if cleaned.isdigit():
        return parse_root_note(int(cleaned))
    if cleaned in NOTE_TO_SEMITONE:
        return NOTE_TO_SEMITONE[cleaned]
    raise ValueError(f"Unrecognized root note: {root!r}")


def parse_pitch(pitch: int | str) -> int:
    """Parse MIDI pitch from integer (0..127) or scientific note name (standard MIDI C4=60; note Ableton Live UI displays MIDI 60 as C3)."""
    if isinstance(pitch, int) and not isinstance(pitch, bool):
        if 0 <= pitch <= 127:
            return pitch
        raise ValueError(f"MIDI pitch must be 0..127, got {pitch}")
    text = str(pitch).strip()
    if text.lstrip("-").isdigit():
        return parse_pitch(int(text))
    match = _PITCH_RE.match(text)
    if not match:
        raise ValueError(f"Invalid pitch string: {pitch!r}. Expected e.g. 'C4', 'F#3', 'Bb2', or 0..127.")
    letter, accidental, octave_str = match.groups()
    semitone = NOTE_TO_SEMITONE[letter.upper() + accidental.upper()]
    octave = int(octave_str)
    # Standard MIDI convention: C4 = 60, C-1 = 0
    midi_val = (octave + 1) * 12 + semitone
    if not (0 <= midi_val <= 127):
        raise ValueError(f"Note {pitch!r} resolves to out-of-range MIDI pitch {midi_val}.")
    return midi_val


def pitch_to_name(pitch: int) -> str:
    """Format MIDI pitch (0..127) to standard note name (60 -> 'C4')."""
    p = max(0, min(127, int(pitch)))
    octave = (p // 12) - 1
    return f"{SEMITONE_TO_NAME[p % 12]}{octave}"


def hz_to_eq8_norm(freq_hz: float, f_min: float = 10.0, f_max: float = 22000.0) -> float:
    """Log-scale frequency (Hz) to normalized [0.0..1.0] for Ableton EQ Eight frequency params."""
    clamped = max(f_min, min(f_max, float(freq_hz)))
    return math.log(clamped / f_min) / math.log(f_max / f_min)


def interpolate_automation_curve(
    points: list[dict[str, float]],
    *,
    curve: str = "linear",
    step_beats: float = 0.25,
) -> list[dict[str, float]]:
    """Expand sparse automation breakpoints into dense insert_step segments for smooth sweeps."""
    if not points:
        raise ValueError("points must contain at least one {time_beats, value} point.")
    ordered = sorted(
        [{"time": float(p["time_beats"]), "value": float(p["value"])} for p in points],
        key=lambda x: x["time"],
    )
    if len(ordered) == 1:
        return [{"time": ordered[0]["time"], "length": step_beats, "value": ordered[0]["value"]}]

    step = max(0.0625, float(step_beats))
    curve_type = curve.lower()
    segments: list[dict[str, float]] = []

    for i in range(len(ordered) - 1):
        p0 = ordered[i]
        p1 = ordered[i + 1]
        span = p1["time"] - p0["time"]
        if span <= 1e-6:
            continue
        n_steps = max(1, int(math.ceil(span / step)))
        dt = span / n_steps
        for k in range(n_steps):
            frac = (k + 0.5) / n_steps
            if curve_type == "exp":
                eased = frac * frac
            elif curve_type == "log":
                eased = math.sqrt(frac)
            elif curve_type == "s_curve":
                eased = 0.5 - 0.5 * math.cos(math.pi * frac)
            else:
                eased = frac
            val = p0["value"] + (p1["value"] - p0["value"]) * eased
            segments.append(
                {
                    "time": round(p0["time"] + k * dt, 5),
                    "length": round(dt, 5),
                    "value": round(val, 5),
                }
            )
    if not segments:
        last = ordered[-1]
        return [{"time": round(last["time"], 5), "length": round(step, 5), "value": round(last["value"], 5)}]
    return segments


def normalize_note_input(
    note: dict[str, Any],
    *,
    sig_num: int = 4,
    sig_den: int = 4,
) -> dict[str, Any]:
    """Convert flexible LLM note dicts (bar/beat or start_time, pitch name or int) to canonical beats."""
    if "pitch" not in note or note["pitch"] is None:
        raise ValueError("Each note must provide a 'pitch' field (e.g. 'C4' or 60).")
    pitch = parse_pitch(note["pitch"])
    if "start_time" in note:
        start_time = float(note["start_time"])
    elif "start_beat" in note:
        start_time = float(note["start_beat"])
    elif "bar" in note:
        # 1-indexed bar + optional 1-indexed beat within bar
        bar_val = float(note["bar"])
        beat_in_bar = float(note.get("beat", 1.0)) - 1.0
        start_time = bar_to_beat(bar_val, sig_num, sig_den) + max(0.0, beat_in_bar)
    else:
        raise ValueError("Each note must provide start_time, start_beat, or bar.")

    duration = float(note.get("duration", note.get("duration_beats", 0.5)))
    velocity = float(note.get("velocity", 96))
    return {
        "pitch": pitch,
        "start_time": max(0.0, start_time),
        "duration": max(0.03125, duration),
        "velocity": max(1.0, min(127.0, velocity)),
        "mute": bool(note.get("mute", False)),
        "probability": max(0.0, min(1.0, float(note.get("probability", 1.0)))),
        "velocity_deviation": max(-127.0, min(127.0, float(note.get("velocity_deviation", 0.0)))),
        "release_velocity": max(0.0, min(127.0, float(note.get("release_velocity", 64.0)))),
    }
