"""Deterministic MIDI pattern & voicing generator for modern electronic genres."""

from __future__ import annotations

import math
import random
import re
from typing import Any

from ableton_agent.music.harmony import (
    generate_chord_progression,
    infer_chord_symbol_from_intervals,
    voice_lead_progression,
)
from ableton_agent.music.melody import generate_bassline, generate_motif
from ableton_agent.music.scales import SCALE_INTERVALS, canonical_scale_name, scale_pitch_classes
from ableton_agent.music.units import beats_per_bar, parse_pitch, parse_root_note

DRUM_PATTERN_TYPES: frozenset[str] = frozenset(
    {
        "halftime_drums",
        "trap_hats",
        "buildup_snare_roll",
        "four_on_floor_drums",
        "ukg_2step_drums",
        "dnb_break_drums",
        "boombap_drums",
    }
)
MELODIC_PATTERN_TYPES: frozenset[str] = frozenset(
    {"supersaw_chords", "chords", "arpeggio", "riser", "motif", "bassline", "ear_candy"}
)
PATTERN_TYPES: tuple[str, ...] = tuple(sorted(DRUM_PATTERN_TYPES | MELODIC_PATTERN_TYPES))

GM_DRUM_DEFAULTS: dict[str, int] = {
    "kick": 36,
    "rim": 37,
    "snare": 38,
    "clap": 39,
    "closed_hat": 42,
    "perc": 43,
    "open_hat": 46,
    "crash": 49,
    "ride": 51,
}

_PAD_RE_OPEN = re.compile(r"(?:open|(?:^|[^a-z])ohh(?:$|[^a-z]))")
_PAD_RE_HAT_TAG = re.compile(r"(?:hi-?hats?|(?:closed|open|pedal)hats?|(?:^|[^a-z])(?:hats?|hh|ohh|chh)(?:$|[^a-z]))")
_PAD_RE_CLOSED_HAT = re.compile(r"(?:closed|hi-?hats?|(?:^|[^a-z])(?:hats?|chh|hh)(?:$|[^a-z]))")
_PAD_RE_KICK = re.compile(r"(?:kick|bass\s*drum|(?:^|[^a-z])bd(?:$|[^a-z]))")
_PAD_RE_SNARE = re.compile(r"(?:snare|(?:^|[^a-z])sd(?:$|[^a-z]))")
_PAD_RE_CLAP = re.compile(r"(?:clap|(?:^|[^a-z])cp(?:$|[^a-z]))")
_PAD_RE_RIM = re.compile(r"(?:(?:^|[^a-z])rim(?:$|[^a-z])|rimshot|sidestick|side\s*stick|cross\s*stick|(?:^|[^a-z])stick(?:$|[^a-z]))")
_PAD_RE_RIDE = re.compile(r"(?:^|[^a-z])ride(?:$|[^a-z]|cym|bell)")
_PAD_RE_CRASH = re.compile(r"(?:crash|cym|splash|china)")
_PAD_RE_PERC = re.compile(r"(?:perc|shaker|(?:^|[^a-z])toms?(?:$|[^a-z])|conga|bongo|clave|marimba|cowbell)")

_NOTE_NAME_TO_PC: dict[str, int] = {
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

_CHORD_QUALITY_INTERVALS: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "maj": (0, 4, 7),
    "m": (0, 3, 7),
    "min": (0, 3, 7),
    "-": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "min7": (0, 3, 7, 10),
    "m(maj7)": (0, 3, 7, 11),
    "9": (0, 4, 7, 10, 14),
    "maj9": (0, 4, 7, 11, 14),
    "m9": (0, 3, 7, 10, 14),
    "min9": (0, 3, 7, 10, 14),
    "add9": (0, 4, 7, 14),
    "madd9": (0, 3, 7, 14),
    "11": (0, 4, 7, 10, 14, 17),
    "m11": (0, 3, 7, 10, 14, 17),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "7sus2": (0, 2, 7, 10),
    "7sus4": (0, 5, 7, 10),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
    "dim": (0, 3, 6),
    "dim7": (0, 3, 6, 9),
    "m7b5": (0, 3, 6, 10),
    "aug": (0, 4, 8),
    "7#5": (0, 4, 8, 10),
    "maj7#5": (0, 4, 8, 11),
    "5": (0, 7),
}

_CHORD_RE = re.compile(r"^\s*([A-Ga-g])([#b]?)(.*?)(?:/([A-Ga-g][#b]?))?\s*$")

_RATE_TO_BEATS: dict[str, float] = {
    "1/2": 2.0,
    "1/4": 1.0,
    "1/4T": 2.0 / 3.0,
    "1/8": 0.5,
    "1/8T": 1.0 / 3.0,
    "1/16": 0.25,
    "1/16T": 1.0 / 6.0,
    "1/32": 0.125,
}


def _make_note(
    pitch: int,
    start_time: float,
    duration: float,
    velocity: float,
    *,
    total_beats: float,
    probability: float = 1.0,
    velocity_deviation: float = 0.0,
) -> dict[str, Any] | None:
    if total_beats <= 0.0:
        return None
    t = max(0.0, float(start_time))
    if t >= total_beats - 1e-6:
        return None
    dur = max(0.03125, float(duration))
    if t + dur > total_beats:
        dur = max(0.03125, total_beats - t)
    if t + dur > total_beats + 1e-5:
        t = max(0.0, total_beats - dur)
    return {
        "pitch": max(0, min(127, int(pitch))),
        "start_time": round(t, 5),
        "duration": round(dur, 5),
        "velocity": round(max(1.0, min(127.0, float(velocity))), 1),
        "mute": False,
        "probability": round(max(0.0, min(1.0, float(probability))), 4),
        "velocity_deviation": round(max(-127.0, min(127.0, float(velocity_deviation))), 1),
        "release_velocity": 64.0,
    }


def parse_chord_symbol(symbol: str, default_octave: int = 3) -> dict[str, Any]:
    """Parse a modern chord symbol (e.g. 'Fm9', 'Abmaj7/C', 'Dbsus2') into MIDI pitches."""
    m = _CHORD_RE.match(str(symbol))
    if not m:
        raise ValueError(f"Invalid chord symbol: {symbol!r}")
    letter, accidental, raw_quality, slash_bass = m.groups()
    root_name = letter.upper() + accidental.upper()
    if root_name not in _NOTE_NAME_TO_PC:
        raise ValueError(f"Unrecognized chord root in {symbol!r}")
    root_pc = _NOTE_NAME_TO_PC[root_name]

    qual = raw_quality.strip()
    qual_lower = qual.lower()
    if qual in _CHORD_QUALITY_INTERVALS:
        intervals = _CHORD_QUALITY_INTERVALS[qual]
    elif qual_lower in _CHORD_QUALITY_INTERVALS:
        intervals = _CHORD_QUALITY_INTERVALS[qual_lower]
    else:
        raise ValueError(f"Unsupported chord quality {raw_quality!r} in {symbol!r}")

    base_root = (default_octave + 1) * 12 + root_pc
    pitches = [base_root + iv for iv in intervals]

    if slash_bass:
        bass_pc = _NOTE_NAME_TO_PC[slash_bass.upper()]
        bass_pitch = default_octave * 12 + bass_pc
        while bass_pitch >= base_root:
            bass_pitch -= 12
        while bass_pitch < 24:
            bass_pitch += 12
    else:
        bass_pitch = base_root

    return {
        "symbol": symbol.strip(),
        "root_pc": root_pc,
        "bass_pitch": max(0, min(127, bass_pitch)),
        "intervals": intervals,
        "pitches": [max(0, min(127, p)) for p in pitches],
    }


