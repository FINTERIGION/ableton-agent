"""Dual-track zero-friction semantic mixing chains (.adg Macro priority + native Live 12 Suite fallback)."""

from __future__ import annotations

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
}


def compute_native_param_plan(
    chain_type: str,
    controls: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Translate semantic controls into per-native-device parameter updates.

    Returns mapping: device_tag -> {"normalized": dict[param, float], "raw": dict[param, float | str]}
    """
    plan: dict[str, dict[str, dict[str, float | str]]] = {}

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
            # Live 12 Utility Stereo Width raw range: 0.0..2.0 (1.0 = 100%)
            util["raw"]["Stereo Width"] = width_pct / 100.0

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

        # Live 12.2+ Auto Pan-Tremolo (AutoPan2): Mode=1.0 is dedicated Tremolo amplitude ducking
        ap["raw"]["Mode"] = 1.0
        ap["raw"]["Phase"] = 0.0  # 0 deg = true mono amplitude ducking
        ap["raw"]["Waveform"] = 2.0  # Sawtooth
        ap["raw"]["Invert"] = 1.0  # Ducks on downbeat, rises smoothly
        ap["normalized"]["Amount"] = 0.85 * duck
        ap["normalized"]["Tremolo Shape"] = 0.75 if shape_str == "sharp" else 0.50
        rate_16th_map = {"1/2": 8.0, "1/4": 4.0, "1/8": 2.0, "1/16": 1.0}
        if rate_str in rate_16th_map:
            ap["raw"]["Time Mode"] = 2.0  # 16th-note sync mode
            ap["raw"]["16th"] = rate_16th_map[rate_str]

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
    """Match an already-loaded device by tag name first, then by Live class_name."""
    tag_lower = tag.lower()
    for dev in devices:
        idx = int(dev["index"])
        if idx in used_indices:
            continue
        if str(dev.get("name", "")).lower() == tag_lower:
            return idx

    cls_set = {c.lower() for c in class_names}
    for dev in devices:
        idx = int(dev["index"])
        if idx in used_indices:
            continue
        if str(dev.get("class_name", "")).lower() in cls_set:
            return idx
    return None


def apply_semantic_chain(
    *,
    track_ref: int | str,
    chain_type: str,
    controls: dict[str, Any],
    get_track_detail_fn: Callable[[int | str], dict[str, Any]],
    search_uri_fn: Callable[[str, str | None], str | None],
    load_device_fn: Callable[[int | str, str, str | None], dict[str, Any]],
    set_params_fn: Callable[[int | str, int | str, dict[str, float | str], bool], dict[str, Any]],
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
        return {
            "mode": "adg_rack",
            "chain_type": chain_type,
            "track_ref": track_ref,
            "device_index": adg_idx,
            "rack_name": adg_name,
            "applied": applied.get("applied", []),
            "warnings": applied.get("warnings", []),
        }

    # ------------------------------------------------------------------
    # Track B: Zero-config native Live 12 Suite device chain fallback
    # ------------------------------------------------------------------
    native_plan = compute_native_param_plan(chain_type, controls)
    used_indices: set[int] = set()
    device_indices: dict[str, int] = {}
    loaded_now: list[str] = []
    warnings: list[str] = []

    for dev_spec in spec["native_devices"]:
        idx = match_existing_device_index(
            existing_devices,
            tag=dev_spec.tag,
            class_names=dev_spec.class_names,
            used_indices=used_indices,
        )
        if idx is None:
            uri = search_uri_fn(dev_spec.browser_query, dev_spec.category)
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
                existing_devices.append(added[0])
                loaded_now.append(dev_spec.browser_query)
            else:
                warnings.append(f"Loaded '{dev_spec.browser_query}' but could not resolve its index.")
                continue
        used_indices.add(idx)
        device_indices[dev_spec.tag] = idx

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

    return {
        "mode": "native_chain_fallback",
        "chain_type": chain_type,
        "track_ref": track_ref,
        "loaded_devices": loaded_now,
        "device_indices": device_indices,
        "applied": applied_all,
        "warnings": warnings,
    }
