"""Symbolic musicality quality & P0 regression test suite."""

from __future__ import annotations

import json
import re
from typing import Any

import numpy as np
import pytest

from ableton_agent.audio.analyzer import analyze_audio_array
from ableton_agent.config import RuntimeConfig
from ableton_agent.mcp_server.context import ServiceContext
from ableton_agent.music.patterns import (
    PATTERN_TYPES,
    default_progression_for_scale,
    generate_pattern,
    infer_chord_symbol,
    parse_chord_symbol,
)
from ableton_agent.music.scales import SCALE_INTERVALS, scale_pitch_classes

_CHORD_SYMBOL_RE = re.compile(r"^[A-G][#b]?[a-zA-Z0-9#()]*?(?:/[A-G][#b]?)?$")


# ---------------------------------------------------------------------------
# Reusable symbolic musicality metrics (baseline for P0 and P1+ engines)
# ---------------------------------------------------------------------------


def measure_in_scale_ratio(
    notes: list[dict[str, Any]],
    root_note: int | str,
    scale_name: str,
) -> float:
    """Return fraction [0..1] of notes whose pitch class belongs to the target scale."""
    if not notes:
        return 1.0
    allowed = scale_pitch_classes(root_note, scale_name)
    in_scale = sum(1 for n in notes if (int(n["pitch"]) % 12) in allowed)
    return in_scale / float(len(notes))


def measure_voice_leading_distance(voicings: list[list[int]]) -> float:
    """Average L1 semitone voice movement per chord transition between equal-truncated voicings."""
    if len(voicings) < 2:
        return 0.0
    total = 0.0
    transitions = 0
    for prev, curr in zip(voicings, voicings[1:], strict=False):
        if not prev or not curr:
            continue
        sp = sorted(prev)
        sc = sorted(curr)
        k = min(len(sp), len(sc))
        # Compare top k voices so bass octave doubling doesn't distort upper voice-leading
        dist = sum(abs(a - b) for a, b in zip(sp[-k:], sc[-k:], strict=False)) / float(k)
        total += dist
        transitions += 1
    return total / float(transitions) if transitions else 0.0


def measure_bar_diversity(
    notes: list[dict[str, Any]],
    *,
    bpb: float = 4.0,
    bars: int = 4,
) -> float:
    """Return ratio of unique bar signatures (pitch + rounded beat offset) across `bars`."""
    if bars <= 0:
        return 0.0
    sigs: list[tuple[tuple[int, float], ...]] = []
    for bar_idx in range(bars):
        start = bar_idx * bpb
        end = (bar_idx + 1) * bpb
        bar_events = tuple(
            sorted(
                (int(n["pitch"]), round(float(n["start_time"]) - start, 3))
                for n in notes
                if start - 1e-4 <= float(n["start_time"]) < end - 1e-4
            )
        )
        sigs.append(bar_events)
    return len(set(sigs)) / float(bars)


def measure_seed_divergence(
    notes_a: list[dict[str, Any]],
    notes_b: list[dict[str, Any]],
) -> float:
    """Return Jaccard distance [0..1] between two note lists on (pitch, quantized_start, vel_bucket)."""
    set_a = {
        (int(n["pitch"]), round(float(n["start_time"]) * 16), round(float(n["velocity"]) / 4.0))
        for n in notes_a
    }
    set_b = {
        (int(n["pitch"]), round(float(n["start_time"]) * 16), round(float(n["velocity"]) / 4.0))
        for n in notes_b
    }
    union = set_a | set_b
    if not union:
        return 0.0
    return 1.0 - (len(set_a & set_b) / float(len(union)))