def infer_chord_symbol(
    root_pc: int,
    intervals: tuple[int, ...] | list[int],
    bass_pc: int | None = None,
) -> str:
    """Infer a standard human-readable chord symbol (e.g. 'Fm9', 'Dbmaj7/F') from root and intervals."""
    return infer_chord_symbol_from_intervals(root_pc, intervals, bass_pc=bass_pc)


def _select_in_scale_chord_pitches(
    base: int,
    scale_notes: list[int],
    n_scale: int,
) -> list[int]:
    """Select musical chord tones strictly from `scale_notes` rooted at `base`."""
    if not scale_notes:
        return [base]
    if n_scale == 7 and len(scale_notes) >= 5:
        pitches = [scale_notes[0], scale_notes[2], scale_notes[4]]
        if len(scale_notes) > 6:
            pitches.append(scale_notes[6])
        if len(scale_notes) > 8:
            pitches.append(scale_notes[8])
        return pitches

    # Non-7-note scales (Pentatonic, Blues, Whole Tone, Diminished): pick consonant targets inside scale_notes
    avail_by_iv = {p - base: p for p in scale_notes if 0 <= p - base <= 24}
    chosen = [base]
    target_groups = (
        (3, 4, 5, 2),       # 3rd / sus color
        (7, 6, 8, 5),       # 5th / dim5 / aug5
        (10, 11, 9, 12),    # 7th / 6th / octave
        (14, 15, 16, 17),   # 9th / upper color
    )
    for group in target_groups:
        for iv in group:
            cand = avail_by_iv.get(iv)
            if cand is not None and cand not in chosen:
                chosen.append(cand)
                break
    if len(chosen) < 3:
        for p in scale_notes[1:]:
            if p not in chosen:
                chosen.append(p)
            if len(chosen) >= 3:
                break
    return sorted(chosen)


def default_progression_for_scale(
    root_note: int | str | None,
    scale_name: str | None,
    bars: int = 4,
) -> list[dict[str, Any]]:
    """Build a lush diatonic 7th/9th chord progression strictly matching the active key/scale."""
    root_pc = parse_root_note(root_note) if root_note is not None else 5  # F default
    canon_scale = canonical_scale_name(scale_name) if scale_name else "Minor"
    scale_intervals = SCALE_INTERVALS[canon_scale]
    n_scale = len(scale_intervals)
    allowed = scale_pitch_classes(root_pc, canon_scale)

    # Choose scale-degree indices (guaranteed in-scale for all 15 Live 12 scales)
    if canon_scale == "Chromatic":
        degree_offsets = [0, 8, 3, 10]
    elif n_scale == 7:
        if canon_scale == "Lydian":
            # I - II - vi - V (all 100% diatonic in Lydian with iconic #4 shimmer)
            deg_indices = [0, 1, 5, 4]
        elif canon_scale in ("Major", "Mixolydian"):
            # I - V - vi - IV
            deg_indices = [0, 4, 5, 3]
        elif canon_scale == "Dorian":
            # i - IV - VII - v
            deg_indices = [0, 3, 6, 4]
        elif canon_scale == "Phrygian":
            # i - bII - bIII - bvii
            deg_indices = [0, 1, 2, 6]
        elif canon_scale == "Locrian":
            # i° - bII - biii - bVI
            deg_indices = [0, 1, 2, 5]
        else:
            # Minor / Harmonic Minor / Melodic Minor: i - VI - III - VII
            deg_indices = [0, 5, 2, 6]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]
    elif canon_scale == "Major Pentatonic":
        deg_indices = [0, 3, 4, 1]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]
    elif canon_scale == "Minor Pentatonic":
        deg_indices = [0, 2, 3, 4]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]
    elif canon_scale == "Blues":
        # Avoid placing a chord root on the passing b5 (index 3)
        deg_indices = [0, 2, 4, 5]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]
    elif canon_scale == "Whole Tone":
        deg_indices = [0, 2, 4, 1]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]
    else:
        # Half-Whole Diminished or any other symmetric scale
        deg_indices = [0, 2, 4, 6]
        degree_offsets = [scale_intervals[i % n_scale] for i in deg_indices]

    def _build_diatonic_chord(deg_offset: int) -> dict[str, Any]:
        chord_root_pc = (root_pc + deg_offset) % 12
        base = 48 + chord_root_pc  # C3..B3
        if base > 57:
            base -= 12
        if canon_scale == "Chromatic":
            pitches = [base, base + 3, base + 7, base + 10, base + 14]
        else:
            scale_notes = [p for p in range(base, base + 26) if (p % 12) in allowed]
            pitches = _select_in_scale_chord_pitches(base, scale_notes, n_scale)
        intervals = tuple(p - base for p in pitches)
        return {
            "symbol": infer_chord_symbol(chord_root_pc, intervals, bass_pc=base % 12),
            "root_pc": chord_root_pc,
            "bass_pitch": base,
            "intervals": intervals,
            "pitches": pitches,
        }

    count = max(1, int(math.ceil(bars)))
    return [_build_diatonic_chord(degree_offsets[i % len(degree_offsets)]) for i in range(count)]


def infer_drum_map_from_pads(
    pads: list[dict[str, Any]] | None,
    overrides: dict[str, int | str] | None = None,
) -> tuple[dict[str, int], str]:
    """Classify Drum Rack pads by role with explicit overrides and safe GM fallback.

    When real Drum Rack `pads` are supplied, optional roles ('crash', 'ride', 'perc') are NOT
    blindly filled with GM defaults (e.g. pad 49 / 51 / 43), preventing accidental triggering of
    unrelated FX pads like 'Digi Doo' on kits without cymbals/percussion.
    """
    mapped: dict[str, int] = {}
    if pads:
        for pad in pads:
            if "note" not in pad:
                continue
            note = int(pad["note"])
            name = str(pad.get("name", "")).lower()
            if _PAD_RE_OPEN.search(name) and _PAD_RE_HAT_TAG.search(name):
                mapped.setdefault("open_hat", note)
            elif _PAD_RE_CLOSED_HAT.search(name):
                mapped.setdefault("closed_hat", note)
            elif _PAD_RE_KICK.search(name) or (
                "808" in name
                and not any(
                    x in name
                    for x in ("hat", "snare", "clap", "rim", "tom", "perc", "cow", "cym", "crash", "ride", "fx")
                )
            ):
                mapped.setdefault("kick", note)
            elif _PAD_RE_SNARE.search(name):
                mapped.setdefault("snare", note)
            elif _PAD_RE_CLAP.search(name):
                mapped.setdefault("clap", note)
            elif _PAD_RE_RIM.search(name):
                mapped.setdefault("rim", note)
            elif _PAD_RE_RIDE.search(name):
                mapped.setdefault("ride", note)
            elif _PAD_RE_CRASH.search(name):
                mapped.setdefault("crash", note)
            elif _PAD_RE_PERC.search(name):
                mapped.setdefault("perc", note)

        # Keep essential core roles functional using populated kit pads
        if "snare" not in mapped:
            if "clap" in mapped:
                mapped["snare"] = mapped["clap"]
            elif "rim" in mapped:
                mapped["snare"] = mapped["rim"]
        if "clap" not in mapped and "snare" in mapped:
            mapped["clap"] = mapped["snare"]
        if "rim" not in mapped and "snare" in mapped:
            mapped["rim"] = mapped["snare"]
        if "open_hat" not in mapped and "closed_hat" in mapped:
            mapped["open_hat"] = mapped["closed_hat"]

    if pads:
        # Only fall back to GM for essential groove roles; never trigger random populated pads
        # for absent optional roles ('crash', 'ride', 'perc').
        drum_map = {
            role: pitch
            for role, pitch in GM_DRUM_DEFAULTS.items()
            if role not in ("crash", "ride", "perc")
        }
        drum_map.update(mapped)
    else:
        drum_map = dict(GM_DRUM_DEFAULTS)

    if overrides:
        for role, pitch_val in overrides.items():
            drum_map[str(role).strip().lower()] = parse_pitch(pitch_val)

    if overrides and set(overrides.keys()) >= {"kick", "snare", "closed_hat"}:
        source = "overrides"
    elif pads:
        source = "drum_rack"
    else:
        source = "gm_fallback"
    return drum_map, source


