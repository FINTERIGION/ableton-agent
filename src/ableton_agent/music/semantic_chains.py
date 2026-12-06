"""Dual-track zero-friction semantic mixing chains (.adg Macro priority + native Live 12 Suite fallback)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ableton_agent.music.units import hz_to_eq8_norm


@dataclass(frozen=True)
class NativeDeviceSpec:
    tag: str
    browser_query: str
    class_names: tuple[str, ...]
    category: str = "audio_effects"
    fallback_browser_query: str | None = None


def _parse_ott_time_pct(value: Any) -> float:
    if isinstance(value, str):
        low = value.strip().lower()
        if low == "fast":
            return 40.0
        if low == "medium":
            return 100.0
        if low == "slow":
            return 250.0
        if low.endswith("%"):
            low = low[:-1].strip()
        return max(10.0, min(1000.0, float(low)))
    return max(10.0, min(1000.0, float(value)))


def _ott_time_to_norm(value: Any) -> float:
    pct = _parse_ott_time_pct(value)
    return max(0.0, min(1.0, math.log(pct / 10.0) / math.log(1000.0 / 10.0)))


CHAIN_SPECS: dict[str, dict[str, Any]] = {
    "channel_strip": {
        "adg_name": "AI_ChannelStrip",
        "adg_macros": {
            "low_cut_hz": ("Low Cut", lambda v: hz_to_eq8_norm(float(v), 20.0, 600.0)),
            "warmth": ("Warmth", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "presence": ("Presence", lambda v: max(0.0, min(1.0, (float(v) + 6.0) / 12.0))),
            "punch": ("Punch", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "stereo_width": ("Stereo Width", lambda v: max(0.0, min(1.0, float(v) / 200.0))),
            "gain_db": ("Gain", lambda v: max(0.0, min(1.0, (float(v) + 18.0) / 30.0))),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:CS] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec("[AI:CS] Compressor", "Compressor", ("Compressor2",)),
            NativeDeviceSpec("[AI:CS] Saturator", "Saturator", ("Saturator",)),
            NativeDeviceSpec("[AI:CS] Utility", "Utility", ("StereoGain",)),
        ),
    },
    "pump_duck": {
        "adg_name": "AI_PumpDuck",
        "adg_macros": {
            "duck_amount": ("Duck Amount", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "shape": ("Shape", lambda v: 0.75 if str(v).lower() == "sharp" else 0.35),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:PD] Auto Pan", "Auto Pan", ("AutoPan2", "AutoPan")),
        ),
    },
    "master_chain": {
        "adg_name": "AI_MasterChain",
        "adg_macros": {
            "glue": ("Glue", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "air": ("Air", lambda v: max(0.0, min(1.0, (float(v) + 3.0) / 6.0))),
            "loudness": ("Loudness", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "ceiling_db": ("Ceiling", lambda v: max(0.0, min(1.0, (min(-1.0, float(v)) + 6.0) / 6.0))),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:MC] Glue Compressor", "Glue Compressor", ("GlueCompressor",)),
            NativeDeviceSpec("[AI:MC] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec("[AI:MC] Limiter", "Limiter", ("Limiter",)),
        ),
    },
    "ott_polish": {
        "adg_name": "AI_OTTPolish",
        "adg_macros": {
            "amount": ("Amount", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "time": ("Time", _ott_time_to_norm),
            "low_cut_hz": ("Low Cut", lambda v: hz_to_eq8_norm(float(v), 20.0, 600.0)),
            "high_tame_db": ("High Tame", lambda v: max(0.0, min(1.0, (float(v) + 6.0) / 10.0))),
            "output_db": ("Output", lambda v: max(0.0, min(1.0, (float(v) + 18.0) / 30.0))),
        },
        "native_devices": (
            NativeDeviceSpec(
                "[AI:OTT] OTT",
                "Multiband Dynamics",
                ("MultibandDynamics",),
                "audio_effects",
            ),
            NativeDeviceSpec("[AI:OTT] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec("[AI:OTT] Utility", "Utility", ("StereoGain",)),
        ),
    },
    "sidechain_duck": {
        "adg_name": "AI_SidechainDuck",
        "adg_macros": {
            "duck_amount": ("Duck Amount", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:SC] Compressor", "Compressor", ("Compressor2",)),
        ),
    },
    "space_send": {
        "adg_name": "AI_SpaceSend",
        "adg_macros": {
            "low_cut_hz": ("Low Cut", lambda v: hz_to_eq8_norm(float(v), 20.0, 600.0)),
            "decay_sec": ("Decay", lambda v: max(0.0, min(1.0, float(v) / 8.0))),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:SP] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec(
                "[AI:SP] Space FX",
                "Hybrid Reverb",
                ("Hybrid", "HybridReverb", "Reverb", "Echo"),
                "audio_effects",
                fallback_browser_query="Reverb",
            ),
        ),
    },
    "bus_glue": {
        "adg_name": "AI_BusGlue",
        "adg_macros": {
            "glue": ("Glue", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
            "warmth": ("Warmth", lambda v: max(0.0, min(1.0, float(v) / 100.0))),
        },
        "native_devices": (
            NativeDeviceSpec("[AI:BG] Glue Compressor", "Glue Compressor", ("GlueCompressor",)),
            NativeDeviceSpec("[AI:BG] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec("[AI:BG] Saturator", "Saturator", ("Saturator",)),
        ),
    },
}


def compute_native_param_plan(
    chain_type: str,
    controls: dict[str, Any],
    *,
    device_classes: dict[str, str] | None = None,
    bpm: float = 120.0,
) -> dict[str, dict[str, Any]]:
    """Translate semantic controls into per-native-device parameter updates.

    Returns mapping: device_tag -> {"normalized": dict[param, float], "raw": dict[param, float | str]}
    """
    plan: dict[str, dict[str, dict[str, float | str]]] = {}
    cls_lookup = {k: str(v or "").lower() for k, v in (device_classes or {}).items()}

    def _entry(tag: str) -> dict[str, dict[str, float | str]]:
        return plan.setdefault(tag, {"normalized": {}, "raw": {}})

    if chain_type == "channel_strip":
        if "low_cut_hz" in controls and controls["low_cut_hz"] is not None:
            hz = max(20.0, min(800.0, float(controls["low_cut_hz"])))
            eq = _entry("[AI:CS] EQ Eight")
            eq["raw"]["1 Filter On A"] = 1.0
            eq["raw"]["1 Filter Type A"] = 1.0  # High Pass 12dB/oct (musical slope)
            eq["normalized"]["1 Frequency A"] = hz_to_eq8_norm(hz)

        if "presence" in controls and controls["presence"] is not None:
            pres_db = max(-6.0, min(6.0, float(controls["presence"])))
            eq = _entry("[AI:CS] EQ Eight")
            eq["raw"]["3 Filter On A"] = 1.0
            eq["raw"]["3 Filter Type A"] = 3.0  # Bell
            eq["normalized"]["3 Frequency A"] = hz_to_eq8_norm(3200.0)
            eq["raw"]["3 Gain A"] = pres_db

        if "punch" in controls and controls["punch"] is not None:
            amt = max(0.0, min(100.0, float(controls["punch"]))) / 100.0
            comp = _entry("[AI:CS] Compressor")
            # Live 12 Compressor Threshold: 0.85 = 0.0 dB; drop smoothly for musical punch
            comp["normalized"]["Threshold"] = max(0.35, 0.85 - 0.35 * amt)
            comp["normalized"]["Ratio"] = 0.50 + 0.30 * amt
            comp["normalized"]["Dry/Wet"] = min(1.0, 0.25 + 0.75 * amt) if amt > 0 else 0.0

        if "warmth" in controls and controls["warmth"] is not None:
            amt = max(0.0, min(100.0, float(controls["warmth"]))) / 100.0
            sat = _entry("[AI:CS] Saturator")
            # Live 12 Saturator Drive: 0.50 = 0.0 dB (0.50..0.72 adds +0..+16 dB analog warmth)
            sat["normalized"]["Drive"] = 0.50 + 0.22 * amt
            sat["normalized"]["Dry/Wet"] = 0.55 * amt
            sat["normalized"]["Output"] = max(0.70, 1.0 - 0.12 * amt)

        if "stereo_width" in controls and controls["stereo_width"] is not None:
            width_pct = max(0.0, min(200.0, float(controls["stereo_width"])))
            util = _entry("[AI:CS] Utility")
            # Live 12 Utility Stereo Width curve is nonlinear (0.0..2.0 maps to 0%..400%);
            # pass exact physical display string so Live's str_for_value() hits the exact percentage.
            util["raw"]["Stereo Width"] = f"{width_pct:.0f} %"

        if "gain_db" in controls and controls["gain_db"] is not None:
            gain_db = max(-18.0, min(12.0, float(controls["gain_db"])))
            util = _entry("[AI:CS] Utility")
            # Live 12 Utility gain parameter is 'Output' in [-1.0..1.0], 0.0 = 0 dB
            util["raw"]["Output"] = max(-1.0, min(1.0, gain_db / 35.0))

    elif chain_type == "pump_duck":
        ap = _entry("[AI:PD] Auto Pan")
        duck = max(0.0, min(100.0, float(controls.get("duck_amount", 40.0)))) / 100.0
        rate_str = str(controls.get("rate", "1/4")).strip()
        shape_str = str(controls.get("shape", "smooth")).strip().lower()
        rate_16th_map = {"1/2": 8.0, "1/4": 4.0, "1/8": 2.0, "1/16": 1.0}
        ap_cls = cls_lookup.get("[AI:PD] Auto Pan", "autopan2")

        if ap_cls == "autopan":
            # Legacy Live 12.1 AutoPan parameter layout
            ap["raw"]["Phase"] = 0.0
            ap["raw"]["Waveform"] = 2.0  # Sawtooth
            ap["raw"]["Invert"] = 1.0
            ap["normalized"]["Amount"] = 0.85 * duck
            ap["normalized"]["Shape"] = 0.75 if shape_str == "sharp" else 0.50
            if rate_str in rate_16th_map:
                ap["raw"]["LFO Type"] = 1.0
                ap["raw"]["16th"] = rate_16th_map[rate_str]
        else:
            # Live 12.2+ / 12.4 Auto Pan-Tremolo (AutoPan2) parameter layout:
            # Mode=1.0 ('Tremolo'), LFO Wave=4.0 ('Saw Down') + LFO Invert=1.0 (ducks on downbeat, swells up),
            # LFO Mode=5.0 ('16th'), LFO 16th=1..64, LFO Amount, Tremolo Morph.
            ap["raw"]["Mode"] = 1.0
            ap["raw"]["LFO Phase"] = 0.0
            ap["raw"]["LFO Wave"] = 4.0  # Saw Down
            ap["raw"]["LFO Invert"] = 1.0  # Inverted -> ducks on downbeat, rises smoothly
            ap["normalized"]["LFO Amount"] = round(0.85 * duck, 5)
            ap["normalized"]["Tremolo Morph"] = 0.75 if shape_str == "sharp" else 0.50
            if rate_str in rate_16th_map:
                ap["raw"]["LFO Mode"] = 5.0  # '16th' sync mode
                ap["raw"]["LFO 16th"] = rate_16th_map[rate_str]

    elif chain_type == "master_chain":
        if "glue" in controls and controls["glue"] is not None:
            amt = max(0.0, min(100.0, float(controls["glue"]))) / 100.0
            gc = _entry("[AI:MC] Glue Compressor")
            # Live 12 Glue Compressor Threshold raw range: -40.0..0.0 dB
            gc["raw"]["Threshold"] = round(-18.0 * amt, 2)
            gc["normalized"]["Dry/Wet"] = min(1.0, 0.30 + 0.70 * amt) if amt > 0 else 0.0
            gc["raw"]["Peak Clip In"] = 1.0

        if "air" in controls and controls["air"] is not None:
            air_db = max(-3.0, min(3.0, float(controls["air"])))
            eq = _entry("[AI:MC] EQ Eight")
            eq["raw"]["4 Filter On A"] = 1.0
            eq["raw"]["4 Filter Type A"] = 5.0  # High Shelf
            eq["normalized"]["4 Frequency A"] = hz_to_eq8_norm(10500.0)
            eq["raw"]["4 Gain A"] = air_db

        lim = _entry("[AI:MC] Limiter")
        # Live 12.1+ Limiter: enable True Peak mode (Mode=2.0) and Auto release (Auto=1.0),
        # and enforce streaming-safe ceiling <= -1.0 dB via exact Live display-string lookup.
        ceiling_db = min(-1.0, max(-6.0, float(controls.get("ceiling_db", -1.0))))
        lim["raw"]["Mode"] = 2.0  # True Peak
        lim["raw"]["Auto"] = 1.0  # Auto Release On
        lim["raw"]["Ceiling"] = f"{ceiling_db:.1f} dB"
        if "loudness" in controls and controls["loudness"] is not None:
            amt = max(0.0, min(100.0, float(controls["loudness"]))) / 100.0
            # Live 12 Limiter Input Gain: 0.50 = 0.0 dB; cap gentle push at ~+9 dB (0.70)
            lim["normalized"]["Input Gain"] = round(0.50 + 0.20 * amt, 4)

    elif chain_type == "ott_polish":
        ott = _entry("[AI:OTT] OTT")
        amount = max(0.0, min(100.0, float(controls.get("amount", 35.0))))
        time_pct = _parse_ott_time_pct(controls.get("time", 100.0))
        # Authentic Ableton OTT multiband compression/expansion curve on MultibandDynamics
        ott["raw"]["Low-Mid Crossover"] = "88.3 Hz"
        ott["raw"]["Mid-High Crossover"] = "2.50 kHz"
        ott["raw"]["Soft Knee On/Off"] = 1.0
        ott["raw"]["Peak/RMS Mode"] = 0.0
        ott["raw"]["Above Threshold (Low)"] = -33.8
        ott["raw"]["Above Threshold (Mid)"] = -30.2
        ott["raw"]["Above Threshold (High)"] = -35.5
        ott["raw"]["Below Threshold (Low)"] = -40.8
        ott["raw"]["Below Threshold (Mid)"] = -41.8
        ott["raw"]["Below Threshold (High)"] = -40.8
        # Negative Above Ratio = downward compression (-0.985 -> 1:66.7, -1.0 -> 1:Inf);
        # Positive Below Ratio = upward compression (0.76 -> 1:4.17)
        ott["raw"]["Above Ratio (Low)"] = -0.985
        ott["raw"]["Above Ratio (Mid)"] = -0.985
        ott["raw"]["Above Ratio (High)"] = -1.0
        ott["raw"]["Below Ratio (Low)"] = 0.76
        ott["raw"]["Below Ratio (Mid)"] = 0.76
        ott["raw"]["Below Ratio (High)"] = 0.76
        ott["raw"]["Attack Time (Low)"] = "47.8 ms"
        ott["raw"]["Attack Time (Mid)"] = "22.4 ms"
        ott["raw"]["Attack Time (High)"] = "13.5 ms"
        ott["raw"]["Release Time (Low)"] = "282 ms"
        ott["raw"]["Release Time (Mid)"] = "282 ms"
        ott["raw"]["Release Time (High)"] = "132 ms"
        ott["raw"]["Output Gain (Low)"] = 10.3
        ott["raw"]["Output Gain (Mid)"] = 5.7
        ott["raw"]["Output Gain (High)"] = 10.3
        ott["raw"]["Time Scaling"] = f"{time_pct:.0f} %"
        ott["normalized"]["Amount"] = round(amount / 100.0, 4)

        if "low_cut_hz" in controls and controls["low_cut_hz"] is not None:
            hz = max(20.0, min(600.0, float(controls["low_cut_hz"])))
            eq = _entry("[AI:OTT] EQ Eight")
            eq["raw"]["1 Filter On A"] = 1.0
            eq["raw"]["1 Filter Type A"] = 1.0  # High Pass 12dB/oct
            eq["normalized"]["1 Frequency A"] = hz_to_eq8_norm(hz)

        if "high_tame_db" in controls and controls["high_tame_db"] is not None:
            tame_db = max(-6.0, min(4.0, float(controls["high_tame_db"])))
            eq = _entry("[AI:OTT] EQ Eight")
            eq["raw"]["4 Filter On A"] = 1.0
            eq["raw"]["4 Filter Type A"] = 5.0  # High Shelf
            eq["normalized"]["4 Frequency A"] = hz_to_eq8_norm(8500.0)
            eq["raw"]["4 Gain A"] = tame_db

        if "output_db" in controls and controls["output_db"] is not None:
            out_db = max(-18.0, min(12.0, float(controls["output_db"])))
            util = _entry("[AI:OTT] Utility")
            util["raw"]["Output"] = round(max(-1.0, min(1.0, out_db / 35.0)), 4)

    elif chain_type == "sidechain_duck":
        comp = _entry("[AI:SC] Compressor")
        duck = max(0.0, min(100.0, float(controls.get("duck_amount", 50.0)))) / 100.0
        rate_div = {"1/16": 4.0, "1/8": 2.0, "1/4": 1.0, "1/2": 0.5}.get(
            str(controls.get("release_rate", "1/8")).strip(), 2.0
        )
        eff_bpm = max(40.0, min(260.0, float(bpm)))
        rel_ms = max(25.0, min(350.0, (60000.0 / eff_bpm) / rate_div * 0.65))
        comp["normalized"]["Threshold"] = round(max(0.20, 0.72 - 0.44 * duck), 4)
        comp["normalized"]["Ratio"] = round(min(1.0, 0.55 + 0.35 * duck), 4)
        comp["raw"]["Attack"] = "1.00 ms"
        comp["raw"]["Release"] = f"{rel_ms:.0f} ms"
        comp["normalized"]["Dry/Wet"] = 1.0

    elif chain_type == "space_send":
        low_cut = max(20.0, min(1200.0, float(controls.get("low_cut_hz", 250.0))))
        high_cut = max(1500.0, min(20000.0, float(controls.get("high_cut_hz", 8000.0))))
        eq = _entry("[AI:SP] EQ Eight")
        eq["raw"]["1 Filter On A"] = 1.0
        eq["raw"]["1 Filter Type A"] = 1.0  # High Pass 12 dB/oct
        eq["normalized"]["1 Frequency A"] = hz_to_eq8_norm(low_cut)
        eq["raw"]["4 Filter On A"] = 1.0
        eq["raw"]["4 Filter Type A"] = 6.0  # Low Pass 12 dB/oct (4.0 is Notch in Live 12 EQ Eight!)
        eq["normalized"]["4 Frequency A"] = hz_to_eq8_norm(high_cut)

        fx = _entry("[AI:SP] Space FX")
        wet_pct = max(0.0, min(100.0, float(controls.get("wet", 100.0))))
        eff_bpm = max(40.0, min(260.0, float(bpm)))
        pd_div = {"1/64": 16.0, "1/32": 8.0, "1/16": 4.0}.get(
            str(controls.get("predelay_sync", "1/32")).strip(), 8.0
        )
        predelay_ms = max(5.0, min(120.0, (60000.0 / eff_bpm) / pd_div))
        fx_cls = cls_lookup.get("[AI:SP] Space FX", "hybrid")
        is_delay_mode = (
            "echo" in fx_cls
            or "delay" in fx_cls
            or str(controls.get("space_type", "reverb")).strip().lower() == "delay"
        )
        if is_delay_mode:
            # Live 12 Echo uses 'Dry Wet' (space, no slash); Live 12 Delay uses 'Dry/Wet'
            is_echo = "echo" in fx_cls or ("delay" not in fx_cls)
            wet_param = "Dry Wet" if is_echo else "Dry/Wet"
            fx["normalized"][wet_param] = round(wet_pct / 100.0, 4)
            fx["raw"]["Link"] = 1.0
            fx["raw"]["L Sync"] = 1.0
            if not is_echo:
                fx["raw"]["R Sync"] = 1.0
            if "decay_sec" in controls and controls["decay_sec"] is not None:
                decay_s = max(0.3, min(12.0, float(controls["decay_sec"])))
                # Map decay_sec (0.3..12s) musically to Feedback (0.20..0.72)
                fb_norm = 0.20 + 0.52 * (math.log(decay_s / 0.3) / math.log(12.0 / 0.3))
                fx["normalized"]["Feedback"] = round(max(0.15, min(0.75, fb_norm)), 4)
            delay_sync = str(controls.get("delay_sync") or controls.get("predelay_sync") or "").strip().upper()
            if delay_sync:
                sync_16th_map = {"1/16": "1", "1/8": "2", "1/8D": "3", "1/4": "4", "1/4D": "6", "1/2": "8"}
                if delay_sync in sync_16th_map:
                    if is_echo:
                        fx["raw"]["L 16th"] = sync_16th_map[delay_sync]
                    else:
                        fx["raw"]["L 16th"] = sync_16th_map[delay_sync]
                        fx["raw"]["R 16th"] = sync_16th_map[delay_sync]
        else:
            fx["normalized"]["Dry/Wet"] = round(wet_pct / 100.0, 4)
            is_legacy_reverb = fx_cls == "reverb"
            if is_legacy_reverb:
                fx["raw"]["PreDelay"] = f"{predelay_ms:.1f} ms"
                if "decay_sec" in controls and controls["decay_sec"] is not None:
                    decay_s = max(0.3, min(12.0, float(controls["decay_sec"])))
                    fx["raw"]["Decay Time"] = f"{decay_s:.2f} s"
            else:
                # Live 12 Hybrid Reverb uses 'Predelay Sync', 'Predelay', and 'Decay'
                fx["raw"]["Predelay Sync"] = 0.0
                fx["raw"]["Predelay"] = f"{predelay_ms:.1f} ms"
                if "decay_sec" in controls and controls["decay_sec"] is not None:
                    decay_s = max(0.3, min(12.0, float(controls["decay_sec"])))
                    fx["raw"]["Decay"] = f"{decay_s:.2f} s"

    elif chain_type == "bus_glue":
        glue_amt = max(0.0, min(100.0, float(controls.get("glue", 35.0)))) / 100.0
        gc = _entry("[AI:BG] Glue Compressor")
        gc["raw"]["Threshold"] = round(-16.0 * glue_amt, 2)
        gc["normalized"]["Dry/Wet"] = min(1.0, 0.35 + 0.65 * glue_amt) if glue_amt > 0 else 0.0
        gc["raw"]["Peak Clip In"] = 1.0

        if "low_cut_hz" in controls and controls["low_cut_hz"] is not None:
            hz = max(20.0, min(300.0, float(controls["low_cut_hz"])))
            eq = _entry("[AI:BG] EQ Eight")
            eq["raw"]["1 Filter On A"] = 1.0
            eq["raw"]["1 Filter Type A"] = 1.0
            eq["normalized"]["1 Frequency A"] = hz_to_eq8_norm(hz)
        if "air_db" in controls and controls["air_db"] is not None:
            air = max(-3.0, min(3.0, float(controls["air_db"])))
            eq = _entry("[AI:BG] EQ Eight")
            eq["raw"]["4 Filter On A"] = 1.0
            eq["raw"]["4 Filter Type A"] = 5.0
            eq["normalized"]["4 Frequency A"] = hz_to_eq8_norm(10000.0)
            eq["raw"]["4 Gain A"] = air
        if "warmth" in controls and controls["warmth"] is not None:
            w_amt = max(0.0, min(100.0, float(controls["warmth"]))) / 100.0
            sat = _entry("[AI:BG] Saturator")
            sat["normalized"]["Drive"] = 0.50 + 0.16 * w_amt
            sat["normalized"]["Dry/Wet"] = 0.45 * w_amt
            sat["normalized"]["Output"] = max(0.75, 1.0 - 0.10 * w_amt)

    else:
        raise ValueError(f"Unknown chain_type: {chain_type!r}")

    return plan


def match_existing_device_index(
    devices: list[dict[str, Any]],
    *,
    tag: str,
    class_names: tuple[str, ...],
    used_indices: set[int],
) -> int | None:
    """Match an already-loaded device by tag name first, then by Live class_name (isolating [AI:*] chains)."""
    tag_lower = tag.lower()
    for dev in devices:
        idx = int(dev["index"])
        if idx in used_indices:
            continue
        if str(dev.get("name", "")).lower() == tag_lower:
            return idx

    tag_prefix = ""
    if tag_lower.startswith("[ai:") and "]" in tag_lower:
        tag_prefix = tag_lower[: tag_lower.index("]") + 1]

    cls_set = {c.lower() for c in class_names}
    for dev in devices:
        idx = int(dev["index"])
        if idx in used_indices:
            continue
        dev_name_lower = str(dev.get("name", "")).lower()
        # Only reuse devices belonging to the same [AI:*] chain prefix; never hijack user-added devices
        # or devices owned by another semantic chain (e.g. [AI:CS] EQ Eight vs [AI:OTT] EQ Eight).
        if tag_prefix and not dev_name_lower.startswith(tag_prefix):
            continue
        if str(dev.get("class_name", "")).lower() in cls_set:
            return idx
    return None


def _apply_pump_duck_slot_automation(
    *,
    track_ref: int | str,
    device_ref: int | str,
    param_name: str,
    active_val: float,
    controls: dict[str, Any],
    session_clips: list[dict[str, Any]],
    write_clip_auto_fn: Callable[[int | str, int, int | str, str, list[dict[str, float]]], dict[str, Any]] | None,
) -> tuple[dict[str, Any] | None, str | None, list[str]]:
    """Optionally write flat clip automation envelopes for pump_duck so Intro/Build-Up slots stay clean."""
    raw_active = controls.get("active_slots")
    raw_bypass = controls.get("bypass_slots")
    warnings: list[str] = []

    clip_lens: dict[int, float] = {}
    for c in session_clips:
        if "slot_index" in c:
            clip_lens[int(c["slot_index"])] = max(0.25, float(c.get("length_beats", 16.0)))

    if raw_active is None and raw_bypass is None:
        if len(clip_lens) > 1:
            slots_list = sorted(clip_lens.keys())
            return (
                None,
                (
                    f"Track has multiple Session clips (slots {slots_list}). Because pump_duck is a track-level effect, "
                    "pass active_slots=[<drop_slot>] or bypass_slots=[<buildup_slot>] in controls to auto-write flat "
                    f"'{param_name}' clip envelopes so Intro/Build-Up chords do not pump."
                ),
                warnings,
            )
        return None, None, warnings

    if write_clip_auto_fn is None:
        warnings.append("Clip automation callback unavailable; active_slots/bypass_slots could not be written.")
        return None, None, warnings

    if raw_active is not None and raw_bypass is not None:
        eff_active = [int(s) for s in raw_active]
        eff_bypass = [int(s) for s in raw_bypass if int(s) not in set(eff_active)]
    elif raw_active is not None:
        eff_active = [int(s) for s in raw_active]
        eff_bypass = [s for s in sorted(clip_lens) if s not in set(eff_active)]
    else:
        eff_bypass = [int(s) for s in raw_bypass]
        eff_active = [s for s in sorted(clip_lens) if s not in set(eff_bypass)]

    written_active: list[int] = []
    written_bypass: list[int] = []
    for slot_idx in eff_bypass:
        length = clip_lens.get(slot_idx, 16.0)
        try:
            write_clip_auto_fn(
                track_ref,
                slot_idx,
                device_ref,
                param_name,
                [{"time": 0.0, "length": length, "value": 0.0}],
            )
            written_bypass.append(slot_idx)
        except Exception as exc:
            warnings.append(f"Could not write pump_duck bypass envelope on slot {slot_idx}: {exc}")

    clamped_active = round(max(0.0, min(1.0, float(active_val))), 5)
    for slot_idx in eff_active:
        length = clip_lens.get(slot_idx, 16.0)
        try:
            write_clip_auto_fn(
                track_ref,
                slot_idx,
                device_ref,
                param_name,
                [{"time": 0.0, "length": length, "value": clamped_active}],
            )
            written_active.append(slot_idx)
        except Exception as exc:
            warnings.append(f"Could not write pump_duck active envelope on slot {slot_idx}: {exc}")

    return (
        {
            "device_ref": device_ref,
            "param_name": param_name,
            "active_value": clamped_active,
            "active_slots": written_active,
            "bypass_slots": written_bypass,
        },
        None,
        warnings,
    )


def _apply_post_chain_routing(
    *,
    chain_type: str,
    track_ref: int | str,
    detail: dict[str, Any],
    controls: dict[str, Any],
    result: dict[str, Any],
    warnings: list[str],
    set_mixer_fn: Callable[[list[dict[str, Any]]], dict[str, Any]] | None,
    set_track_routing_fn: Callable[[int | str, str | None, str | None], dict[str, Any]] | None,
) -> None:
    """Apply post-device routing/sends for space_send and bus_glue (shared across Track A .adg and Track B native)."""
    if chain_type == "space_send" and controls.get("source_sends") and set_mixer_fn is not None:
        raw_sends = controls["source_sends"]
        send_key = str(track_ref)
        if send_key.lower().startswith("return:"):
            send_key = send_key.split(":", 1)[1]
        elif detail.get("kind") == "return" and detail.get("index") is not None:
            send_key = str(detail["index"])
        if isinstance(raw_sends, dict):
            updates = [
                {"track_ref": src_t, "sends": {send_key: val}}
                for src_t, val in raw_sends.items()
            ]
            if updates:
                try:
                    result["sends_applied"] = set_mixer_fn(updates)
                except Exception as exc:
                    warnings.append(f"Could not apply space_send source_sends: {exc}")

    if chain_type == "bus_glue" and controls.get("source_tracks") and set_track_routing_fn is not None:
        bus_name = str(detail.get("name") or track_ref)
        routed_sources: list[str] = []
        try:
            set_track_routing_fn(track_ref, None, "in")
        except Exception as exc:
            warnings.append(f"Could not set monitor_state='in' on bus '{bus_name}': {exc}")
        for src_t in controls["source_tracks"]:
            try:
                set_track_routing_fn(src_t, bus_name, None)
                routed_sources.append(str(src_t))
            except Exception as exc:
                warnings.append(f"Could not route '{src_t}' to bus '{bus_name}': {exc}")
        result["routed_source_tracks"] = routed_sources


def apply_semantic_chain(
    *,
    track_ref: int | str,
    chain_type: str,
    controls: dict[str, Any],
    get_track_detail_fn: Callable[[int | str], dict[str, Any]],
    search_uri_fn: Callable[[str, str | None], str | None],
    load_device_fn: Callable[[int | str, str, str | None], dict[str, Any]],
    set_params_fn: Callable[[int | str, int | str, dict[str, float | str], bool], dict[str, Any]],
    write_clip_auto_fn: Callable[[int | str, int, int | str, str, list[dict[str, float]]], dict[str, Any]] | None = None,
    set_device_routing_fn: Callable[[int | str, int | str, str, str], dict[str, Any]] | None = None,
    set_mixer_fn: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    set_track_routing_fn: Callable[[int | str, str | None, str | None], dict[str, Any]] | None = None,
    delete_device_fn: Callable[[int | str, int | str], dict[str, Any]] | None = None,
    bpm: float = 120.0,
) -> dict[str, Any]:
    """Execute dual-track semantic chain: prefer .adg Macro Rack, auto-fallback to native Live 12 chain."""
    if chain_type not in CHAIN_SPECS:
        raise ValueError(
            f"Unsupported chain_type {chain_type!r}. Choose from: {', '.join(CHAIN_SPECS)}"
        )

    spec = CHAIN_SPECS[chain_type]
    adg_name = spec["adg_name"]
    detail = get_track_detail_fn(track_ref)
    existing_devices: list[dict[str, Any]] = list(detail.get("devices") or [])
    session_clips: list[dict[str, Any]] = list(detail.get("session_clips") or [])

    # ------------------------------------------------------------------
    # Track A: Prefer user-installed .adg Macro Rack if present on track or in index
    # ------------------------------------------------------------------
    adg_idx = None
    for dev in existing_devices:
        if adg_name.lower() in str(dev.get("name", "")).lower():
            adg_idx = int(dev["index"])
            break

    if adg_idx is None:
        adg_uri = search_uri_fn(adg_name, "user_library")
        if adg_uri:
            load_res = load_device_fn(track_ref, adg_uri, adg_name)
            added = load_res.get("added_devices") or []
            if added:
                adg_idx = int(added[0]["index"])

    if adg_idx is not None:
        macro_updates: dict[str, float] = {}
        for ctrl_key, ctrl_val in controls.items():
            if ctrl_val is None or ctrl_key not in spec["adg_macros"]:
                continue
            macro_name, mapper = spec["adg_macros"][ctrl_key]
            macro_updates[macro_name] = float(mapper(ctrl_val))

        applied = (
            set_params_fn(track_ref, adg_idx, macro_updates, True)
            if macro_updates
            else {"applied": [], "warnings": []}
        )
        adg_warnings = list(applied.get("warnings", []))
        result_adg: dict[str, Any] = {
            "mode": "adg_rack",
            "chain_type": chain_type,
            "track_ref": track_ref,
            "device_index": adg_idx,
            "rack_name": adg_name,
            "applied": applied.get("applied", []),
            "warnings": adg_warnings,
        }
        if chain_type == "pump_duck":
            duck_norm = max(0.0, min(1.0, float(controls.get("duck_amount", 40.0)) / 100.0))
            auto_res, hint, auto_warns = _apply_pump_duck_slot_automation(
                track_ref=track_ref,
                device_ref=adg_idx,
                param_name="Duck Amount",
                active_val=duck_norm,
                controls=controls,
                session_clips=session_clips,
                write_clip_auto_fn=write_clip_auto_fn,
            )
            adg_warnings.extend(auto_warns)
            if auto_res:
                result_adg["clip_automation_applied"] = auto_res
            if hint:
                result_adg["hint"] = hint
        elif chain_type == "sidechain_duck" and controls.get("source_track"):
            adg_warnings.append(
                "Loaded custom .adg Rack 'AI_SidechainDuck'; verify internal Compressor sidechain input routing "
                f"points to '{controls['source_track']}'."
            )
        _apply_post_chain_routing(
            chain_type=chain_type,
            track_ref=track_ref,
            detail=detail,
            controls=controls,
            result=result_adg,
            warnings=adg_warnings,
            set_mixer_fn=set_mixer_fn,
            set_track_routing_fn=set_track_routing_fn,
        )
        return result_adg

    # ------------------------------------------------------------------
    # Track B: Zero-config native Live 12 Suite device chain fallback
    # ------------------------------------------------------------------
    used_indices: set[int] = set()
    device_indices: dict[str, int] = {}
    device_classes: dict[str, str] = {}
    loaded_now: list[str] = []
    warnings: list[str] = []

    native_devices_list = list(spec["native_devices"])
    if chain_type == "space_send" and str(controls.get("space_type", "reverb")).strip().lower() == "delay":
        native_devices_list = [
            NativeDeviceSpec("[AI:SP] EQ Eight", "EQ Eight", ("Eq8",)),
            NativeDeviceSpec(
                "[AI:SP] Space FX",
                "Echo",
                ("Echo", "Delay"),
                "audio_effects",
                fallback_browser_query="Delay",
            ),
        ]

    for dev_spec in native_devices_list:
        idx = match_existing_device_index(
            existing_devices,
            tag=dev_spec.tag,
            class_names=dev_spec.class_names,
            used_indices=used_indices,
        )
        matched_cls = ""
        if idx is not None:
            for d in existing_devices:
                if int(d["index"]) == idx:
                    matched_cls = str(d.get("class_name", ""))
                    break
        if idx is None:
            loaded_label = dev_spec.browser_query
            uri = search_uri_fn(dev_spec.browser_query, dev_spec.category)
            if not uri and dev_spec.fallback_browser_query:
                uri = search_uri_fn(dev_spec.fallback_browser_query, dev_spec.category)
                if uri:
                    loaded_label = dev_spec.fallback_browser_query
                    warnings.append(
                        f"Factory preset '{dev_spec.browser_query}' not found in quick index; "
                        f"fell back to '{dev_spec.fallback_browser_query}'. "
                        f"Run sync_browser_index(categories=['{dev_spec.category}'], max_depth=3) "
                        f"to index '{dev_spec.browser_query}'."
                    )
            if not uri:
                warnings.append(
                    f"Could not locate native device '{dev_spec.browser_query}' in browser index; "
                    "run sync_browser_index first."
                )
                continue
            load_res = load_device_fn(track_ref, uri, dev_spec.tag)
            added = load_res.get("added_devices") or []
            if added:
                idx = int(added[0]["index"])
                matched_cls = str(added[0].get("class_name", ""))
                existing_devices.append(added[0])
                loaded_now.append(loaded_label)
            else:
                warnings.append(f"Loaded '{loaded_label}' but could not resolve its index.")
                continue
        used_indices.add(idx)
        device_indices[dev_spec.tag] = idx
        if matched_cls:
            device_classes[dev_spec.tag] = matched_cls

    native_plan = compute_native_param_plan(
        chain_type, controls, device_classes=device_classes, bpm=bpm
    )

    applied_all: list[dict[str, Any]] = []
    for tag, param_groups in native_plan.items():
        if tag not in device_indices:
            continue
        dev_idx = device_indices[tag]
        if param_groups["raw"]:
            res_raw = set_params_fn(track_ref, dev_idx, param_groups["raw"], False)
            applied_all.extend(res_raw.get("applied", []))
            warnings.extend(res_raw.get("warnings", []))
        if param_groups["normalized"]:
            res_norm = set_params_fn(track_ref, dev_idx, param_groups["normalized"], True)
            applied_all.extend(res_norm.get("applied", []))
            warnings.extend(res_norm.get("warnings", []))

    result_native: dict[str, Any] = {
        "mode": "native_chain_fallback",
        "chain_type": chain_type,
        "track_ref": track_ref,
        "loaded_devices": loaded_now,
        "device_indices": device_indices,
        "applied": applied_all,
        "warnings": warnings,
    }

    # True Sidechain routing for `sidechain_duck` with automatic fallback to `pump_duck`
    if chain_type == "sidechain_duck" and "[AI:SC] Compressor" in device_indices:
        src_track = str(controls.get("source_track", "Drums"))
        tap_pt = str(controls.get("tap_point", "Post FX"))
        comp_idx = device_indices["[AI:SC] Compressor"]
        fallback_reason: str | None = None
        if set_device_routing_fn is not None:
            try:
                route_res = set_device_routing_fn(track_ref, comp_idx, src_track, tap_pt)
                result_native["sidechain_routing"] = route_res
                result_native["mode"] = "true_sidechain"
                warnings.extend(route_res.get("warnings", []))
            except Exception as exc:
                fallback_reason = str(exc)
        else:
            fallback_reason = "Device routing callback unavailable."

        if fallback_reason is not None and bool(controls.get("fallback_to_pump_duck", True)):
            # Clean up unrouted [AI:SC] Compressor before falling back so no orphan active compressor remains
            if delete_device_fn is not None:
                try:
                    delete_device_fn(track_ref, comp_idx)
                except Exception as del_exc:
                    warnings.append(f"Could not remove unused [AI:SC] Compressor before fallback: {del_exc}")
            else:
                try:
                    set_params_fn(track_ref, comp_idx, {"Device On": 0.0}, False)
                except Exception:
                    pass

            pd_controls = {
                "duck_amount": controls.get("duck_amount", 50.0),
                "rate": controls.get("rate", "1/4"),
                "shape": controls.get("shape", "smooth"),
            }
            if "active_slots" in controls:
                pd_controls["active_slots"] = controls["active_slots"]
            if "bypass_slots" in controls:
                pd_controls["bypass_slots"] = controls["bypass_slots"]
            fb = apply_semantic_chain(
                track_ref=track_ref,
                chain_type="pump_duck",
                controls=pd_controls,
                get_track_detail_fn=get_track_detail_fn,
                search_uri_fn=search_uri_fn,
                load_device_fn=load_device_fn,
                set_params_fn=set_params_fn,
                write_clip_auto_fn=write_clip_auto_fn,
                delete_device_fn=delete_device_fn,
                bpm=bpm,
            )
            fb["requested_chain_type"] = "sidechain_duck"
            fb["mode"] = "pump_duck_fallback"
            fb["fallback_reason"] = fallback_reason
            fb["warnings"] = list(fb.get("warnings", [])) + [
                f"True sidechain routing failed ({fallback_reason}); removed unused [AI:SC] Compressor and fell back to Auto Pan `pump_duck`."
            ]
            return fb
        if fallback_reason is not None:
            warnings.append(f"True sidechain routing failed: {fallback_reason}")

    _apply_post_chain_routing(
        chain_type=chain_type,
        track_ref=track_ref,
        detail=detail,
        controls=controls,
        result=result_native,
        warnings=warnings,
        set_mixer_fn=set_mixer_fn,
        set_track_routing_fn=set_track_routing_fn,
    )
    if chain_type == "pump_duck" and "[AI:PD] Auto Pan" in device_indices:
        ap_idx = device_indices["[AI:PD] Auto Pan"]
        ap_norm = native_plan.get("[AI:PD] Auto Pan", {}).get("normalized", {})
        ap_amt_param = "LFO Amount" if "LFO Amount" in ap_norm else "Amount"
        active_amt = float(ap_norm.get(ap_amt_param, 0.34))
        auto_res, hint, auto_warns = _apply_pump_duck_slot_automation(
            track_ref=track_ref,
            device_ref=ap_idx,
            param_name=ap_amt_param,
            active_val=active_amt,
            controls=controls,
            session_clips=session_clips,
            write_clip_auto_fn=write_clip_auto_fn,
        )
        warnings.extend(auto_warns)
        if auto_res:
            result_native["clip_automation_applied"] = auto_res
        if hint:
            result_native["hint"] = hint

    return result_native
