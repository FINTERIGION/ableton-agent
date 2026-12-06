"""Deterministic rhythmic Wobble, Filter Sweep, Riser, Pump, and Stutter Gate automation templates."""

from __future__ import annotations

import math
from typing import Any

from ableton_agent.music.units import beats_per_bar, interpolate_automation_curve

MAX_AUTOMATION_STEPS = 1024
MIN_STEP_BEATS = 0.03125

RATE_TO_BEATS: dict[str, float] = {
    "1/1": 4.0,
    "1/2": 2.0,
    "1/2T": 4.0 / 3.0,
    "1/4": 1.0,
    "1/4T": 2.0 / 3.0,
    "1/8": 0.5,
    "1/8T": 1.0 / 3.0,
    "1/16": 0.25,
    "1/16T": 1.0 / 6.0,
    "1/32": 0.125,
}

AUTOMATION_TEMPLATES: tuple[str, ...] = (
    "wobble",
    "filter_sweep",
    "riser_sweep",
    "pump_envelope",
    "stutter_gate",
)


def _clamp_val(val: float, normalized: bool) -> float:
    return max(0.0, min(1.0, val)) if normalized else val


def _eval_waveform(phase: float, waveform: str) -> float:
    p = phase % 1.0
    wf = waveform.strip().lower()
    if wf == "sine":
        return 0.5 - 0.5 * math.cos(2.0 * math.pi * p)
    if wf == "triangle":
        return (2.0 * p) if p < 0.5 else (2.0 * (1.0 - p))
    if wf == "saw_down":
        return 1.0 - p
    if wf == "saw_up":
        return p
    if wf == "sharkfin":
        return (p / 0.2) ** 0.7 if p < 0.2 else ((1.0 - p) / 0.8) ** 2.2
    if wf == "square":
        return 1.0 if p < 0.5 else 0.0
    raise ValueError(
        f"Unsupported wobble waveform {waveform!r}. Choose from: sine, triangle, saw_down, saw_up, sharkfin, square"
    )


def _resolve_rate_beats(rate_str: str) -> float:
    key = str(rate_str).strip().upper()
    if key not in RATE_TO_BEATS:
        raise ValueError(
            f"Unsupported rate {rate_str!r}. Choose from: {', '.join(RATE_TO_BEATS)}"
        )
    return RATE_TO_BEATS[key]


def _cap_step_size(total_beats: float, step_beats: float) -> float:
    step = max(MIN_STEP_BEATS, float(step_beats))
    if total_beats / step > MAX_AUTOMATION_STEPS:
        step = total_beats / float(MAX_AUTOMATION_STEPS)
    return step