def _resolve_chord_timeline(
    params: dict[str, Any],
    *,
    length_bars: float,
    bpb: float,
    root_note: int | str | None,
    scale_name: str | None,
) -> list[dict[str, Any]]:
    """Build a timeline of {start_beat, end_beat, chord} entries spanning length_bars."""
    total_beats = float(length_bars) * bpb
    raw_chords = params.get("chords")
    if not raw_chords:
        bars_count = max(1, int(math.ceil(length_bars)))
        genre = params.get("genre")
        prog_idx = params.get("progression_index")
        color = float(params.get("color", 0.0))
        if genre is not None or prog_idx is not None or color > 0.0:
            prog_res = generate_chord_progression(
                root_note=root_note,
                scale_name=scale_name,
                bars=bars_count,
                genre=str(genre) if genre is not None else None,
                color=color,
                voicing_style=str(params.get("voicing_style", params.get("voicing_width", "lush"))),
                include_bass_octave=bool(params.get("include_bass_octave", False)),
                progression_index=int(prog_idx) if prog_idx is not None else None,
                seed=int(params.get("seed", 42)),
            )
            prog = prog_res["chords"]
        else:
            prog = default_progression_for_scale(root_note, scale_name, bars=bars_count)
        timeline: list[dict[str, Any]] = []
        for idx, ch in enumerate(prog):
            sb = idx * bpb
            eb = min(total_beats, (idx + 1) * bpb)
            if eb > sb:
                timeline.append({"start_beat": sb, "end_beat": eb, "chord": ch})
        return timeline

    parsed_entries: list[tuple[dict[str, Any], float | None]] = []
    for item in raw_chords:
        if isinstance(item, str):
            parsed_entries.append((parse_chord_symbol(item), None))
        elif isinstance(item, dict):
            if "bars" in item and item["bars"] is not None:
                bars_val = float(item["bars"])
                if not math.isfinite(bars_val) or bars_val <= 0.0:
                    raise ValueError(f"Chord 'bars' must be a finite positive number, got {item['bars']!r}")
            else:
                bars_val = None
            if "pitches" in item:
                plist = [parse_pitch(p) for p in item["pitches"]]
                sorted_plist = sorted(plist)
                if "root_pc" in item and item["root_pc"] is not None:
                    root_pc_val = parse_root_note(item["root_pc"])
                else:
                    root_pc_val = plist[0] % 12 if plist else 0
                if "bass_pitch" in item and item["bass_pitch"] is not None:
                    bass_pitch_val = parse_pitch(item["bass_pitch"])
                else:
                    bass_pitch_val = sorted_plist[0] if sorted_plist else 48
                ch = {
                    "symbol": str(item.get("name", "custom")),
                    "root_pc": root_pc_val,
                    "bass_pitch": bass_pitch_val,
                    "intervals": tuple(),
                    "pitches": sorted_plist,
                    "is_borrowed": bool(item.get("is_borrowed", False)),
                }
            else:
                ch = parse_chord_symbol(str(item["chord"]))
                if "is_borrowed" in item:
                    ch["is_borrowed"] = bool(item["is_borrowed"])
            parsed_entries.append((ch, bars_val))
        else:
            raise ValueError("Each chord entry must be a chord symbol string or dict.")

    unspecified = [e for e in parsed_entries if e[1] is None]
    specified_beats = sum(e[1] * bpb for e in parsed_entries if e[1] is not None)
    default_beats = (
        max(0.5, (total_beats - specified_beats) / len(unspecified))
        if unspecified
        else bpb
    )

    timeline = []
    cursor = 0.0
    idx = 0
    while cursor < total_beats - 1e-4:
        ch, bars_val = parsed_entries[idx % len(parsed_entries)]
        span = max(0.0625, (bars_val * bpb) if bars_val is not None else default_beats)
        end_b = min(total_beats, cursor + span)
        timeline.append({"start_beat": cursor, "end_beat": end_b, "chord": ch})
        cursor = end_b
        idx += 1
    return timeline


_FILL_STYLES: tuple[str, ...] = (
    "snare_triplet",
    "tom_cascade",
    "hat_choke",
    "kick_stutter",
    "beat4_dropout",
)


def _apply_drum_phrase_fills(
    notes: list[dict[str, Any]],
    *,
    total_beats: float,
    bpb: float,
    drum_map: dict[str, int],
    params: dict[str, Any],
    rng: random.Random,
) -> tuple[list[dict[str, Any]], str]:
    """Apply 4/8-bar drum phrasing: bar-4 micro-variation, bar-7 tension drop, and phrase-end fill."""
    raw_fill = params.get("fill_style", "auto")
    if params.get("fill_last_bar") is False:
        raw_fill = "none"
    fill_style = str(raw_fill).strip().lower()
    if fill_style == "none" or bpb < 3.0:
        return notes, "none"

    n_bars = max(1, int(math.ceil(total_beats / bpb)))
    if n_bars < 2:
        return notes, "none"

    phrase_bars = max(2, int(params.get("phrase_bars", 8 if n_bars >= 8 else 4)))
    chosen_fill = fill_style if fill_style in _FILL_STYLES else rng.choice(_FILL_STYLES)

    kick = drum_map["kick"]
    snare = drum_map["snare"]
    rim = drum_map["rim"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]
    perc = drum_map.get("perc")
    hat_pitches = {chh, ohh}

    out = list(notes)
    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        pos_in_phrase = bar_idx % phrase_bars

        # Mid-phrase micro-variation (bar 4 of an 8-bar phrase)
        if phrase_bars >= 8 and pos_in_phrase == 3:
            pick_t = bar_start + bpb - 0.5
            extra_hat = _make_note(ohh, pick_t, 0.25, 76.0 + rng.uniform(-4.0, 4.0), total_beats=total_beats)
            if extra_hat:
                out.append(extra_hat)
            ghost_p = rim if rng.random() < 0.5 else snare
            extra_g = _make_note(ghost_p, bar_start + bpb - 0.25, 0.14, 56.0, total_beats=total_beats, probability=0.85)
            if extra_g:
                out.append(extra_g)

        # Penultimate bar (bar 7 of an 8-bar phrase): subtract trailing hats for breathing anticipation
        if phrase_bars >= 8 and pos_in_phrase == phrase_bars - 2:
            cut_start = bar_start + bpb - 0.5
            cut_end = bar_start + bpb
            out = [
                n
                for n in out
                if not (
                    n["pitch"] in hat_pitches
                    and cut_start - 1e-4 <= n["start_time"] < cut_end - 1e-4
                )
            ]

        # Phrase-end fill (bar 4 of 4-bar, bar 8 of 8-bar, or final bar)
        is_phrase_end = (pos_in_phrase == phrase_bars - 1) or (bar_idx == n_bars - 1)
        if not is_phrase_end:
            continue

        fill_start = bar_start + bpb - 1.0
        fill_end = bar_start + bpb
        if chosen_fill == "beat4_dropout":
            # Drop everything in final 0.75 beats except one sharp pickup hit
            drop_from = bar_start + bpb - 0.75
            out = [n for n in out if not (drop_from - 1e-4 <= n["start_time"] < fill_end - 1e-4)]
            pickup = _make_note(rim, bar_start + bpb - 0.25, 0.16, 92.0, total_beats=total_beats)
            if pickup:
                out.append(pickup)
        elif chosen_fill == "snare_triplet":
            out = [
                n
                for n in out
                if not (n["pitch"] in hat_pitches and fill_start - 1e-4 <= n["start_time"] < fill_end - 1e-4)
            ]
            for k in range(3):
                nf = _make_note(
                    snare,
                    fill_start + k * (1.0 / 3.0),
                    0.2,
                    76.0 + k * 16.0,
                    total_beats=total_beats,
                )
                if nf:
                    out.append(nf)
        elif chosen_fill == "tom_cascade":
            out = [
                n
                for n in out
                if not (n["pitch"] in hat_pitches and fill_start - 1e-4 <= n["start_time"] < fill_end - 1e-4)
            ]
            seq_pitches = (perc, snare, rim, snare) if perc is not None else (rim, snare, rim, snare)
            for k, p_hit in enumerate(seq_pitches):
                nf = _make_note(
                    p_hit,
                    fill_start + k * 0.25,
                    0.18,
                    74.0 + k * 11.0,
                    total_beats=total_beats,
                )
                if nf:
                    out.append(nf)
        elif chosen_fill == "hat_choke":
            out = [
                n
                for n in out
                if not (n["pitch"] in hat_pitches and fill_start - 1e-4 <= n["start_time"] < fill_end - 1e-4)
            ]
            for p_hit, off, dur, vel in (
                (ohh, 0.25, 0.35, 88.0),
                (chh, 0.75, 0.12, 96.0),
                (snare, 0.75, 0.16, 70.0),
            ):
                nf = _make_note(p_hit, fill_start + off, dur, vel, total_beats=total_beats)
                if nf:
                    out.append(nf)
        else:  # kick_stutter
            for p_hit, off, vel in ((kick, 0.5, 102.0), (kick, 0.75, 114.0), (snare, 0.75, 84.0)):
                nf = _make_note(p_hit, fill_start + off, 0.18, vel, total_beats=total_beats)
                if nf:
                    out.append(nf)

    out.sort(key=lambda n: (n["start_time"], n["pitch"]))
    return out, chosen_fill


