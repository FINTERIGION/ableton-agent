"""Live 12 compatible scale definitions and deterministic scale_lock enforcement."""

from __future__ import annotations

from typing import Any

from ableton_agent.music.units import parse_root_note, pitch_to_name

# Intervals matching Ableton Live 12 native Scale names
SCALE_INTERVALS: dict[str, tuple[int, ...]] = {
    "Major": (0, 2, 4, 5, 7, 9, 11),
    "Minor": (0, 2, 3, 5, 7, 8, 10),
    "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Phrygian": (0, 1, 3, 5, 7, 8, 10),
    "Lydian": (0, 2, 4, 6, 7, 9, 11),
    "Mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "Locrian": (0, 1, 3, 5, 6, 8, 10),
    "Harmonic Minor": (0, 2, 3, 5, 7, 8, 11),
    "Melodic Minor": (0, 2, 3, 5, 7, 9, 11),
    "Minor Pentatonic": (0, 3, 5, 7, 10),
    "Major Pentatonic": (0, 2, 4, 7, 9),
    "Blues": (0, 3, 5, 6, 7, 10),
    "Whole Tone": (0, 2, 4, 6, 8, 10),
    "Half-Whole Diminished": (0, 1, 3, 4, 6, 7, 9, 10),
    "Chromatic": tuple(range(12)),
}

_SCALE_ALIASES: dict[str, str] = {
    "major": "Major",
    "ionian": "Major",
    "minor": "Minor",
    "natural minor": "Minor",
    "aeolian": "Minor",
    "dorian": "Dorian",
    "phrygian": "Phrygian",
    "lydian": "Lydian",
    "mixolydian": "Mixolydian",
    "locrian": "Locrian",
    "harmonic minor": "Harmonic Minor",
    "melodic minor": "Melodic Minor",
    "minor pentatonic": "Minor Pentatonic",
    "pentatonic minor": "Minor Pentatonic",
    "major pentatonic": "Major Pentatonic",
    "pentatonic major": "Major Pentatonic",
    "blues": "Blues",
    "minor blues": "Blues",
    "whole tone": "Whole Tone",
    "diminished": "Half-Whole Diminished",
    "half-whole dim.": "Half-Whole Diminished",
    "half-whole dim": "Half-Whole Diminished",
    "chromatic": "Chromatic",
}

# Ableton Live 12.4 LOM Song.scale_name exact display strings when different from canonical key
_LIVE12_SCALE_NAME_MAP: dict[str, str] = {
    "Blues": "Minor Blues",
    "Half-Whole Diminished": "Half-whole Dim.",
}


def to_live12_scale_settings(scale_name: str) -> tuple[str | None, bool | None, str | None]:
    """Translate canonical scale_name into Live 12 LOM (scale_name, forced_scale_mode, note).

    Live 12 silently reverts unrecognized scale names to 'Major'; this helper maps
    'Blues' -> 'Minor Blues', 'Half-Whole Diminished' -> 'Half-whole Dim.', and
    'Chromatic' -> scale_mode=False so Live never silently resets the user's key.
    """
    canon = canonical_scale_name(scale_name)
    if canon == "Chromatic":
        return (
            None,
            False,
            "Ableton Live 12 represents Chromatic via scale_mode=False; disabled scale_mode instead of setting scale_name.",
        )
    live_name = _LIVE12_SCALE_NAME_MAP.get(canon, canon)
    return live_name, None, None


def canonical_scale_name(scale_name: str) -> str:
    key = scale_name.strip().lower()
    if key in _SCALE_ALIASES:
        return _SCALE_ALIASES[key]
    for name in SCALE_INTERVALS:
        if name.lower() == key:
            return name
    raise ValueError(
        f"Unsupported scale_name {scale_name!r}. Supported: {', '.join(SCALE_INTERVALS)}"
    )


def scale_pitch_classes(root_note: int | str, scale_name: str) -> set[int]:
    root = parse_root_note(root_note)
    canon = canonical_scale_name(scale_name)
    return {(root + interval) % 12 for interval in SCALE_INTERVALS[canon]}


def nearest_scale_pitch(pitch: int, allowed_pcs: set[int]) -> int:
    if (pitch % 12) in allowed_pcs:
        return pitch
    for delta in range(1, 7):
        down = pitch - delta
        up = pitch + delta
        if down >= 0 and (down % 12) in allowed_pcs:
            return down
        if up <= 127 and (up % 12) in allowed_pcs:
            return up
    return pitch


def apply_scale_lock(
    notes: list[dict[str, Any]],
    *,
    root_note: int | str | None,
    scale_name: str | None,
    mode: str = "off",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate or snap MIDI notes to the active scale.

    Returns (processed_notes, report_items).
    """
    mode_norm = mode.lower()
    if mode_norm == "off" or root_note is None or not scale_name:
        return notes, []

    allowed = scale_pitch_classes(root_note, scale_name)
    processed: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []

    for note in notes:
        item = dict(note)
        orig_pitch = int(item["pitch"])
        if (orig_pitch % 12) not in allowed:
            snapped = nearest_scale_pitch(orig_pitch, allowed)
            if mode_norm == "snap":
                item["pitch"] = snapped
                report.append(
                    {
                        "action": "snapped",
                        "start_time": item["start_time"],
                        "from": f"{pitch_to_name(orig_pitch)} ({orig_pitch})",
                        "to": f"{pitch_to_name(snapped)} ({snapped})",
                    }
                )
            elif mode_norm == "warn":
                report.append(
                    {
                        "action": "out_of_scale_warning",
                        "start_time": item["start_time"],
                        "pitch": f"{pitch_to_name(orig_pitch)} ({orig_pitch})",
                        "suggested": f"{pitch_to_name(snapped)} ({snapped})",
                    }
                )
        processed.append(item)

    return processed, report