def generate_wobble_automation(
    *,
    total_beats: float,
    bpb: float,
    params: dict[str, Any],
    step_beats: float | None = None,
    normalized: bool = True,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    waveform = str(params.get("waveform", "sine")).strip().lower()
    min_val = float(params.get("min_val", 0.15))
    max_val = float(params.get("max_val", 0.85))
    phase_offset = float(params.get("phase", 0.0))

    raw_seq = params.get("rate_sequence")
    segments: list[tuple[float, float, float]] = []
    if raw_seq:
        cursor = 0.0
        for item in raw_seq:
            period = _resolve_rate_beats(str(item.get("rate", "1/4")))
            if "start_bar" in item and "end_bar" in item:
                sb = max(0.0, (float(item["start_bar"]) - 1.0) * bpb)
                eb = min(total_beats, (float(item["end_bar"]) - 1.0) * bpb)
            else:
                span = float(item.get("bars", 1.0)) * bpb
                sb = cursor
                eb = min(total_beats, cursor + span)
                cursor = eb
            if eb > sb:
                segments.append((sb, eb, period))
        if segments and segments[-1][1] < total_beats - 1e-4:
            segments.append((segments[-1][1], total_beats, segments[-1][2]))
    else:
        period = _resolve_rate_beats(str(params.get("rate", "1/4")))
        segments = [(0.0, total_beats, period)]

    fastest_period = min(p for _, _, p in segments) if segments else 1.0
    auto_step = min(0.125, fastest_period / 8.0)
    eff_step = _cap_step_size(total_beats, step_beats if step_beats is not None else auto_step)

    steps: list[dict[str, float]] = []
    for sb, eb, period in segments:
        span = eb - sb
        n_steps = max(1, int(math.ceil(span / eff_step)))
        if len(steps) + n_steps > MAX_AUTOMATION_STEPS:
            n_steps = max(1, MAX_AUTOMATION_STEPS - len(steps))
        dt = span / n_steps
        for k in range(n_steps):
            t_start = sb + k * dt
            t_mid = t_start + 0.5 * dt
            cycled = ((t_mid - sb) / period) + phase_offset
            shape = _eval_waveform(cycled, waveform)
            val = _clamp_val(min_val + (max_val - min_val) * shape, normalized)
            steps.append(
                {
                    "time": round(t_start, 5),
                    "length": round(max(0.015625, dt), 5),
                    "value": round(val, 5),
                }
            )
            if len(steps) >= MAX_AUTOMATION_STEPS:
                break
        if len(steps) >= MAX_AUTOMATION_STEPS:
            break

    return steps, {
        "waveform": waveform,
        "segments": len(segments),
        "step_beats": round(eff_step, 5),
    }


def generate_filter_sweep_automation(
    *,
    total_beats: float,
    params: dict[str, Any],
    step_beats: float | None = None,
    normalized: bool = True,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    direction = str(params.get("direction", "up")).strip().lower()
    curve = str(params.get("curve", "s_curve")).strip().lower()
    min_val = float(params.get("min_val", 0.1))
    max_val = float(params.get("max_val", 0.9))
    eff_step = _cap_step_size(total_beats, step_beats if step_beats is not None else 0.25)

    if direction == "down":
        pts = [{"time_beats": 0.0, "value": max_val}, {"time_beats": total_beats, "value": min_val}]
    elif direction == "arch":
        mid = total_beats * 0.5
        pts = [
            {"time_beats": 0.0, "value": min_val},
            {"time_beats": mid, "value": max_val},
            {"time_beats": total_beats, "value": min_val},
        ]
    else:  # up
        pts = [{"time_beats": 0.0, "value": min_val}, {"time_beats": total_beats, "value": max_val}]

    raw_steps = interpolate_automation_curve(pts, curve=curve, step_beats=eff_step)
    steps = [
        {
            "time": s["time"],
            "length": max(0.015625, s["length"]),
            "value": round(_clamp_val(s["value"], normalized), 5),
        }
        for s in raw_steps[:MAX_AUTOMATION_STEPS]
    ]
    return steps, {"direction": direction, "curve": curve}


def generate_riser_sweep_automation(
    *,
    total_beats: float,
    params: dict[str, Any],
    step_beats: float | None = None,
    normalized: bool = True,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    min_val = float(params.get("min_val", 0.1))
    max_val = float(params.get("max_val", 0.95))
    curve = str(params.get("curve", "exp")).strip().lower()
    cut_beats = max(0.0, min(total_beats * 0.25, float(params.get("pre_drop_cut_beats", 0.5))))
    cut_val = float(params.get("cut_val", 0.05))
    cut_behavior = str(params.get("cut_behavior", "drop")).strip().lower()
    if cut_behavior not in ("drop", "hold", "ramp_down"):
        raise ValueError(
            f"Unsupported cut_behavior {cut_behavior!r}. Choose from: drop, hold, ramp_down"
        )
    eff_step = _cap_step_size(total_beats, step_beats if step_beats is not None else 0.125)

    rise_end = max(0.25, total_beats - cut_beats)
    raw_steps = interpolate_automation_curve(
        [{"time_beats": 0.0, "value": min_val}, {"time_beats": rise_end, "value": max_val}],
        curve=curve,
        step_beats=eff_step,
    )
    reserve = 4 if cut_behavior == "ramp_down" else 1
    steps = [
        {
            "time": s["time"],
            "length": max(0.015625, s["length"]),
            "value": round(_clamp_val(s["value"], normalized), 5),
        }
        for s in raw_steps[: MAX_AUTOMATION_STEPS - reserve]
    ]
    if cut_beats > 0.015625:
        gap_span = max(0.015625, total_beats - rise_end)
        if cut_behavior == "hold":
            steps.append(
                {
                    "time": round(rise_end, 5),
                    "length": round(gap_span, 5),
                    "value": round(_clamp_val(max_val, normalized), 5),
                }
            )
        elif cut_behavior == "ramp_down":
            n_ramp = min(4, max(2, int(round(gap_span / 0.0625))))
            dt = gap_span / n_ramp
            for k in range(n_ramp):
                frac = (k + 1) / n_ramp
                val = max_val + (cut_val - max_val) * frac
                steps.append(
                    {
                        "time": round(rise_end + k * dt, 5),
                        "length": round(max(0.015625, dt), 5),
                        "value": round(_clamp_val(val, normalized), 5),
                    }
                )
        else:  # drop
            steps.append(
                {
                    "time": round(rise_end, 5),
                    "length": round(gap_span, 5),
                    "value": round(_clamp_val(cut_val, normalized), 5),
                }
            )
    return steps, {
        "curve": curve,
        "pre_drop_cut_beats": cut_beats,
        "cut_behavior": cut_behavior,
    }


def generate_pump_envelope_automation(
    *,
    total_beats: float,
    params: dict[str, Any],
    step_beats: float | None = None,
    normalized: bool = True,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    rate_str = str(params.get("rate", "1/4")).strip()
    period = _resolve_rate_beats(rate_str)
    depth = max(0.0, min(1.0, float(params.get("depth", 0.65))))
    base_val = float(params.get("base_val", 0.85))
    floor_val = (
        float(params["floor_val"])
        if params.get("floor_val") is not None
        else base_val * (1.0 - depth)
    )
    curve = str(params.get("curve", "log")).strip().lower()
    eff_step = _cap_step_size(total_beats, step_beats if step_beats is not None else min(0.0625, period / 8.0))

    steps: list[dict[str, float]] = []
    n_cycles = max(1, int(math.ceil(total_beats / period)))
    for c_idx in range(n_cycles):
        sb = c_idx * period
        eb = min(total_beats, (c_idx + 1) * period)
        if eb <= sb:
            break
        n_steps = max(1, int(math.ceil((eb - sb) / eff_step)))
        dt = (eb - sb) / n_steps
        for k in range(n_steps):
            frac = (k + 0.5) / n_steps
            if curve == "exp":
                eased = frac * frac
            elif curve == "s_curve":
                eased = 0.5 - 0.5 * math.cos(math.pi * frac)
            else:
                eased = math.sqrt(frac)
            val = _clamp_val(floor_val + (base_val - floor_val) * eased, normalized)
            steps.append(
                {
                    "time": round(sb + k * dt, 5),
                    "length": round(max(0.015625, dt), 5),
                    "value": round(val, 5),
                }
            )
            if len(steps) >= MAX_AUTOMATION_STEPS:
                return steps, {"rate": rate_str, "depth": depth, "curve": curve}

    return steps, {"rate": rate_str, "depth": depth, "curve": curve}


def generate_stutter_gate_automation(
    *,
    total_beats: float,
    params: dict[str, Any],
    normalized: bool = True,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    rate_str = str(params.get("rate", "1/8")).strip()
    period = _resolve_rate_beats(rate_str)
    duty = max(0.1, min(0.9, float(params.get("duty", 0.5))))
    low_val = float(params.get("low_val", 0.0))
    high_val = float(params.get("high_val", 0.85))
    mask = params.get("pattern_mask")

    steps: list[dict[str, float]] = []
    n_slices = max(1, int(math.ceil(total_beats / period)))
    for i in range(n_slices):
        sb = i * period
        eb = min(total_beats, (i + 1) * period)
        span = eb - sb
        if span <= 0.015625:
            break
        is_open = True if not mask else bool(mask[i % len(mask)])
        if is_open:
            on_len = max(0.015625, span * duty)
            off_len = span - on_len
            steps.append(
                {
                    "time": round(sb, 5),
                    "length": round(on_len, 5),
                    "value": round(_clamp_val(high_val, normalized), 5),
                }
            )
            if off_len >= 0.015625 and len(steps) < MAX_AUTOMATION_STEPS:
                steps.append(
                    {
                        "time": round(sb + on_len, 5),
                        "length": round(off_len, 5),
                        "value": round(_clamp_val(low_val, normalized), 5),
                    }
                )
        else:
            steps.append(
                {
                    "time": round(sb, 5),
                    "length": round(span, 5),
                    "value": round(_clamp_val(low_val, normalized), 5),
                }
            )
        if len(steps) >= MAX_AUTOMATION_STEPS:
            break

    return steps, {"rate": rate_str, "duty": duty}


def generate_automation_template(
    template: str,
    *,
    length_bars: float = 4.0,
    sig_num: int = 4,
    sig_den: int = 4,
    params: dict[str, Any] | None = None,
    step_beats: float | None = None,
    normalized: bool = True,
) -> dict[str, Any]:
    """Dispatch deterministic rhythmic/transition automation envelope templates."""
    tmpl = str(template).strip().lower()
    if tmpl not in AUTOMATION_TEMPLATES:
        raise ValueError(
            f"Unsupported automation template {template!r}. Choose from: {', '.join(AUTOMATION_TEMPLATES)}"
        )

    cfg = dict(params or {})
    bpb = beats_per_bar(sig_num, sig_den)
    total_beats = max(0.25, float(length_bars) * bpb)

    if tmpl == "wobble":
        steps, meta = generate_wobble_automation(
            total_beats=total_beats, bpb=bpb, params=cfg, step_beats=step_beats, normalized=normalized
        )
    elif tmpl == "filter_sweep":
        steps, meta = generate_filter_sweep_automation(
            total_beats=total_beats, params=cfg, step_beats=step_beats, normalized=normalized
        )
    elif tmpl == "riser_sweep":
        steps, meta = generate_riser_sweep_automation(
            total_beats=total_beats, params=cfg, step_beats=step_beats, normalized=normalized
        )
    elif tmpl == "pump_envelope":
        steps, meta = generate_pump_envelope_automation(
            total_beats=total_beats, params=cfg, step_beats=step_beats, normalized=normalized
        )
    else:
        steps, meta = generate_stutter_gate_automation(
            total_beats=total_beats, params=cfg, normalized=normalized
        )

    return {"template": tmpl, "steps": steps, "metadata": meta}