def _gen_halftime_drums(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    style = str(params.get("style", "dubstep")).strip().lower()
    hat_rate = str(params.get("hat_rate", "1/8")).strip()
    ghost_notes = bool(params.get("ghost_notes", True))
    fill_last_bar = bool(params.get("fill_last_bar", True))
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)

    kick = drum_map["kick"]
    snare = drum_map["snare"]
    rim = drum_map["rim"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]
    crash = drum_map.get("crash")
    hat_step = _RATE_TO_BEATS.get(hat_rate, 0.5)

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))

    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        is_last = bar_idx == n_bars - 1

        if style == "chillstep":
            kick_offsets = [(0.0, 102), (1.75, 76), (3.5, 84)] if bar_idx % 2 == 1 else [(0.0, 104), (3.5, 80)]
            snare_vel = 94.0
        elif style == "future_bass":
            kick_offsets = [(0.0, 114), (1.5, 86), (2.75, 96)] if bar_idx % 2 == 1 else [(0.0, 116), (1.75, 88)]
            snare_vel = 114.0
        else:  # dubstep / melodic_dubstep
            kick_offsets = [(0.0, 118), (3.5, 98)] if bar_idx % 2 == 0 else [(0.0, 118), (1.5, 92), (3.5, 104)]
            snare_vel = 122.0

        for off, vel in kick_offsets:
            if off < bpb:
                n = _make_note(kick, bar_start + off, 0.25, vel, total_beats=total_beats)
                if n:
                    notes.append(n)

        # Beat 3 (offset 2.0 in 0-indexed 4/4) halftime backbeat
        if bpb >= 3.0:
            n_sn = _make_note(snare, bar_start + 2.0, 0.35, snare_vel, total_beats=total_beats)
            if n_sn:
                notes.append(n_sn)
            if style == "chillstep":
                n_rim = _make_note(rim, bar_start + 2.0, 0.25, 78.0, total_beats=total_beats)
                if n_rim:
                    notes.append(n_rim)

        if bar_idx == 0 and crash is not None and style in ("dubstep", "future_bass"):
            n_cr = _make_note(crash, 0.0, 1.0, 96.0, total_beats=total_beats)
            if n_cr:
                notes.append(n_cr)

        if ghost_notes:
            ghost_vel = 44.0 if style == "chillstep" else 52.0
            for g_off in (1.75, 3.75):
                if g_off < bpb:
                    ng = _make_note(
                        snare if style != "chillstep" else rim,
                        bar_start + g_off,
                        0.15,
                        ghost_vel,
                        total_beats=total_beats,
                        probability=0.75,
                    )
                    if ng:
                        notes.append(ng)

        # Hi-hat pulse
        cursor = 0.0
        step_i = 0
        while cursor < bpb - 1e-4:
            is_open = (step_i % 4 == 2) and (bar_idx % 2 == 1) and style != "chillstep"
            base_v = (58.0 if style == "chillstep" else 76.0) if step_i % 2 == 0 else (42.0 if style == "chillstep" else 54.0)
            vel = base_v + rng.uniform(-4.0, 4.0)
            nh = _make_note(
                ohh if is_open else chh,
                bar_start + cursor,
                min(0.22, hat_step * 0.85),
                vel,
                total_beats=total_beats,
                velocity_deviation=4.0,
            )
            if nh:
                notes.append(nh)
            cursor += hat_step
            step_i += 1

        if fill_last_bar and is_last and bpb >= 4.0 and str(params.get("fill_style", "")).strip().lower() == "legacy":
            for k, f_off in enumerate((3.25, 3.5, 3.75)):
                nf = _make_note(
                    snare,
                    bar_start + f_off,
                    0.18,
                    72.0 + k * 14.0,
                    total_beats=total_beats,
                )
                if nf:
                    notes.append(nf)

    notes, applied_fill = _apply_drum_phrase_fills(
        notes, total_beats=total_beats, bpb=bpb, drum_map=drum_map, params=params, rng=rng
    )
    return notes, {"style": style, "hat_rate": hat_rate, "fill_style": applied_fill, "seed_used": seed}


def _gen_trap_hats(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    base_rate = str(params.get("base_rate", "1/8")).strip()
    roll_density = max(0.0, min(1.0, float(params.get("roll_density", 0.5))))
    pitch_drops = bool(params.get("pitch_drops", False))
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)

    hat_pitch = parse_pitch(params.get("hat_pitch", drum_map["closed_hat"]))
    base_step = _RATE_TO_BEATS.get(base_rate, 0.5)
    raw_rolls = params.get("roll_subdivisions", ("1/16", "1/16T", "1/32"))
    roll_choices = [
        _RATE_TO_BEATS.get(str(r), 0.25)
        for r in (raw_rolls or ())
    ]
    if not roll_choices:
        roll_choices = [0.25]
    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))

    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        roll_windows: list[tuple[float, float, float]] = []
        if roll_density > 0.0:
            if bpb >= 4.0:
                roll_windows.append((3.0, 3.5, roll_choices[0]))
            if roll_density >= 0.45 and bpb >= 4.0:
                roll_windows.append((1.5, 2.0, roll_choices[min(1, len(roll_choices) - 1)]))
            if roll_density >= 0.75 and bpb >= 4.0 and bar_idx % 2 == 1:
                roll_windows.append((3.5, 4.0, roll_choices[-1]))

        cursor = 0.0
        while cursor < bpb - 1e-4:
            in_roll = any(s <= cursor < e - 1e-4 for s, e, _ in roll_windows)
            if not in_roll:
                vel = 82.0 if abs(cursor % 1.0) < 0.05 else 62.0
                nh = _make_note(
                    hat_pitch,
                    bar_start + cursor,
                    min(0.2, base_step * 0.8),
                    vel + rng.uniform(-5.0, 5.0),
                    total_beats=total_beats,
                    velocity_deviation=5.0,
                )
                if nh:
                    notes.append(nh)
            cursor += base_step

        for w_idx, (w_start, w_end, r_step) in enumerate(roll_windows):
            span = w_end - w_start
            n_sub = max(2, int(round(span / r_step)))
            dt = span / n_sub
            pitch_shift = (-2 if w_idx % 2 == 1 else -1) if pitch_drops else 0
            for k in range(n_sub):
                frac = k / max(1, n_sub - 1)
                vel = 52.0 + 46.0 * frac if w_idx % 2 == 0 else 94.0 - 38.0 * frac
                nh = _make_note(
                    hat_pitch + pitch_shift,
                    bar_start + w_start + k * dt,
                    max(0.03125, dt * 0.8),
                    vel,
                    total_beats=total_beats,
                    probability=0.92,
                )
                if nh:
                    notes.append(nh)

    return notes, {
        "base_rate": base_rate,
        "roll_density": roll_density,
        "pitch_drops": pitch_drops,
        "seed_used": seed,
    }