# ---------------------------------------------------------------------------
# P0 Regression & Quality Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scale_name", list(SCALE_INTERVALS.keys()))
@pytest.mark.parametrize("root", ["C", "F", "F#", "Bb"])
def test_all_15_scales_default_progression_100pct_in_scale_and_named(scale_name: str, root: str):
    """Every scale in SCALE_INTERVALS must generate 100% in-scale bass & chord tones with real chord symbols."""
    allowed = scale_pitch_classes(root, scale_name)
    prog = default_progression_for_scale(root, scale_name, bars=4)
    assert len(prog) == 4

    for ch in prog:
        assert (ch["bass_pitch"] % 12) in allowed, (
            f"Out-of-scale bass_pitch {ch['bass_pitch']} in {root} {scale_name}: {ch}"
        )
        assert len(ch["pitches"]) >= 3
        for p in ch["pitches"]:
            assert (p % 12) in allowed, f"Out-of-scale chord pitch {p} in {root} {scale_name}: {ch}"
        sym = ch["symbol"]
        assert not sym.startswith("deg_"), f"Placeholder symbol returned: {sym}"
        assert _CHORD_SYMBOL_RE.match(sym), f"Invalid chord symbol format: {sym!r}"


def test_supersaw_chords_and_arpeggio_in_scale_without_scale_lock():
    """Previously failing modes (Lydian, Pentatonic, Blues, Whole Tone) must be 100% in-scale with scale_lock='off'."""
    for sc in ("Lydian", "Major Pentatonic", "Minor Pentatonic", "Blues", "Whole Tone", "Locrian"):
        res = generate_pattern(
            "supersaw_chords",
            length_bars=4.0,
            root_note="C",
            scale_name=sc,
            params={"rhythm": "sustain", "include_bass_octave": True},
        )
        assert measure_in_scale_ratio(res["notes"], "C", sc) == pytest.approx(1.0)
        syms = res["metadata"]["chord_symbols"]
        assert len(syms) == 4
        assert all(not s.startswith("deg_") for s in syms)

        arp = generate_pattern(
            "arpeggio",
            length_bars=4.0,
            root_note="C",
            scale_name=sc,
            params={"pattern": "octave_bass", "rate": "1/8"},
        )
        assert measure_in_scale_ratio(arp["notes"], "C", sc) == pytest.approx(1.0)


def test_infer_chord_symbol_accuracy_and_roundtrip():
    assert infer_chord_symbol(5, (0, 3, 7, 10, 14)) == "Fm9"
    assert infer_chord_symbol(0, (0, 4, 7, 11)) == "Cmaj7"
    assert infer_chord_symbol(7, (0, 4, 7, 10)) == "G7"
    assert infer_chord_symbol(11, (0, 3, 6, 10)) == "Bm7b5"
    assert infer_chord_symbol(0, (0, 3, 6)) == "Cdim"
    assert infer_chord_symbol(0, (0, 4, 8)) == "Caug"
    assert infer_chord_symbol(3, (0, 2, 7)) == "Ebsus2"
    assert infer_chord_symbol(3, (0, 5, 7)) == "Ebsus4"
    assert infer_chord_symbol(8, (0, 4, 7, 11), bass_pc=0) == "Abmaj7/C"

    # Round-trip common inferred symbols through parse_chord_symbol
    for sym in ("Fm9", "Cmaj7", "G7", "Bm7b5", "Cdim", "Caug", "Ebsus2", "Ebsus4", "Abmaj7/C"):
        parsed = parse_chord_symbol(sym)
        assert parsed["symbol"] == sym


def test_project_scoped_seed_derivation_and_metadata(tmp_path):
    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    ctx_a = ServiceContext.create(config=cfg)
    ctx_b = ServiceContext.create(config=cfg)

    # Distinct sessions get distinct project seeds (overwhelmingly probable across 2^31)
    assert ctx_a.project_seed != ctx_b.project_seed

    # Same session + same (track, slot, salt) is reproducible; different slots diverge
    s0 = ctx_a.derive_seed(track_ref="Drums", slot_index=0, salt="halftime_drums")
    s0_again = ctx_a.derive_seed(track_ref="Drums", slot_index=0, salt="halftime_drums")
    s1 = ctx_a.derive_seed(track_ref="Drums", slot_index=1, salt="halftime_drums")
    s_other_proj = ctx_b.derive_seed(track_ref="Drums", slot_index=0, salt="halftime_drums")
    assert s0 == s0_again
    assert s0 != s1
    assert s0 != s_other_proj

    # All pattern generators report seed_used in metadata
    for ptype in PATTERN_TYPES:
        res = generate_pattern(ptype, length_bars=2.0, root_note="F", scale_name="Minor", params={"seed": 1234})
        assert "seed_used" in res["metadata"]


