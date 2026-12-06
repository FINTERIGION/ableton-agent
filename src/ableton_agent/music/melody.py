"""Musical motif development engine and kick-aware pocket bassline generator."""

from __future__ import annotations

import math
import random
from typing import Any

from ableton_agent.music.scales import canonical_scale_name, scale_pitch_classes
from ableton_agent.music.units import parse_root_note


def _clamp_note(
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


def _scale_ladder(allowed_pcs: set[int], lo: int, hi: int) -> list[int]:
    return [p for p in range(lo, hi + 1) if (p % 12) in allowed_pcs]


def _chord_at_beat(timeline: list[dict[str, Any]], beat: float) -> dict[str, Any]:
    for seg in timeline:
        if seg["start_beat"] - 1e-4 <= beat < seg["end_beat"] - 1e-4:
            return seg["chord"]
    return timeline[-1]["chord"]


def _nearest_in_list(target: int, candidates: list[int]) -> int:
    if not candidates:
        return target
    return min(candidates, key=lambda p: (abs(p - target), p))


# Rhythmic motif skeletons in beats within a 1-bar (4-beat) cell: list of (offset, duration, is_strong)
_MOTIF_CELLS: dict[str, tuple[tuple[tuple[float, float, bool], ...], ...]] = {
    "sparse": (
        ((0.0, 0.75, True), (1.5, 0.5, False), (2.0, 1.25, True)),
        ((0.5, 0.5, False), (1.0, 0.75, True), (2.5, 1.0, True)),
        ((0.0, 1.25, True), (2.0, 0.5, True), (2.75, 0.75, False)),
    ),
    "medium": (
        ((0.0, 0.5, True), (0.75, 0.5, False), (1.5, 0.5, False), (2.0, 1.0, True), (3.25, 0.5, False)),
        ((0.0, 0.75, True), (1.0, 0.5, True), (1.75, 0.5, False), (2.5, 0.75, False), (3.5, 0.4, False)),
        ((0.5, 0.5, False), (1.0, 0.5, True), (1.5, 0.5, False), (2.25, 0.75, True), (3.0, 0.75, True)),
    ),
    "active": (
        ((0.0, 0.35, True), (0.5, 0.35, False), (0.75, 0.45, False), (1.5, 0.4, False), (2.0, 0.6, True), (2.75, 0.4, False), (3.25, 0.5, False)),
        ((0.0, 0.5, True), (0.5, 0.25, False), (1.0, 0.5, True), (1.75, 0.4, False), (2.25, 0.45, False), (2.75, 0.45, False), (3.5, 0.4, False)),
    ),
}

# Contour degree-step shapes for a cell (relative scale steps)
_CONTOUR_SHAPES: dict[str, tuple[int, ...]] = {
    "arch": (0, 2, 3, 2, 1, 0, -1),
    "ascend": (0, 1, 2, 3, 4, 3, 5),
    "descend": (4, 3, 2, 1, 0, -1, 0),
    "wave": (0, 2, 1, 3, 2, 0, 1),
    "call_response": (0, 2, 1, 0, 3, 2, 1),
}


def generate_motif(
    *,
    total_beats: float,
    bpb: float,
    timeline: list[dict[str, Any]],
    root_note: int | str | None,
    scale_name: str | None,
    params: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate a memorable, musically developed melodic motif (A - A' - B - A'') locked to chord tones."""
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    contour = str(params.get("contour", "arch")).strip().lower()
    if contour not in _CONTOUR_SHAPES:
        contour = "arch"
    density = max(0.15, min(1.0, float(params.get("density", 0.5))))
    register = str(params.get("register", "high")).strip().lower()
    base_vel = float(params.get("velocity", 88.0))
    gap = max(0.0, min(total_beats * 0.5, float(params.get("pre_drop_gap_beats", 0.0))))
    max_unique_pcs = params.get("max_unique_pcs")  # Optional creative constraint (e.g. 3-note limit)
    active_end = max(0.25, total_beats - gap)

    root_pc = parse_root_note(root_note) if root_note is not None else 5
    canon_scale = canonical_scale_name(scale_name) if scale_name else "Minor"
    allowed_pcs = scale_pitch_classes(root_pc, canon_scale)

    reg_lo, reg_hi = (60, 81) if register == "high" else (53, 74)
    ladder = _scale_ladder(allowed_pcs, reg_lo, reg_hi)
    if not ladder:
        ladder = list(range(reg_lo, reg_hi + 1))

    # Optional creative constraint: limit melody to N expressive pitch classes (e.g. root, 3rd, 5th)
    if max_unique_pcs is not None and int(max_unique_pcs) >= 2:
        n_lim = int(max_unique_pcs)
        ordered_pcs = sorted(allowed_pcs, key=lambda pc: (pc - root_pc) % 12)
        pick_indices = [0, 2, 4, 1, 3][:n_lim]
        chosen_pcs = {ordered_pcs[i % len(ordered_pcs)] for i in pick_indices}
        constrained = [p for p in ladder if (p % 12) in chosen_pcs]
        if len(constrained) >= 3:
            ladder = constrained

    density_bucket = "sparse" if density < 0.38 else ("active" if density > 0.72 else "medium")
    cell = list(rng.choice(_MOTIF_CELLS[density_bucket]))
    shape = _CONTOUR_SHAPES[contour]

    # Pick anchor index near middle of register ladder
    anchor_idx = max(1, min(len(ladder) - 3, len(ladder) // 2 + rng.choice((-1, 0, 1))))

    n_bars = max(1, int(math.ceil(active_end / max(0.5, bpb))))
    notes: list[dict[str, Any]] = []

    for bar_idx in range(n_bars):
        bar_start = bar_idx * bpb
        if bar_start >= active_end - 1e-4:
            break

        phrase_pos = bar_idx % 4  # 0: A, 1: A' (or breathing answer), 2: B (sequence/inversion), 3: A'' (cadence)
        chord = _chord_at_beat(timeline, bar_start)
        chord_pcs = {p % 12 for p in chord["pitches"]}
        if chord.get("is_borrowed") and max_unique_pcs is None:
            # Allow borrowed-chord tones in register so strong beats stay consonant over modal interchange chords
            chord_tones_in_reg = [p for p in range(reg_lo, reg_hi + 1) if (p % 12) in chord_pcs]
        else:
            chord_tones_in_reg = [p for p in ladder if (p % 12) in chord_pcs]
        if not chord_tones_in_reg:
            chord_tones_in_reg = ladder

        # Breathing room for call_response on even bars (sparser response)
        bar_events = list(cell)
        if contour == "call_response" and phrase_pos in (1, 3):
            bar_events = bar_events[: max(2, len(bar_events) - 2)]
        elif phrase_pos == 1:
            # A': subtle rhythmic tail shift
            if len(bar_events) >= 2:
                off, dur, strong = bar_events[-1]
                bar_events[-1] = (min(bpb - 0.5, off + 0.25), dur, strong)
        elif phrase_pos == 3:
            # A'': resolve cleanly on beat 2.0 or 3.0 with sustained cadence note
            bar_events = [ev for ev in bar_events if ev[0] < 2.5]
            bar_events.append((2.0 if not bar_events or bar_events[-1][0] < 1.5 else 2.5, 1.25, True))

        # Phrase-level melodic development offset
        if phrase_pos == 2:
            # B section: sequence up +2 scale steps (or invert on 2nd 4-bar half)
            seq_shift = 2 if (bar_idx < 4) else -1
            invert = (bar_idx >= 4) and (seed % 2 == 1)
        elif phrase_pos == 1:
            seq_shift = 1 if (seed % 3 == 0) else 0
            invert = False
        else:
            seq_shift = 0
            invert = False

        prev_pitch: int | None = None
        for ev_i, (off, dur, is_strong) in enumerate(bar_events):
            if off >= bpb - 1e-4:
                continue
            t_hit = bar_start + off
            if t_hit >= active_end - 1e-4:
                continue

            step = shape[ev_i % len(shape)]
            if invert:
                step = -step
            idx = max(0, min(len(ladder) - 1, anchor_idx + step + seq_shift))
            target_pitch = ladder[idx]

            # On final note of cadence bar, resolve onto active chord root or 5th/3rd
            if phrase_pos == 3 and ev_i == len(bar_events) - 1:
                root_cands = [p for p in chord_tones_in_reg if (p % 12) == int(chord["root_pc"])]
                pitch = _nearest_in_list(target_pitch, root_cands or chord_tones_in_reg)
            elif is_strong:
                pitch = _nearest_in_list(target_pitch, chord_tones_in_reg)
            else:
                # Passing / neighbor tone: stay stepwise from previous note when possible
                if prev_pitch is not None and abs(target_pitch - prev_pitch) > 7:
                    target_pitch = _nearest_in_list(prev_pitch + (2 if target_pitch > prev_pitch else -2), ladder)
                pitch = target_pitch

            prev_pitch = pitch
            vel_shape = 6.0 if is_strong else -8.0
            vel = base_vel + vel_shape + rng.uniform(-4.0, 4.0)
            clipped_dur = min(dur, active_end - t_hit)
            # Avoid overlapping next note on the same bar (monophonic lead clarity)
            if ev_i + 1 < len(bar_events):
                next_t = bar_start + bar_events[ev_i + 1][0]
                if next_t > t_hit:
                    clipped_dur = min(clipped_dur, max(0.0625, (next_t - t_hit) * 0.92))

            n = _clamp_note(
                pitch,
                t_hit,
                clipped_dur,
                vel,
                total_beats=active_end,
                velocity_deviation=4.0,
            )
            if n:
                notes.append(n)

    return notes, {
        "contour": contour,
        "density": density,
        "register": register,
        "max_unique_pcs": max_unique_pcs,
        "pre_drop_gap_beats": gap,
        "seed_used": seed,
    }


def _sub_root_pitch(bass_pitch: int, lo: int = 29, hi: int = 48) -> int:
    """Fold a bass pitch into the clean sub/bass register (F1..C3 by default)."""
    p = int(bass_pitch)
    while p > hi:
        p -= 12
    while p < lo:
        p += 12
    return p


def generate_bassline(
    *,
    total_beats: float,
    bpb: float,
    timeline: list[dict[str, Any]],
    root_note: int | str | None,
    scale_name: str | None,
    params: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate a sub/mid bassline locked to chord roots and optional kick drum onsets."""
    seed = int(params.get("seed", 42))
    rng = random.Random(seed)
    pocket = str(params.get("pocket", "lock_kick")).strip().lower()
    style = str(params.get("style", "sub_808")).strip().lower()
    base_vel = float(params.get("velocity", 104.0))
    glide_overlap = max(0.0, min(0.25, float(params.get("glide_overlap_beats", 0.0))))
    gap = max(0.0, min(total_beats * 0.5, float(params.get("pre_drop_gap_beats", 0.0))))
    active_end = max(0.25, total_beats - gap)

    raw_kicks = params.get("kick_beats")
    kick_beats: list[float] = sorted({round(float(k), 4) for k in raw_kicks}) if raw_kicks else []

    root_pc = parse_root_note(root_note) if root_note is not None else 5
    canon_scale = canonical_scale_name(scale_name) if scale_name else "Minor"
    allowed_pcs = scale_pitch_classes(root_pc, canon_scale)

    def _fifth_or_octave(root_p: int) -> int:
        fifth = root_p + 7
        if (fifth % 12) in allowed_pcs and fifth <= 55:
            return fifth
        return min(55, root_p + 12)

    def _approach_pitch(curr_root: int, next_root: int) -> int:
        """Pick an in-scale passing note stepping cleanly into `next_root`."""
        direction = 1 if next_root >= curr_root else -1
        for delta in (2, 1, 3):
            cand = next_root - direction * delta
            if 28 <= cand <= 52 and (cand % 12) in allowed_pcs and cand != curr_root:
                return cand
        return _fifth_or_octave(curr_root)

    notes: list[dict[str, Any]] = []
    n_bars = max(1, int(math.ceil(active_end / max(0.5, bpb))))

    if pocket == "reese_sustain" or style == "reese":
        for seg_idx, seg in enumerate(timeline):
            s_b = seg["start_beat"]
            e_b = min(seg["end_beat"], active_end)
            if s_b >= active_end - 1e-4 or e_b <= s_b:
                break
            p = _sub_root_pitch(seg["chord"]["bass_pitch"])
            dur = (e_b - s_b) + (glide_overlap if seg_idx + 1 < len(timeline) else -0.05)
            n = _clamp_note(p, s_b, max(0.25, dur), base_vel, total_beats=active_end)
            if n:
                notes.append(n)
    elif pocket == "rolling_16th" or style == "octave_drive":
        step = 0.25 if pocket == "rolling_16th" else 0.5
        kick_set = {round(k * 4) for k in kick_beats}
        t = 0.0
        idx = 0
        while t < active_end - 1e-4:
            ch = _chord_at_beat(timeline, t)
            low_p = _sub_root_pitch(ch["bass_pitch"])
            p = low_p + 12 if (idx % 2 == 1 and style == "octave_drive") else low_p
            # Gently duck velocity on kick steps for pump feel if kicks are known
            on_kick = round(t * 4) in kick_set
            vel = (base_vel - 18.0) if (on_kick and pocket == "rolling_16th") else (
                base_vel if idx % 4 == 0 else base_vel - 10.0
            )
            n = _clamp_note(p, t, min(step * 0.82, active_end - t), vel, total_beats=active_end)
            if n:
                notes.append(n)
            t += step
            idx += 1
    elif pocket == "avoid_kick":
        # Place bass hits explicitly in the gaps between kick hits (classic house/garage offbeat bounce)
        for bar_idx in range(n_bars):
            bar_start = bar_idx * bpb
            bar_end = min((bar_idx + 1) * bpb, active_end)
            if bar_start >= active_end - 1e-4:
                break
            bar_kicks = [k - bar_start for k in kick_beats if bar_start - 0.05 <= k < bar_end - 0.05]
            if not bar_kicks:
                bar_kicks = [0.0, 1.0, 2.0, 3.0]

            # Candidate 8th/16th offbeat pocket slots
            cand_offsets = [0.5, 1.5, 2.5, 3.5, 1.75, 3.75]
            selected = [
                off
                for off in cand_offsets
                if off < (bar_end - bar_start) - 0.1
                and all(abs(off - k) >= 0.22 for k in bar_kicks)
            ]
            # Keep 3-4 clean hits per bar
            selected = sorted(selected)[:4]
            if not selected:
                selected = [0.5, 2.5]

            next_ch = _chord_at_beat(timeline, min(active_end - 0.05, bar_end + 0.05))
            next_root = _sub_root_pitch(next_ch["bass_pitch"])
            for i, off in enumerate(selected):
                t_hit = bar_start + off
                ch = _chord_at_beat(timeline, t_hit)
                root_p = _sub_root_pitch(ch["bass_pitch"])
                if i == len(selected) - 1 and bar_idx % 2 == 1 and style == "funk_walk":
                    p = _approach_pitch(root_p, next_root)
                elif i % 2 == 1 and style == "funk_walk":
                    p = _fifth_or_octave(root_p)
                else:
                    p = root_p
                next_t = (bar_start + selected[i + 1]) if i + 1 < len(selected) else bar_end
                dur = min(0.65, max(0.18, (next_t - t_hit) * 0.85))
                n = _clamp_note(p, t_hit, dur, base_vel - (6.0 if i % 2 == 1 else 0.0), total_beats=active_end)
                if n:
                    notes.append(n)
    else:
        # lock_kick (default) or syncopated
        if pocket == "lock_kick" and kick_beats:
            triggers = [k for k in kick_beats if 0.0 <= k < active_end - 1e-4]
        else:
            # Synthesize idiomatic triggers per bar
            triggers = []
            for bar_idx in range(n_bars):
                bs = bar_idx * bpb
                if pocket == "syncopated":
                    offs = (0.0, 1.5, 2.75, 3.5) if bar_idx % 2 == 0 else (0.0, 1.75, 2.5, 3.75)
                else:
                    offs = (0.0, 1.75, 3.5) if bar_idx % 2 == 1 else (0.0, 2.5, 3.5)
                for off in offs:
                    if bs + off < active_end - 1e-4:
                        triggers.append(bs + off)

        if not triggers:
            triggers = [0.0]

        for i, t_hit in enumerate(triggers):
            ch = _chord_at_beat(timeline, t_hit)
            root_p = _sub_root_pitch(ch["bass_pitch"])
            next_t = triggers[i + 1] if i + 1 < len(triggers) else active_end
            next_ch = _chord_at_beat(timeline, min(active_end - 0.05, next_t))
            next_root = _sub_root_pitch(next_ch["bass_pitch"])

            # Musical variation on bar-end pickup or funk walk
            beat_in_bar = t_hit % bpb
            if beat_in_bar >= bpb - 0.75 and next_root != root_p and rng.random() < 0.65:
                p = _approach_pitch(root_p, next_root)
            elif style == "funk_walk" and beat_in_bar >= 1.5 and beat_in_bar < 3.0 and rng.random() < 0.45:
                p = _fifth_or_octave(root_p)
            else:
                p = root_p

            span = max(0.18, next_t - t_hit)
            dur = (span + glide_overlap) if glide_overlap > 0.0 else max(0.18, span * 0.88)
            vel = base_vel if beat_in_bar < 0.1 else base_vel - rng.uniform(4.0, 12.0)
            n = _clamp_note(p, t_hit, min(dur, active_end - t_hit), vel, total_beats=active_end)
            if n:
                notes.append(n)

    return notes, {
        "pocket": pocket,
        "style": style,
        "kick_locked_count": len(kick_beats),
        "pre_drop_gap_beats": gap,
        "seed_used": seed,
    }