def _gen_buildup_snare_roll(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    snare = parse_pitch(params.get("snare_pitch", drum_map["snare"]))
    kick = drum_map["kick"]
    gap = max(0.0, min(total_beats * 0.25, float(params.get("pre_drop_gap_beats", 0.5))))
    start_vel = float(params.get("start_velocity", 52.0))
    end_vel = float(params.get("end_velocity", 124.0))
    include_kick = bool(params.get("include_kick_pulse", False))
    pitch_ramp = float(params.get("pitch_ramp_semitones", 0.0))
    pitch_ramp_start = max(0.0, min(0.9, float(params.get("pitch_ramp_start_fraction", 0.0))))
    pitch_ramp_curve = str(params.get("pitch_ramp_curve", "exp")).strip().lower()

    active_end = max(0.5, total_beats - gap)
    phases = (
        (0.0, 0.25 * active_end, 1.0),
        (0.25 * active_end, 0.55 * active_end, 0.5),
        (0.55 * active_end, 0.80 * active_end, 0.25),
        (0.80 * active_end, active_end, 0.125),
    )

    notes: list[dict[str, Any]] = []
    for p_start, p_end, step in phases:
        t = p_start
        while t < p_end - 1e-4:
            frac = min(1.0, t / active_end)
            vel = start_vel + (end_vel - start_vel) * (frac ** 1.35)
            note_pitch = snare
            if abs(pitch_ramp) > 1e-4 and frac >= pitch_ramp_start:
                r_frac = (frac - pitch_ramp_start) / max(1e-4, 1.0 - pitch_ramp_start)
                r_eased = (r_frac * r_frac) if pitch_ramp_curve == "exp" else r_frac
                note_pitch = max(0, min(127, int(round(snare + pitch_ramp * r_eased))))
            ns = _make_note(
                note_pitch,
                t,
                max(0.03125, step * 0.8),
                vel,
                total_beats=total_beats,
            )
            if ns:
                notes.append(ns)
            t += step

    if include_kick:
        t = 0.0
        while t < active_end - 1e-4:
            nk = _make_note(kick, t, 0.25, 108.0, total_beats=total_beats)
            if nk:
                notes.append(nk)
            t += 1.0

    return notes, {
        "snare_pitch": snare,
        "pitch_ramp_semitones": pitch_ramp,
        "pre_drop_gap_beats": gap,
        "active_beats": round(active_end, 3),
    }


def _voice_supersaw_chord(
    chord: dict[str, Any],
    *,
    voicing_width: str,
    include_bass_octave: bool,
    prev_top: int | None,
) -> list[int]:
    pitches = sorted(chord["pitches"])
    if not pitches:
        return []
    voiced: list[int] = []
    if include_bass_octave:
        voiced.append(max(24, chord["bass_pitch"] - 12))
    voiced.extend(pitches)
    if voicing_width == "wide":
        # Add upper octave shimmer on root & 5th/3rd without muddying low end
        for p in pitches[:3]:
            hi = p + 12
            if hi <= 88:
                voiced.append(hi)
    voiced = sorted(set(voiced))
    if prev_top is not None and len(voiced) >= 3:
        while max(voiced) - prev_top > 7 and min(voiced) >= 52:
            voiced = [p - 12 for p in voiced]
        while prev_top - max(voiced) > 7 and max(voiced) <= 76:
            voiced = [p + 12 for p in voiced]
    return sorted(set(max(24, min(108, p)) for p in voiced))


def _gen_supersaw_chords(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    root_note: int | str | None,
    scale_name: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rhythm = str(params.get("rhythm", "future_bass_stabs")).strip().lower()
    voicing_style = str(params.get("voicing_style", params.get("voicing_width", "wide"))).strip().lower()
    include_bass_octave = bool(params.get("include_bass_octave", False))
    base_vel = float(params.get("velocity", 92.0))
    gap = max(0.0, min(total_beats * 0.5, float(params.get("pre_drop_gap_beats", 0.0))))
    active_end = max(0.25, total_beats - gap)

    reg_raw = params.get("register")
    if isinstance(reg_raw, (list, tuple)) and len(reg_raw) == 2:
        register = (int(reg_raw[0]), int(reg_raw[1]))
    else:
        register = (48, 76)

    timeline = _resolve_chord_timeline(
        params,
        length_bars=total_beats / bpb,
        bpb=bpb,
        root_note=root_note,
        scale_name=scale_name,
    )

    # Solve globally smooth voice-leading across all chord segments via Viterbi DP
    chords_seq = [seg["chord"] for seg in timeline]
    voiced_seq = voice_lead_progression(
        chords_seq,
        voicing_style=voicing_style,
        register=register,
        include_bass_octave=include_bass_octave,
    )

    notes: list[dict[str, Any]] = []
    for seg, voiced in zip(timeline, voiced_seq, strict=False):
        s_b = seg["start_beat"]
        e_b = seg["end_beat"]
        if s_b >= active_end - 1e-4:
            break
        span = e_b - s_b

        hits: list[tuple[float, float, float]] = []
        if rhythm in ("sustain", "chillstep_pad", "lofi_pad"):
            hits.append((s_b, max(0.25, span - 0.05), base_vel - (8.0 if rhythm != "sustain" else 0.0)))
        elif rhythm == "lofi_keys":
            # Warm jazzy re-articulation on beat 1 and anticipated beat 3.5, repeating per bar on multi-bar chords
            cursor_b = 0.0
            while cursor_b < span - 0.1:
                bar_span = min(bpb, span - cursor_b)
                hits.append((s_b + cursor_b, min(2.4, max(0.5, bar_span - 0.05)), base_vel - 6.0))
                if bar_span >= 3.5:
                    hits.append((s_b + cursor_b + 2.5, max(0.4, bar_span - 2.55), base_vel - 14.0))
                cursor_b += bpb
        elif rhythm == "melodic_dubstep_swell":
            half = span * 0.5
            hits.append((s_b, max(0.25, half - 0.1), base_vel))
            if span >= 2.0:
                hits.append((s_b + half, max(0.25, span - half - 0.1), base_vel * 0.92))
        elif rhythm == "house_stabs":
            # Classic offbeat/syncopated house stab pattern, repeating per bar on multi-bar chords
            rel_hits = [(0.0, 0.5, 1.0), (0.75, 0.5, 0.9), (1.5, 0.5, 0.95), (2.75, 0.5, 0.88), (3.5, 0.45, 0.92)]
            cursor_b = 0.0
            while cursor_b < span - 0.1:
                for r_off, r_dur, v_mul in rel_hits:
                    t_hit = cursor_b + r_off
                    if t_hit < span - 0.1:
                        hits.append((s_b + t_hit, min(r_dur, span - t_hit), base_vel * v_mul))
                cursor_b += bpb
        else:  # future_bass_stabs
            pattern_offsets = [(0.0, 0.75, 1.0), (0.75, 0.5, 0.88), (1.5, 0.75, 0.96), (2.5, 0.75, 0.92), (3.25, 0.6, 0.9)]
            cursor_b = 0.0
            while cursor_b < span - 0.1:
                for p_off, p_dur, v_mul in pattern_offsets:
                    t_hit = cursor_b + p_off
                    if t_hit < span - 0.1:
                        hits.append((s_b + t_hit, min(p_dur, span - t_hit), base_vel * v_mul))
                cursor_b += bpb

        for t_hit, dur, vel in hits:
            if t_hit >= active_end - 1e-4:
                continue
            clipped_dur = min(dur, active_end - t_hit)
            if clipped_dur < 0.03125:
                continue
            for p in voiced:
                n = _make_note(p, t_hit, clipped_dur, vel, total_beats=active_end)
                if n:
                    notes.append(n)

    vl_moves = []
    for a, b in zip(voiced_seq, voiced_seq[1:], strict=False):
        k = min(len(a), len(b))
        if k > 0:
            vl_moves.append(sum(abs(x - y) for x, y in zip(a[-k:], b[-k:], strict=False)) / float(k))

    return notes, {
        "rhythm": rhythm,
        "voicing_width": voicing_style,
        "voicing_style": voicing_style,
        "chord_segments": len(timeline),
        "chord_symbols": [seg["chord"]["symbol"] for seg in timeline],
        "avg_voice_leading_semitones": round(sum(vl_moves) / len(vl_moves), 2) if vl_moves else 0.0,
        "pre_drop_gap_beats": gap,
    }


def _gen_arpeggio(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    root_note: int | str | None,
    scale_name: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pattern = str(params.get("pattern", "up")).strip().lower()
    rate = str(params.get("rate", "1/16")).strip()
    octaves = max(1, min(3, int(params.get("octaves", 2))))
    gate = max(0.15, min(1.0, float(params.get("gate", 0.75))))
    accent_every = max(1, int(params.get("accent_every", 4)))
    base_vel = float(params.get("velocity", 88.0))
    gap = max(0.0, min(total_beats * 0.5, float(params.get("pre_drop_gap_beats", 0.0))))
    active_end = max(0.25, total_beats - gap)
    step = _RATE_TO_BEATS.get(rate, 0.25)

    timeline = _resolve_chord_timeline(
        params,
        length_bars=total_beats / bpb,
        bpb=bpb,
        root_note=root_note,
        scale_name=scale_name,
    )

    notes: list[dict[str, Any]] = []
    for seg in timeline:
        s_b = seg["start_beat"]
        e_b = min(seg["end_beat"], active_end)
        if s_b >= active_end - 1e-4 or e_b <= s_b:
            break
        ch = seg["chord"]
        if pattern == "octave_bass":
            low_root = ch["bass_pitch"]
            while low_root > 43:  # keep rolling bass in F1..G2 pocket
                low_root -= 12
            pool = [max(24, low_root), min(108, max(24, low_root) + 12)]
        else:
            base_pitches = sorted(ch["pitches"])
            pool = []
            for oc in range(octaves):
                for p in base_pitches:
                    cand = p + 12 * oc
                    if 0 <= cand <= 127:
                        pool.append(cand)
            if not pool:
                continue
            if pattern == "down":
                pool = list(reversed(pool))
            elif pattern == "up_down" and len(pool) > 2:
                pool = pool + list(reversed(pool[1:-1]))
            elif pattern == "down_up" and len(pool) > 2:
                rev = list(reversed(pool))
                pool = rev + list(reversed(rev[1:-1]))

        t = s_b
        idx = 0
        while t < e_b - 1e-4:
            if pattern == "chord_pulse":
                vel = base_vel + (10.0 if idx % accent_every == 0 else -6.0)
                for p in ch["pitches"]:
                    n = _make_note(p, t, min(step * gate, e_b - t), vel, total_beats=active_end)
                    if n:
                        notes.append(n)
            else:
                p = pool[idx % len(pool)]
                vel = base_vel + (10.0 if idx % accent_every == 0 else -5.0)
                n = _make_note(p, t, min(step * gate, e_b - t), vel, total_beats=active_end)
                if n:
                    notes.append(n)
            t += step
            idx += 1

    return notes, {
        "pattern": pattern,
        "rate": rate,
        "octaves": octaves,
        "pre_drop_gap_beats": gap,
    }


def _gen_riser(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    root_note: int | str | None,
    scale_name: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    style = str(params.get("style", "sustained_sweep")).strip().lower()
    gap = max(0.0, min(total_beats * 0.25, float(params.get("pre_drop_gap_beats", 0.5))))
    base_vel = float(params.get("velocity", 96.0))
    impact_bar1 = bool(params.get("impact_bar1", False))

    if "root_pitch" in params and params["root_pitch"] is not None:
        root_pitch = parse_pitch(params["root_pitch"])
    else:
        pc = parse_root_note(root_note) if root_note is not None else 5
        root_pitch = 48 + pc

    active_end = max(0.5, total_beats - gap)
    notes: list[dict[str, Any]] = []

    if style == "sustained_sweep":
        n = _make_note(root_pitch, 0.0, active_end, base_vel, total_beats=total_beats)
        if n:
            notes.append(n)
    elif style == "octave_riser":
        # Sustained root drone + ascending harmonic tension layers (5th, octave, 2nd octave)
        layers = [
            (0.0, root_pitch, base_vel * 0.85),
            (active_end * 0.25, min(108, root_pitch + 7), base_vel * 0.90),
            (active_end * 0.50, min(108, root_pitch + 12), base_vel * 0.96),
            (active_end * 0.75, min(108, root_pitch + 24), base_vel),
        ]
        for start_t, p, vel in layers:
            if start_t < active_end - 0.05:
                n = _make_note(p, start_t, active_end - start_t, vel, total_beats=total_beats)
                if n:
                    notes.append(n)
    elif style == "scale_climb":
        pc = parse_root_note(root_note) if root_note is not None else (root_pitch % 12)
        canon = canonical_scale_name(scale_name) if scale_name else "Minor"
        allowed = scale_pitch_classes(pc, canon)
        scale_pitches = [p for p in range(root_pitch, min(108, root_pitch + 30)) if (p % 12) in allowed]
        n_steps = max(2, int(round(active_end)))
        dt = active_end / n_steps
        for i in range(n_steps):
            p = scale_pitches[min(i, len(scale_pitches) - 1)]
            vel = 60.0 + (base_vel - 60.0) * (i / max(1, n_steps - 1))
            n = _make_note(p, i * dt, dt * 0.95, vel, total_beats=total_beats)
            if n:
                notes.append(n)
    else:  # chromatic_climb
        n_steps = max(4, int(round(active_end * 2)))
        dt = active_end / n_steps
        for i in range(n_steps):
            p = min(108, root_pitch + i)
            vel = 58.0 + (base_vel - 58.0) * (i / max(1, n_steps - 1))
            n = _make_note(p, i * dt, dt * 0.95, vel, total_beats=total_beats)
            if n:
                notes.append(n)

    if impact_bar1:
        ni = _make_note(max(24, root_pitch - 12), 0.0, min(2.0, total_beats), 112.0, total_beats=total_beats)
        if ni:
            notes.append(ni)

    return notes, {
        "style": style,
        "root_pitch": root_pitch,
        "pre_drop_gap_beats": gap,
        "active_beats": round(active_end, 3),
    }


def _gen_four_on_floor_drums(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    style = str(params.get("style", "deep_house")).strip().lower()
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)

    kick = drum_map["kick"]
    clap = drum_map["clap"] if style != "synthwave" else drum_map["snare"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]
    perc = drum_map.get("perc")

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))
    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        n_beats = max(1, int(round(bpb)))
        for b in range(n_beats):
            # 4-on-the-floor kick
            nk = _make_note(kick, bar_start + b, 0.25, 112.0 if style != "deep_house" else 104.0, total_beats=total_beats)
            if nk:
                notes.append(nk)
            # Backbeat clap/snare on beats 2 & 4 (indices 1 & 3)
            if b % 2 == 1:
                nc = _make_note(clap, bar_start + b, 0.28, 102.0 if style == "synthwave" else 94.0, total_beats=total_beats)
                if nc:
                    notes.append(nc)
            # Offbeat open hat
            noh = _make_note(ohh, bar_start + b + 0.5, 0.3, 82.0 if style != "melodic_techno" else 88.0, total_beats=total_beats)
            if noh:
                notes.append(noh)

        # 16th-note shakers / closed hats
        cursor = 0.0
        step_i = 0
        while cursor < bpb - 1e-4:
            if abs((cursor % 1.0) - 0.5) > 0.05:
                vel = 64.0 if step_i % 2 == 0 else 44.0
                if style == "synthwave" and step_i % 2 == 1:
                    cursor += 0.25
                    step_i += 1
                    continue
                nch = _make_note(chh, bar_start + cursor, 0.15, vel + rng.uniform(-4.0, 4.0), total_beats=total_beats)
                if nch:
                    notes.append(nch)
            cursor += 0.25
            step_i += 1

        if style == "deep_house" and perc is not None:
            for p_off in (1.75, 3.25):
                if p_off < bpb:
                    np_n = _make_note(perc, bar_start + p_off, 0.18, 66.0, total_beats=total_beats, probability=0.8)
                    if np_n:
                        notes.append(np_n)

    notes, applied_fill = _apply_drum_phrase_fills(
        notes, total_beats=total_beats, bpb=bpb, drum_map=drum_map, params=params, rng=rng
    )
    return notes, {"style": style, "fill_style": applied_fill, "seed_used": seed}


def _gen_ukg_2step_drums(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    kick = drum_map["kick"]
    snare = drum_map["snare"]
    rim = drum_map["rim"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))
    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        # Signature 2-step kick: beat 1 and syncopated 2.75 / 3.5 (skipping beat 3 downbeat)
        kick_hits = [(0.0, 110.0), (2.75, 96.0)] if bar_idx % 2 == 0 else [(0.0, 110.0), (2.5, 94.0), (3.75, 86.0)]
        for k_off, vel in kick_hits:
            if k_off < bpb:
                nk = _make_note(kick, bar_start + k_off, 0.22, vel, total_beats=total_beats)
                if nk:
                    notes.append(nk)

        for s_off in (1.0, 3.0):
            if s_off < bpb:
                ns = _make_note(snare, bar_start + s_off, 0.25, 102.0, total_beats=total_beats)
                if ns:
                    notes.append(ns)
        for g_off in (1.75, 3.5):
            if g_off < bpb:
                nr = _make_note(rim, bar_start + g_off, 0.15, 62.0, total_beats=total_beats, probability=0.82)
                if nr:
                    notes.append(nr)

        # Skippy UKG 16th hats
        hat_pattern = (0.0, 0.5, 0.75, 1.0, 1.5, 1.75, 2.0, 2.5, 2.75, 3.25, 3.5, 3.75)
        for h_off in hat_pattern:
            if h_off >= bpb:
                continue
            is_open = h_off in (0.5, 2.5)
            vel = 80.0 if is_open else (70.0 if h_off % 1.0 == 0.0 else 52.0)
            nh = _make_note(
                ohh if is_open else chh,
                bar_start + h_off,
                0.22 if is_open else 0.14,
                vel + rng.uniform(-5.0, 5.0),
                total_beats=total_beats,
                velocity_deviation=5.0,
            )
            if nh:
                notes.append(nh)

    notes, applied_fill = _apply_drum_phrase_fills(
        notes, total_beats=total_beats, bpb=bpb, drum_map=drum_map, params=params, rng=rng
    )
    return notes, {"style": "ukg_2step", "fill_style": applied_fill, "seed_used": seed}


def _gen_dnb_break_drums(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    include_ride = bool(params.get("include_ride", True))
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    kick = drum_map["kick"]
    snare = drum_map["snare"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]
    ride = drum_map.get("ride")

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))
    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        for k_off, vel in ((0.0, 114.0), (2.5, 108.0)):
            if k_off < bpb:
                nk = _make_note(kick, bar_start + k_off, 0.22, vel, total_beats=total_beats)
                if nk:
                    notes.append(nk)
        for s_off in (1.0, 3.0):
            if s_off < bpb:
                ns = _make_note(snare, bar_start + s_off, 0.22, 116.0, total_beats=total_beats)
                if ns:
                    notes.append(ns)
        for g_off in (1.75, 2.25, 3.75):
            if g_off < bpb:
                ng = _make_note(snare, bar_start + g_off, 0.12, 48.0, total_beats=total_beats, probability=0.85)
                if ng:
                    notes.append(ng)

        cursor = 0.0
        step_i = 0
        while cursor < bpb - 1e-4:
            is_ohh = abs(cursor - 3.5) < 0.05
            vel = 78.0 if step_i % 2 == 0 else 50.0
            nh = _make_note(
                ohh if is_ohh else chh,
                bar_start + cursor,
                0.18 if is_ohh else 0.12,
                vel + rng.uniform(-4.0, 4.0),
                total_beats=total_beats,
                velocity_deviation=4.0,
            )
            if nh:
                notes.append(nh)
            if include_ride and ride is not None and step_i % 2 == 0:
                nr = _make_note(ride, bar_start + cursor, 0.25, 62.0 if step_i % 4 == 0 else 48.0, total_beats=total_beats)
                if nr:
                    notes.append(nr)
            cursor += 0.25
            step_i += 1

    notes, applied_fill = _apply_drum_phrase_fills(
        notes, total_beats=total_beats, bpb=bpb, drum_map=drum_map, params=params, rng=rng
    )
    return notes, {"style": "liquid_dnb", "include_ride": include_ride, "fill_style": applied_fill, "seed_used": seed}


def _gen_boombap_drums(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    drum_map: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Dusty Lo-fi Hip-Hop / Boom-Bap Dilla pocket drum generator."""
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    hat_rate = str(params.get("hat_rate", "1/8")).strip()
    hat_step = _RATE_TO_BEATS.get(hat_rate, 0.5)
    ghost_notes = bool(params.get("ghost_notes", True))

    kick = drum_map["kick"]
    snare = drum_map["snare"]
    rim = drum_map["rim"]
    chh = drum_map["closed_hat"]
    ohh = drum_map["open_hat"]

    kick_variants = (
        ((0.0, 106.0), (1.75, 76.0), (2.5, 96.0)),
        ((0.0, 108.0), (2.5, 98.0), (3.25, 74.0)),
        ((0.0, 106.0), (1.5, 82.0), (2.75, 92.0)),
    )
    base_k_a = rng.choice(kick_variants)
    base_k_b = rng.choice(kick_variants)

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))
    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        k_hits = base_k_a if bar_idx % 2 == 0 else base_k_b
        for k_off, vel in k_hits:
            if k_off < bpb:
                nk = _make_note(kick, bar_start + k_off, 0.25, vel + rng.uniform(-3.0, 3.0), total_beats=total_beats)
                if nk:
                    notes.append(nk)

        # Backbeat snare + subtle rimshot on beats 2 & 4
        for s_off in (1.0, 3.0):
            if s_off < bpb:
                ns = _make_note(snare, bar_start + s_off, 0.25, 92.0 + rng.uniform(-4.0, 4.0), total_beats=total_beats)
                if ns:
                    notes.append(ns)
                if rim != snare:
                    nr = _make_note(rim, bar_start + s_off, 0.2, 62.0, total_beats=total_beats, probability=0.7)
                    if nr:
                        notes.append(nr)

        if ghost_notes:
            for g_off in (0.75, 2.25, 3.75):
                if g_off < bpb:
                    ng = _make_note(
                        snare if g_off != 2.25 else rim,
                        bar_start + g_off,
                        0.14,
                        44.0 + rng.uniform(-4.0, 4.0),
                        total_beats=total_beats,
                        probability=0.68,
                    )
                    if ng:
                        notes.append(ng)

        cursor = 0.0
        step_i = 0
        while cursor < bpb - 1e-4:
            is_open = (bar_idx % 2 == 1) and abs(cursor - 3.5) < 0.05
            base_v = 74.0 if step_i % 2 == 0 else 50.0
            nh = _make_note(
                ohh if is_open else chh,
                bar_start + cursor,
                0.22 if is_open else min(0.18, hat_step * 0.8),
                base_v + rng.uniform(-5.0, 5.0),
                total_beats=total_beats,
                velocity_deviation=5.0,
            )
            if nh:
                notes.append(nh)
            cursor += hat_step
            step_i += 1

    notes, applied_fill = _apply_drum_phrase_fills(
        notes, total_beats=total_beats, bpb=bpb, drum_map=drum_map, params=params, rng=rng
    )
    return notes, {"style": "boombap", "hat_rate": hat_rate, "fill_style": applied_fill, "seed_used": seed}


def _gen_ear_candy(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    root_note: int | str | None,
    scale_name: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate sparse phrase-boundary ear-candy accents (downbeat impact, bar-4/8 shimmer/pickup)."""
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    density = max(0.1, min(1.0, float(params.get("density", 0.5))))
    prob = max(0.2, min(1.0, float(params.get("probability", 0.85))))
    base_vel = float(params.get("velocity", 84.0))

    root_pc = parse_root_note(root_note) if root_note is not None else 5
    canon_scale = canonical_scale_name(scale_name) if scale_name else "Minor"
    allowed = scale_pitch_classes(root_pc, canon_scale)
    high_tones = [p for p in range(60, 86) if (p % 12) in allowed]
    if not high_tones:
        high_tones = [60 + root_pc, 67 + root_pc, 72 + root_pc]
    root_hi = next((p for p in high_tones if p % 12 == root_pc), high_tones[0])

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(total_beats / bpb)))

    # Bar 1 downbeat impact/bell shimmer
    n0 = _make_note(root_hi, 0.0, min(2.0, total_beats), base_vel, total_beats=total_beats, probability=1.0)
    if n0:
        notes.append(n0)

    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        # Bar 4 / Bar 8 turnaround sparkle & reverse-pickup accents
        if (bar_idx + 1) % 4 == 0 and bpb >= 3.0:
            pickup_count = 3 if density >= 0.6 else 2
            pool = rng.sample(high_tones, k=min(pickup_count, len(high_tones)))
            for k, p in enumerate(sorted(pool)):
                off = bpb - 0.25 * (pickup_count - k)
                ne = _make_note(
                    p,
                    bar_start + off,
                    0.35,
                    base_vel - 14.0 + k * 7.0,
                    total_beats=total_beats,
                    probability=prob,
                    velocity_deviation=5.0,
                )
                if ne:
                    notes.append(ne)
        elif density >= 0.55 and bar_idx % 2 == 1 and bpb >= 3.0:
            # Subtle mid-phrase vocal/bell answer on beat 3.5
            p = rng.choice(high_tones)
            ne = _make_note(
                p,
                bar_start + bpb - 0.5,
                0.45,
                base_vel - 18.0,
                total_beats=total_beats,
                probability=prob * 0.85,
                velocity_deviation=6.0,
            )
            if ne:
                notes.append(ne)

    return notes, {"density": density, "probability": prob, "seed_used": seed}


