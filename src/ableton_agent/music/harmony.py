"""Genre-aware harmony engine: weighted progressions, modal color, Viterbi voice-leading, and chord detection."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

from ableton_agent.genres.registry import get_genre_registry
from ableton_agent.music.scales import SCALE_INTERVALS, canonical_scale_name, scale_pitch_classes
from ableton_agent.music.units import SEMITONE_TO_NAME, parse_root_note


@dataclass(frozen=True)
class ProgressionTemplate:
    name: str
    degrees: tuple[int, ...]  # 0-indexed scale degrees
    weight: float = 1.0
    extensions: str = "9th"  # "triad" | "7th" | "9th" | "sus" | "11th"
    pedal_bass: bool = False


# Weighted idiomatic progressions per canonical genre key (migrated to genres/*.yaml in P3)
GENRE_PROGRESSIONS: dict[str, tuple[ProgressionTemplate, ...]] = {
    "lofi_hiphop": (
        ProgressionTemplate("Jazzy ii-V-i-VI", (1, 4, 0, 5), 1.4, "9th"),
        ProgressionTemplate("Nostalgic iv-VII-III-VI", (3, 6, 2, 5), 1.2, "9th"),
        ProgressionTemplate("Chillhop i-iv-VII-III", (0, 3, 6, 2), 1.0, "9th"),
        ProgressionTemplate("Warm VI-VII-i-v", (5, 6, 0, 4), 1.0, "9th"),
        ProgressionTemplate("Neo-Soul ii-V-iii-vi", (1, 4, 2, 5), 1.1, "11th"),
    ),
    "chillstep": (
        ProgressionTemplate("Ethereal i-VI-III-VII", (0, 5, 2, 6), 1.4, "9th"),
        ProgressionTemplate("Floating VI-VII-i-v", (5, 6, 0, 4), 1.2, "9th"),
        ProgressionTemplate("Dreamy i-III-VII-VI", (0, 2, 6, 5), 1.1, "sus"),
        ProgressionTemplate("Melancholic iv-VI-i-VII", (3, 5, 0, 6), 1.0, "9th"),
        ProgressionTemplate("Suspended i-v-VI-III", (0, 4, 5, 2), 0.9, "sus"),
    ),
    "future_bass": (
        ProgressionTemplate("Anthemic IV-V-iii-vi", (3, 4, 2, 5), 1.5, "9th"),
        ProgressionTemplate("Euphoric VI-VII-i-III", (5, 6, 0, 2), 1.3, "9th"),
        ProgressionTemplate("Pop Lift I-V-vi-IV", (0, 4, 5, 3), 1.1, "9th"),
        ProgressionTemplate("Emotional vi-IV-I-V", (5, 3, 0, 4), 1.2, "9th"),
        ProgressionTemplate("Lush ii-IV-I-V", (1, 3, 0, 4), 0.9, "11th"),
    ),
    "dubstep": (
        ProgressionTemplate("Melodic Drop i-VI-III-VII", (0, 5, 2, 6), 1.4, "7th"),
        ProgressionTemplate("Heavy Pedal i-i-VI-VII", (0, 0, 5, 6), 1.2, "triad", pedal_bass=True),
        ProgressionTemplate("Dark Tension i-ii-i-VII", (0, 1, 0, 6), 1.0, "triad"),
        ProgressionTemplate("Epic i-VII-VI-V", (0, 6, 5, 4), 1.1, "7th"),
        ProgressionTemplate("Brooding i-iv-VI-V", (0, 3, 5, 4), 0.9, "7th"),
    ),
    "deep_house": (
        ProgressionTemplate("Deep Vamp i-i-iv-v", (0, 0, 3, 4), 1.3, "9th"),
        ProgressionTemplate("Soulful i-VI-iv-v", (0, 5, 3, 4), 1.2, "9th"),
        ProgressionTemplate("Club Groove i-III-iv-v", (0, 2, 3, 4), 1.0, "7th"),
        ProgressionTemplate("Hypnotic i-VII-VI-VII", (0, 6, 5, 6), 1.1, "9th"),
        ProgressionTemplate("Dorian Lift i-IV-i-VII", (0, 3, 0, 6), 1.0, "9th"),
    ),
    "synthwave": (
        ProgressionTemplate("Outrun i-VI-III-VII", (0, 5, 2, 6), 1.5, "7th"),
        ProgressionTemplate("Retro Drive VI-VII-i-v", (5, 6, 0, 4), 1.3, "7th"),
        ProgressionTemplate("Neon Highway i-VII-VI-VII", (0, 6, 5, 6), 1.2, "sus"),
        ProgressionTemplate("80s Ballad I-vi-IV-V", (0, 5, 3, 4), 1.0, "9th"),
        ProgressionTemplate("Nightcall i-iv-VI-V", (0, 3, 5, 4), 1.1, "7th"),
    ),
    "melodic_techno": (
        ProgressionTemplate("Hypnotic Pedal i-i-i-VII", (0, 0, 0, 6), 1.5, "sus", pedal_bass=True),
        ProgressionTemplate("Afterlife i-VI-i-VII", (0, 5, 0, 6), 1.3, "7th", pedal_bass=True),
        ProgressionTemplate("Dark Lift i-i-VI-v", (0, 0, 5, 4), 1.1, "7th"),
        ProgressionTemplate("Tension i-iv-i-VII", (0, 3, 0, 6), 1.0, "sus"),
        ProgressionTemplate("Epic Build VI-VII-i-i", (5, 6, 0, 0), 1.0, "7th"),
    ),
    "uk_garage": (
        ProgressionTemplate("2-Step Vamp i-iv-i-iv", (0, 3, 0, 3), 1.3, "9th"),
        ProgressionTemplate("London Soul ii-v-i-VI", (1, 4, 0, 5), 1.3, "9th"),
        ProgressionTemplate("Skippy i-VI-iv-v", (0, 5, 3, 4), 1.2, "11th"),
        ProgressionTemplate("Smooth i-VII-VI-v", (0, 6, 5, 4), 1.0, "9th"),
    ),
    "liquid_dnb": (
        ProgressionTemplate("Liquid Euphoria vi-IV-I-V", (5, 3, 0, 4), 1.4, "9th"),
        ProgressionTemplate("Atmospheric i-VI-III-VII", (0, 5, 2, 6), 1.3, "9th"),
        ProgressionTemplate("Rolling Jazz ii-V-I-vi", (1, 4, 0, 5), 1.2, "9th"),
        ProgressionTemplate("Sunrise IV-V-vi-iii", (3, 4, 5, 2), 1.1, "9th"),
        ProgressionTemplate("Deep Liquid i-iv-VI-VII", (0, 3, 5, 6), 1.0, "9th"),
    ),
    "ambient": (
        ProgressionTemplate("Open Drift I-IV-I-V", (0, 3, 0, 4), 1.3, "sus", pedal_bass=True),
        ProgressionTemplate("Cinematic i-VI-III-iv", (0, 5, 2, 3), 1.2, "9th"),
        ProgressionTemplate("Lydian Shimmer I-II-vi-V", (0, 1, 5, 4), 1.2, "9th"),
        ProgressionTemplate("Horizon IV-I-vi-V", (3, 0, 5, 4), 1.1, "sus"),
        ProgressionTemplate("Stillness i-III-VI-VII", (0, 2, 5, 6), 1.0, "9th"),
    ),
    "general": (
        ProgressionTemplate("Classic Minor i-VI-III-VII", (0, 5, 2, 6), 1.2, "9th"),
        ProgressionTemplate("Pop I-V-vi-IV", (0, 4, 5, 3), 1.2, "7th"),
        ProgressionTemplate("Jazz ii-V-I-vi", (1, 4, 0, 5), 1.0, "9th"),
        ProgressionTemplate("Uplifting vi-IV-I-V", (5, 3, 0, 4), 1.0, "9th"),
    ),
}

_GENRE_KEY_ALIASES: dict[str, str] = {
    "lofi": "lofi_hiphop",
    "lo_fi": "lofi_hiphop",
    "chillhop": "lofi_hiphop",
    "chill_step": "chillstep",
    "melodic_house": "deep_house",
    "house": "deep_house",
    "outrun": "synthwave",
    "techno": "melodic_techno",
    "ukg": "uk_garage",
    "2step": "uk_garage",
    "dnb": "liquid_dnb",
    "futurebass": "future_bass",
    "melodic_dubstep": "dubstep",
}


def _normalize_genre_key(genre: str | None) -> str:
    return get_genre_registry().resolve_key(genre)


def _get_genre_progressions(genre_key: str) -> tuple[ProgressionTemplate, ...]:
    reg = get_genre_registry()
    spec = reg.genres.get(genre_key) or reg.genres.get("general")
    if spec and spec.progressions:
        return tuple(
            ProgressionTemplate(
                name=p.name,
                degrees=tuple(p.degrees),
                weight=p.weight,
                extensions=p.extensions,
                pedal_bass=p.pedal_bass,
            )
            for p in spec.progressions
        )
    return GENRE_PROGRESSIONS.get(genre_key, GENRE_PROGRESSIONS["general"])


def infer_chord_symbol_from_intervals(
    root_pc: int,
    intervals: tuple[int, ...] | list[int],
    bass_pc: int | None = None,
) -> str:
    """Infer a standard chord symbol (e.g. 'Fm9', 'Dbmaj7/F', 'G7') from root pitch class and intervals."""
    root_name = SEMITONE_TO_NAME[int(root_pc) % 12]
    ivs = sorted({int(iv) for iv in intervals if int(iv) >= 0})
    pcs = {iv % 12 for iv in ivs}
    has_9 = 14 in ivs or 2 in pcs
    has_11 = 17 in ivs or 5 in pcs

    if 4 in pcs and 7 in pcs:
        if 11 in pcs:
            quality = "maj9" if has_9 else "maj7"
        elif 10 in pcs:
            quality = "11" if (has_9 and 17 in ivs) else ("9" if has_9 else "7")
        elif 9 in pcs:
            quality = "6"
        elif has_9:
            quality = "add9"
        else:
            quality = ""
    elif 3 in pcs and 7 in pcs:
        if 10 in pcs:
            quality = "m11" if (has_9 and 17 in ivs) else ("m9" if has_9 else "m7")
        elif 11 in pcs:
            quality = "m(maj7)"
        elif 9 in pcs:
            quality = "m6"
        elif has_9:
            quality = "madd9"
        else:
            quality = "m"
    elif 3 in pcs and 6 in pcs and 7 not in pcs:
        if 10 in pcs:
            quality = "m7b5"
        elif 9 in pcs:
            quality = "dim7"
        else:
            quality = "dim"
    elif 4 in pcs and 8 in pcs and 7 not in pcs:
        if 11 in pcs:
            quality = "maj7#5"
        elif 10 in pcs:
            quality = "7#5"
        else:
            quality = "aug"
    elif 7 in pcs and 5 in pcs and 3 not in pcs and 4 not in pcs:
        quality = "7sus4" if 10 in pcs else "sus4"
    elif 7 in pcs and 2 in pcs and 3 not in pcs and 4 not in pcs:
        quality = "7sus2" if 10 in pcs else "sus2"
    elif 3 in pcs and 10 in pcs:
        quality = "m7"
    elif 4 in pcs and 10 in pcs:
        quality = "7"
    elif 4 in pcs and 11 in pcs:
        quality = "maj7"
    elif 3 in pcs:
        quality = "m"
    elif 4 in pcs:
        quality = ""
    elif 7 in pcs:
        quality = "5"
    elif has_11 and 10 in pcs:
        quality = "7sus4"
    elif has_9:
        quality = "sus2"
    else:
        quality = "5"

    symbol = f"{root_name}{quality}"
    if bass_pc is not None and (int(bass_pc) % 12) != (int(root_pc) % 12):
        symbol = f"{symbol}/{SEMITONE_TO_NAME[int(bass_pc) % 12]}"
    return symbol


def _build_chord_from_scale_degree(
    *,
    root_pc: int,
    scale_intervals: tuple[int, ...],
    allowed_pcs: set[int],
    deg_idx: int,
    extensions: str,
    canon_scale: str,
    pedal_bass_pc: int | None = None,
) -> dict[str, Any]:
    n_scale = len(scale_intervals)
    if canon_scale == "Chromatic":
        deg_offset = (0, 2, 3, 5, 7, 8, 10)[deg_idx % 7]
    else:
        deg_offset = scale_intervals[deg_idx % n_scale]
    chord_root_pc = (root_pc + deg_offset) % 12
    base = 48 + chord_root_pc
    if base > 57:
        base -= 12

    if canon_scale == "Chromatic":
        iv_map = {
            "triad": (0, 3, 7),
            "7th": (0, 3, 7, 10),
            "9th": (0, 3, 7, 10, 14),
            "11th": (0, 3, 7, 10, 14, 17),
            "sus": (0, 2, 7, 10),
        }
        pitches = [base + iv for iv in iv_map.get(extensions, (0, 3, 7, 10))]
    elif n_scale == 7:
        scale_notes = [p for p in range(base, base + 26) if (p % 12) in allowed_pcs]
        if extensions == "sus" and len(scale_notes) >= 5:
            # Root, 2nd (or 4th), 5th, 7th for airy open sound
            pitches = [scale_notes[0], scale_notes[1], scale_notes[4]]
            if len(scale_notes) > 6:
                pitches.append(scale_notes[6])
        elif extensions == "triad" and len(scale_notes) >= 5:
            pitches = [scale_notes[0], scale_notes[2], scale_notes[4]]
        elif extensions == "7th" and len(scale_notes) >= 7:
            pitches = [scale_notes[0], scale_notes[2], scale_notes[4], scale_notes[6]]
        elif extensions == "11th" and len(scale_notes) >= 11:
            pitches = [scale_notes[0], scale_notes[2], scale_notes[4], scale_notes[6], scale_notes[8], scale_notes[10]]
        elif len(scale_notes) >= 9:
            pitches = [scale_notes[0], scale_notes[2], scale_notes[4], scale_notes[6], scale_notes[8]]
        elif len(scale_notes) >= 5:
            pitches = [scale_notes[0], scale_notes[2], scale_notes[4]]
        else:
            pitches = [base, base + 7]
    else:
        scale_notes = [p for p in range(base, base + 26) if (p % 12) in allowed_pcs]
        avail_by_iv = {p - base: p for p in scale_notes if 0 <= p - base <= 24}
        chosen = [base]
        for group in ((3, 4, 5, 2), (7, 6, 8, 5), (10, 11, 9, 12), (14, 15, 16, 17)):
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
        pitches = sorted(chosen)

    intervals = tuple(p - base for p in pitches)
    if pedal_bass_pc is not None:
        bass_pitch = 36 + (pedal_bass_pc % 12)
        if bass_pitch < 33:
            bass_pitch += 12
        bass_pc = pedal_bass_pc % 12
    else:
        bass_pitch = base
        bass_pc = chord_root_pc

    return {
        "symbol": infer_chord_symbol_from_intervals(chord_root_pc, intervals, bass_pc=bass_pc),
        "root_pc": chord_root_pc,
        "bass_pitch": bass_pitch,
        "intervals": intervals,
        "pitches": pitches,
        "is_borrowed": False,
    }


def _apply_modal_color(
    chords: list[dict[str, Any]],
    *,
    root_pc: int,
    canon_scale: str,
    color: float,
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Apply tasteful borrowed chords / secondary dominants when color > 0.2."""
    c = max(0.0, min(1.0, float(color)))
    if c < 0.25 or len(chords) < 3 or canon_scale in ("Minor Pentatonic", "Major Pentatonic", "Whole Tone"):
        return chords

    out = [dict(ch) for ch in chords]
    is_major = canon_scale in ("Major", "Lydian", "Mixolydian")

    # Moderate color (0.25..0.65): modal interchange on penultimate or final chord
    if c >= 0.25:
        target_idx = len(out) - 1 if len(out) >= 4 else len(out) - 2
        if is_major:
            # Borrow iv7 (minor subdominant) or bVIImaj7 from parallel minor
            borrowed_root = (root_pc + (5 if rng.random() < 0.6 else 10)) % 12
            ivs = (0, 3, 7, 10) if borrowed_root == (root_pc + 5) % 12 else (0, 4, 7, 11)
        else:
            # Borrow Dorian IV7/IV9 (major IV) or V7 harmonic dominant on cadence
            if rng.random() < 0.55:
                borrowed_root = (root_pc + 5) % 12
                ivs = (0, 4, 7, 10, 14)
            else:
                borrowed_root = (root_pc + 7) % 12
                ivs = (0, 4, 7, 10)
        base = 48 + borrowed_root
        if base > 57:
            base -= 12
        pitches = [base + iv for iv in ivs]
        out[target_idx] = {
            "symbol": infer_chord_symbol_from_intervals(borrowed_root, ivs),
            "root_pc": borrowed_root,
            "bass_pitch": base,
            "intervals": ivs,
            "pitches": pitches,
            "is_borrowed": True,
        }

    # Rich color (>= 0.7): secondary dominant V7 leading into bar 3 (or tritone sub)
    if c >= 0.70 and len(out) >= 4:
        next_root = int(out[2]["root_pc"])
        if rng.random() < 0.65:
            sec_root = (next_root + 7) % 12  # V7 of chord[2]
            ivs = (0, 4, 7, 10, 14)
        else:
            sec_root = (next_root + 1) % 12  # bII7 tritone substitution
            ivs = (0, 4, 7, 10, 14)
        base = 48 + sec_root
        if base > 57:
            base -= 12
        pitches = [base + iv for iv in ivs]
        out[1] = {
            "symbol": infer_chord_symbol_from_intervals(sec_root, ivs),
            "root_pc": sec_root,
            "bass_pitch": base,
            "intervals": ivs,
            "pitches": pitches,
            "is_borrowed": True,
        }

    return out