@pytest.mark.asyncio
async def test_generate_pattern_clip_auto_seed_and_explicit_seed(tmp_path):
    """MCP generate_pattern_clip derives project+slot seed for seed='auto' and reproduces explicit int seed."""
    from ableton_agent.mcp_server.server import create_mcp_server

    class _StubClient:
        def send_command(self, command: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if command == "get_project_overview":
                return {
                    "tempo": 120.0,
                    "signature_numerator": 4,
                    "signature_denominator": 4,
                    "root_note": 5,
                    "scale_name": "Minor",
                }
            if command == "get_drum_pads":
                return {
                    "pads": [
                        {"note": 36, "name": "Kick"},
                        {"note": 38, "name": "Snare"},
                        {"note": 42, "name": "Closed Hat"},
                        {"note": 46, "name": "Open Hat"},
                    ]
                }
            if command == "write_midi_clip":
                return {"notes_written": len(params.get("notes") or []), "clip_name": params.get("name", "")}
            return {}

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, ctx = create_mcp_server(config=cfg, client=_StubClient())  # type: ignore[arg-type]

    async def call(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        res = await mcp.call_tool(tool_name, args)
        blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
        return json.loads(blocks[0].text)

    r_slot0 = await call(
        "generate_pattern_clip",
        {"track_ref": "Drums", "pattern_type": "halftime_drums", "clip_target": {"view": "session", "slot_index": 0}},
    )
    r_slot1 = await call(
        "generate_pattern_clip",
        {"track_ref": "Drums", "pattern_type": "halftime_drums", "clip_target": {"view": "session", "slot_index": 1}},
    )
    r_explicit = await call(
        "generate_pattern_clip",
        {
            "track_ref": "Drums",
            "pattern_type": "halftime_drums",
            "clip_target": {"view": "session", "slot_index": 2},
            "seed": 777,
        },
    )
    assert r_slot0["ok"] and r_slot1["ok"] and r_explicit["ok"]
    assert r_slot0["seed_used"] != r_slot1["seed_used"]
    assert r_explicit["seed_used"] == 777
    assert r_slot0["seed_used"] == ctx.derive_seed(track_ref="Drums", slot_index=0, salt="halftime_drums")


def test_analyzer_loudness_scope_short_vs_long_excerpt():
    sr = 48000
    # 4-second short excerpt -> excerpt_short_term + loudness_note + short_term_lufs_median
    t_short = np.linspace(0.0, 4.0, sr * 4, endpoint=False)
    sig_short = 0.2 * np.sin(2.0 * np.pi * 220.0 * t_short)
    rep_short = analyze_audio_array(np.stack([sig_short, sig_short], axis=1), sr, genre="lofi_hiphop")
    assert rep_short["loudness_measurement_scope"] == "excerpt_short_term"
    assert rep_short["short_term_lufs_median"] is not None
    assert "loudness_note" in rep_short

    # 16-second clip -> integrated scope (no short-excerpt caveat)
    t_long = np.linspace(0.0, 16.0, sr * 16, endpoint=False)
    sig_long = 0.2 * np.sin(2.0 * np.pi * 220.0 * t_long)
    rep_long = analyze_audio_array(np.stack([sig_long, sig_long], axis=1), sr, genre="lofi_hiphop")
    assert rep_long["loudness_measurement_scope"] == "integrated"
    assert rep_long["short_term_lufs_median"] is not None
    assert "loudness_note" not in rep_long


def test_musicality_metric_helpers_sanity():
    assert measure_voice_leading_distance([[48, 52, 55], [48, 53, 57]]) == pytest.approx(1.0)
    assert measure_bar_diversity(
        [
            {"pitch": 36, "start_time": 0.0, "velocity": 100},
            {"pitch": 36, "start_time": 4.0, "velocity": 100},
            {"pitch": 38, "start_time": 6.0, "velocity": 100},
        ],
        bpb=4.0,
        bars=2,
    ) == pytest.approx(1.0)
    div = measure_seed_divergence(
        [{"pitch": 42, "start_time": 0.0, "velocity": 70}],
        [{"pitch": 42, "start_time": 0.0, "velocity": 90}],
    )
    assert div > 0.5