def generate_pattern(
    pattern_type: str,
    *,
    length_bars: float = 4.0,
    sig_num: int = 4,
    sig_den: int = 4,
    root_note: int | str | None = None,
    scale_name: str | None = None,
    params: dict[str, Any] | None = None,
    pads: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate deterministic MIDI notes for modern electronic production patterns."""
    ptype = str(pattern_type).strip().lower()
    if ptype not in PATTERN_TYPES:
        raise ValueError(
            f"Unsupported pattern_type {pattern_type!r}. Choose from: {', '.join(PATTERN_TYPES)}"
        )

    cfg = dict(params or {})
    bpb = beats_per_bar(sig_num, sig_den)
    total_beats = max(0.25, float(length_bars) * bpb)

    if ptype in DRUM_PATTERN_TYPES:
        drum_map, drum_source = infer_drum_map_from_pads(pads, overrides=cfg.get("drum_map"))
        if ptype == "halftime_drums":
            notes, meta = _gen_halftime_drums(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        elif ptype == "trap_hats":
            notes, meta = _gen_trap_hats(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        elif ptype == "buildup_snare_roll":
            notes, meta = _gen_buildup_snare_roll(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        elif ptype == "four_on_floor_drums":
            notes, meta = _gen_four_on_floor_drums(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        elif ptype == "ukg_2step_drums":
            notes, meta = _gen_ukg_2step_drums(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        elif ptype == "boombap_drums":
            notes, meta = _gen_boombap_drums(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        else:  # dnb_break_drums
            notes, meta = _gen_dnb_break_drums(total_beats=total_beats, bpb=bpb, params=cfg, drum_map=drum_map)
        if pads:
            pad_names = {int(p["note"]): str(p.get("name", "")) for p in pads if "note" in p}
            meta = dict(meta)
            meta["matched_pad_names"] = {
                role: f"{pitch} ({pad_names.get(pitch, 'unpopulated')})"
                for role, pitch in drum_map.items()
            }
            skipped = [r for r in ("crash", "ride", "perc") if r not in drum_map]
            if skipped:
                meta["skipped_missing_roles"] = skipped
        if "seed_used" not in meta:
            meta = dict(meta)
            meta["seed_used"] = int(cfg.get("seed", 42))
        return {
            "pattern_type": ptype,
            "is_drum": True,
            "notes": notes,
            "drum_map_used": drum_map,
            "drum_map_source": drum_source,
            "metadata": meta,
        }

    if ptype in ("supersaw_chords", "chords"):
        notes, meta = _gen_supersaw_chords(
            total_beats=total_beats, bpb=bpb, params=cfg, root_note=root_note, scale_name=scale_name
        )
    elif ptype == "arpeggio":
        notes, meta = _gen_arpeggio(
            total_beats=total_beats, bpb=bpb, params=cfg, root_note=root_note, scale_name=scale_name
        )
    elif ptype == "motif":
        timeline = _resolve_chord_timeline(
            cfg, length_bars=length_bars, bpb=bpb, root_note=root_note, scale_name=scale_name
        )
        notes, meta = generate_motif(
            total_beats=total_beats,
            bpb=bpb,
            timeline=timeline,
            root_note=root_note,
            scale_name=scale_name,
            params=cfg,
        )
    elif ptype == "bassline":
        timeline = _resolve_chord_timeline(
            cfg, length_bars=length_bars, bpb=bpb, root_note=root_note, scale_name=scale_name
        )
        notes, meta = generate_bassline(
            total_beats=total_beats,
            bpb=bpb,
            timeline=timeline,
            root_note=root_note,
            scale_name=scale_name,
            params=cfg,
        )
    elif ptype == "ear_candy":
        notes, meta = _gen_ear_candy(
            total_beats=total_beats, bpb=bpb, params=cfg, root_note=root_note, scale_name=scale_name
        )
    else:  # riser
        notes, meta = _gen_riser(
            total_beats=total_beats, bpb=bpb, params=cfg, root_note=root_note, scale_name=scale_name
        )

    if "seed_used" not in meta:
        meta = dict(meta)
        meta["seed_used"] = int(cfg.get("seed", 42))
    return {
        "pattern_type": ptype,
        "is_drum": False,
        "notes": notes,
        "metadata": meta,
    }