# ---------------------------------------------------------------------------
# Viterbi Dynamic-Programming Voice-Leading Solver
# ---------------------------------------------------------------------------


def _candidate_voicings_for_chord(
    chord: dict[str, Any],
    *,
    voicing_style: str,
    register: tuple[int, int],
) -> list[list[int]]:
    """Enumerate musical inversions and spread voicings inside `register`."""
    lo, hi = int(register[0]), int(register[1])
    raw = sorted(chord["pitches"])
    if not raw:
        return []

    # Distinct pitch classes preserving chord priority (root, 3rd, 5th, 7th, 9th)
    pcs: list[int] = []
    for p in raw:
        pc = p % 12
        if pc not in pcs:
            pcs.append(pc)

    style = voicing_style.strip().lower()
    if style == "shell":
        # Keep root, 3rd/sus, and 7th (compact jazz/house shell)
        if len(pcs) >= 4:
            pcs = [pcs[0], pcs[1], pcs[3]]
        elif len(pcs) >= 3:
            pcs = pcs[:3]
    elif style in ("close", "drop2", "lush") and len(pcs) > 4:
        # Keep 4 core voices (drop redundant 5th when 9th is present for pro jazz/neo-soul clarity)
        if len(pcs) >= 5:
            pcs = [pcs[0], pcs[1], pcs[3], pcs[4]]
        else:
            pcs = pcs[:4]

    n = len(pcs)
    candidates: list[list[int]] = []
    seen: set[tuple[int, ...]] = set()

    # Build close-position inversions across octaves, plus drop-2 and open/wide spreads
    for inv in range(n):
        rotated = pcs[inv:] + pcs[:inv]
        for start_oct in range(2, 6):
            voiced: list[int] = []
            cur = start_oct * 12 + rotated[0]
            voiced.append(cur)
            for pc in rotated[1:]:
                nxt = ((cur // 12) * 12) + pc
                while nxt <= cur:
                    nxt += 12
                voiced.append(nxt)
                cur = nxt

            variants = [voiced]
            # Drop-2: lower the second-highest voice by one octave (classic lush keyboard/supersaw spread)
            if len(voiced) >= 4 and style in ("drop2", "lush", "wide"):
                d2 = list(voiced)
                d2[-2] -= 12
                variants.append(sorted(d2))
            # Open triad/7th: lift the 2nd voice an octave for wide transparent pads
            if len(voiced) >= 3 and style in ("lush", "wide"):
                op = list(voiced)
                op[1] += 12
                variants.append(sorted(op))

            for v in variants:
                if v[0] < lo or v[-1] > hi:
                    continue
                key = tuple(v)
                if key not in seen:
                    seen.add(key)
                    candidates.append(v)

    if not candidates:
        # Fallback: shift original pitches into register
        shifted = list(raw)
        while min(shifted) < lo and max(shifted) + 12 <= 108:
            shifted = [p + 12 for p in shifted]
        while max(shifted) > hi and min(shifted) - 12 >= 24:
            shifted = [p - 12 for p in shifted]
        candidates.append(sorted(set(shifted)))

    return candidates


def _voicing_static_cost(voicing: list[int], target_center: float) -> float:
    """Intrinsic musical quality penalty (low mud, register drift, extreme crowding)."""
    cost = 0.0
    center = sum(voicing) / float(len(voicing))
    cost += 0.18 * abs(center - target_center)
    for a, b in zip(voicing, voicing[1:], strict=False):
        gap = b - a
        # Low-register mud penalty (small intervals below E3 = 52 sound muddy)
        if a < 52 and gap < 5:
            cost += 3.5
        elif a < 55 and gap <= 2:
            cost += 2.5
        # Minor 2nd clash anywhere inside close pad voicings
        if gap == 1:
            cost += 2.2
    return cost


def _voicing_transition_cost(prev: list[int], curr: list[int]) -> float:
    """Voice-leading cost between consecutive chord voicings."""
    k = min(len(prev), len(curr))
    p_slice = prev[-k:]
    c_slice = curr[-k:]
    l1_move = sum(abs(b - a) for a, b in zip(p_slice, c_slice, strict=False)) / float(k)

    prev_set = set(prev)
    curr_set = set(curr)
    common_tones = len(prev_set & curr_set)
    top_leap = abs(curr[-1] - prev[-1])

    # Gentle penalty against parallel fifths/octaves in outer voices
    parallel_pen = 0.0
    if len(prev) >= 2 and len(curr) >= 2:
        prev_outer = (prev[-1] - prev[0]) % 12
        curr_outer = (curr[-1] - curr[0]) % 12
        if prev_outer == curr_outer and prev_outer in (0, 7) and curr[0] != prev[0]:
            parallel_pen = 1.2

    return (1.6 * l1_move) + (0.65 * top_leap) - (1.4 * common_tones) + parallel_pen


def voice_lead_progression(
    chords: list[dict[str, Any]],
    *,
    voicing_style: str = "lush",
    register: tuple[int, int] = (48, 76),
    include_bass_octave: bool = False,
) -> list[list[int]]:
    """Solve globally smoothest voice-leading across `chords` using Viterbi dynamic programming."""
    if not chords:
        return []

    target_center = 0.5 * (register[0] + register[1])
    layers: list[list[list[int]]] = [
        _candidate_voicings_for_chord(ch, voicing_style=voicing_style, register=register)
        for ch in chords
    ]

    # Viterbi DP
    dp: list[list[float]] = []
    back: list[list[int]] = []

    first_costs = [_voicing_static_cost(v, target_center) for v in layers[0]]
    dp.append(first_costs)
    back.append([-1] * len(layers[0]))

    for t in range(1, len(layers)):
        prev_cands = layers[t - 1]
        curr_cands = layers[t]
        prev_dp = dp[t - 1]
        cur_costs: list[float] = []
        cur_back: list[int] = []
        for cv in curr_cands:
            static_c = _voicing_static_cost(cv, target_center)
            best_val = math.inf
            best_idx = 0
            for pi, pv in enumerate(prev_cands):
                val = prev_dp[pi] + _voicing_transition_cost(pv, cv) + static_c
                if val < best_val:
                    best_val = val
                    best_idx = pi
            cur_costs.append(best_val)
            cur_back.append(best_idx)
        dp.append(cur_costs)
        back.append(cur_back)

    # Backtrack optimal path
    best_last = min(range(len(dp[-1])), key=lambda i: dp[-1][i])
    chosen_indices = [0] * len(layers)
    chosen_indices[-1] = best_last
    for t in range(len(layers) - 1, 0, -1):
        chosen_indices[t - 1] = back[t][chosen_indices[t]]

    result: list[list[int]] = []
    style = voicing_style.strip().lower()
    for ch, cands, idx in zip(chords, layers, chosen_indices, strict=False):
        voiced = list(cands[idx])
        if style == "wide":
            # Add upper shimmer doubling root/top octave within safe supersaw ceiling (<= 88)
            for p in voiced[:2]:
                hi_p = p + 12
                if hi_p <= 88 and hi_p not in voiced:
                    voiced.append(hi_p)
        if include_bass_octave:
            low_b = ch["bass_pitch"]
            while low_b >= min(voiced):
                low_b -= 12
            low_b = max(28, low_b)
            if low_b not in voiced:
                voiced.insert(0, low_b)
        result.append(sorted(set(max(24, min(108, p)) for p in voiced)))

    return result


def generate_chord_progression(
    *,
    root_note: int | str | None,
    scale_name: str | None,
    bars: int = 4,
    genre: str | None = None,
    color: float = 0.0,
    voicing_style: str = "lush",
    register: tuple[int, int] = (48, 76),
    include_bass_octave: bool = False,
    progression_index: int | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Generate a genre-weighted, voice-led chord progression with real chord symbols."""
    root_pc = parse_root_note(root_note) if root_note is not None else 5
    canon_scale = canonical_scale_name(scale_name) if scale_name else "Minor"
    scale_intervals = SCALE_INTERVALS[canon_scale]
    allowed_pcs = scale_pitch_classes(root_pc, canon_scale)
    genre_key = _normalize_genre_key(genre)
    templates = _get_genre_progressions(genre_key)
    rng = random.Random(int(seed))

    if progression_index is not None:
        tmpl = templates[int(progression_index) % len(templates)]
    else:
        weights = [t.weight for t in templates]
        tmpl = rng.choices(templates, weights=weights, k=1)[0]

    # Map progression template degrees cleanly into non-7-note scales (avoiding Blues b5 root)
    n_scale = len(scale_intervals)
    count = max(1, int(math.ceil(bars)))
    base_chords: list[dict[str, Any]] = []
    pedal_pc = root_pc if tmpl.pedal_bass else None

    for bar_i in range(count):
        raw_deg = tmpl.degrees[bar_i % len(tmpl.degrees)]
        if canon_scale == "Blues":
            mapped_deg = (0, 2, 4, 5, 1, 2, 5)[raw_deg % 7]
        else:
            mapped_deg = raw_deg % n_scale
        ch = _build_chord_from_scale_degree(
            root_pc=root_pc,
            scale_intervals=scale_intervals,
            allowed_pcs=allowed_pcs,
            deg_idx=mapped_deg,
            extensions=tmpl.extensions,
            canon_scale=canon_scale,
            pedal_bass_pc=pedal_pc,
        )
        base_chords.append(ch)

    colored = _apply_modal_color(
        base_chords,
        root_pc=root_pc,
        canon_scale=canon_scale,
        color=color,
        rng=rng,
    )
    voicings = voice_lead_progression(
        colored,
        voicing_style=voicing_style,
        register=register,
        include_bass_octave=include_bass_octave,
    )

    for ch, vp in zip(colored, voicings, strict=False):
        ch["voiced_pitches"] = vp

    # Average voice-leading movement for diagnostics
    vl_moves = []
    for a, b in zip(voicings, voicings[1:], strict=False):
        k = min(len(a), len(b))
        if k > 0:
            vl_moves.append(sum(abs(x - y) for x, y in zip(a[-k:], b[-k:], strict=False)) / float(k))
    avg_vl = round(sum(vl_moves) / len(vl_moves), 2) if vl_moves else 0.0

    return {
        "genre_key": genre_key,
        "progression_name": tmpl.name,
        "chords": colored,
        "chord_symbols": [c["symbol"] for c in colored],
        "voicing_style": voicing_style,
        "color": round(max(0.0, min(1.0, float(color))), 2),
        "avg_voice_leading_semitones": avg_vl,
        "seed_used": int(seed),
    }


def detect_chords_from_notes(
    notes: list[dict[str, Any]],
    *,
    bpb: float = 4.0,
    length_bars: float | None = None,
) -> list[dict[str, Any]]:
    """Lightweight bar-by-bar chord recognizer from MIDI note dicts (for motif/bassline & musical context)."""
    if not notes:
        return []
    max_end = max(float(n["start_time"]) + float(n.get("duration", 0.25)) for n in notes)
    n_bars = max(1, int(math.ceil(length_bars if length_bars is not None else (max_end / max(0.5, bpb)))))

    segments: list[dict[str, Any]] = []
    for bar_idx in range(n_bars):
        b_start = bar_idx * bpb
        b_end = (bar_idx + 1) * bpb
        active = []
        for n in notes:
            ns = float(n["start_time"])
            nd = float(n.get("duration", 0.25))
            ne = ns + nd
            overlap = min(b_end, ne) - max(b_start, ns)
            if overlap >= min(0.15, nd * 0.5):
                active.append(n)
        if not active:
            continue
        pitches = sorted({int(n["pitch"]) for n in active})
        bass_pitch = pitches[0]
        bass_pc = bass_pitch % 12
        unique_pcs = sorted({p % 12 for p in pitches})

        # Score each pitch class as candidate root (preferring bass_pc + tertian 3rd/5th matches)
        best_root = bass_pc
        best_score = -1.0
        for cand in unique_pcs:
            rel = {(pc - cand) % 12 for pc in unique_pcs}
            score = 0.0
            if 7 in rel:
                score += 2.5
            if 3 in rel or 4 in rel:
                score += 2.2
            if 10 in rel or 11 in rel:
                score += 1.0
            if 2 in rel:
                score += 0.4
            if cand == bass_pc:
                score += 0.8
            if score > best_score:
                best_score = score
                best_root = cand

        rel_ivs = tuple(sorted({(pc - best_root) % 12 for pc in unique_pcs}))
        sym = infer_chord_symbol_from_intervals(best_root, rel_ivs, bass_pc=bass_pc)
        segments.append(
            {
                "start_beat": b_start,
                "end_beat": b_end,
                "chord": {
                    "symbol": sym,
                    "root_pc": best_root,
                    "bass_pitch": bass_pitch,
                    "intervals": rel_ivs,
                    "pitches": pitches,
                },
            }
        )
    return segments
