"""Semantic instrument sound-sculpting layer for Ableton Live 12 Suite synths and generic devices."""

from __future__ import annotations

from typing import Any

# Curated parameter priority lists per Live 12 instrument class_name (case-insensitive)
CLASS_PARAM_MAPS: dict[str, dict[str, tuple[str, ...]]] = {
    "instrumentvector": {  # Wavetable
        "brightness": ("Filter 1 Freq", "Flt 1 Freq", "Filter 2 Freq"),
        "resonance": ("Filter 1 Res", "Flt 1 Res"),
        "attack": ("Amp Attack", "Env 1 Attack"),
        "release": ("Amp Release", "Env 1 Release"),
        "grit": ("Filter 1 Drive", "Flt 1 Drive", "Osc 1 Effect 1"),
        "width": ("Unison Amount", "Spread"),
        "movement": ("Osc 1 Pos", "LFO 1 Amount"),
        "output_db": ("Volume",),
    },
    "drift": {
        "brightness": ("LP Freq", "Filter Freq"),
        "resonance": ("LP Reso", "Filter Res"),
        "attack": ("Env 1 Attack", "Amp Attack"),
        "release": ("Env 1 Release", "Amp Release"),
        "grit": ("Osc 1 Shape", "Shape Mod", "Drive"),
        "width": ("Drift", "Stereo", "Spread"),
        "movement": ("LFO Amount", "LFO Rate"),
        "output_db": ("Volume", "Gain"),
    },
    "operator": {
        "brightness": ("Filter Freq", "Flt Freq"),
        "resonance": ("Filter Res", "Flt Res"),
        "attack": ("A Attack",),
        "release": ("A Release",),
        "grit": ("B Level", "Shaper Drive"),
        "width": ("Spread",),
        "movement": ("LFO Amt", "LFO Amount"),
        "output_db": ("Volume",),
    },
    "meld": {
        "brightness": ("A Filter Freq", "Filter Freq", "Macro 1"),
        "resonance": ("A Filter Res", "Filter Res"),
        "attack": ("Amp Attack", "A Amp Attack"),
        "release": ("Amp Release", "A Amp Release"),
        "grit": ("A Macro 1", "Drive", "Tone"),
        "width": ("Spread", "Unison", "Stereo"),
        "movement": ("LFO 1 Amount", "A LFO 1 Amt"),
        "output_db": ("Volume", "Output"),
    },
    "originalsimpler": {
        "brightness": ("Filter Freq", "F Freq"),
        "resonance": ("Filter Res", "F Res"),
        "attack": ("Ve Attack", "Vol Attack", "Attack"),
        "release": ("Ve Release", "Vol Release", "Release"),
        "grit": ("Filter Drive", "F Drive"),
        "width": ("Spread",),
        "movement": ("LFO Amount", "L Amount"),
        "output_db": ("Volume",),
    },
    "multisampler": {
        "brightness": ("F Freq", "Filter Freq"),
        "resonance": ("F Res", "Filter Res"),
        "attack": ("Ve Attack", "Vol Attack"),
        "release": ("Ve Release", "Vol Release"),
        "grit": ("F Drive", "Shaper Amt"),
        "width": ("Spread",),
        "movement": ("L 1 Vol", "LFO Amount"),
        "output_db": ("Volume",),
    },
    "ultraanalog": {
        "brightness": ("F1 Freq", "Filter Freq"),
        "resonance": ("F1 Reso", "Filter Res"),
        "attack": ("AEG1 Attack", "Attack"),
        "release": ("AEG1 Rel", "Release"),
        "grit": ("F1 Drive", "Drive"),
        "width": ("Unison Detune", "Spread"),
        "movement": ("LFO1 Speed", "LFO1 Amp"),
        "output_db": ("Volume",),
    },
    "loungelizard": {  # Electric
        "brightness": ("Tone", "Tine Decay"),
        "resonance": ("Damper Tone",),
        "attack": ("M Force", "Mallet Force"),
        "release": ("Damp Bal", "Release"),
        "grit": ("P Amp", "Drive"),
        "width": ("Tine Color",),
        "movement": ("Tremolo", "LFO"),
        "output_db": ("Volume",),
    },
}

# Ordered token fallbacks for unknown presets, Racks, or 3rd-party plugins
_FUZZY_CONTROL_TOKENS: dict[str, tuple[tuple[str, ...], ...]] = {
    "brightness": (("flt", "freq"), ("filter", "freq"), ("lp", "freq"), ("cutoff",), ("bright",), ("tone",)),
    "resonance": (("flt", "res"), ("filter", "res"), ("reso",), ("resonance",)),
    "attack": (("amp", "attack"), ("vol", "attack"), ("env", "attack"), ("attack",)),
    "release": (("amp", "release"), ("vol", "release"), ("env", "release"), ("release",)),
    "grit": (("drive",), ("saturat",), ("shaper",), ("distort",), ("grit",)),
    "width": (("unison",), ("spread",), ("width",), ("stereo",), ("chorus",)),
    "movement": (("lfo", "amt"), ("lfo", "amount"), ("wt", "pos"), ("osc", "pos"), ("mod", "depth"), ("tremolo",)),
    "output_db": (("volume",), ("output",), ("gain",)),
}

SUPPORTED_SCULPT_CONTROLS: tuple[str, ...] = tuple(_FUZZY_CONTROL_TOKENS.keys())


def _find_matching_param(
    dev_params: list[dict[str, Any]],
    *,
    class_name: str,
    control_key: str,
    used_indices: set[int],
) -> dict[str, Any] | None:
    enabled = [
        p
        for p in dev_params
        if bool(p.get("is_enabled", True)) and int(p.get("index", -1)) not in used_indices
    ]
    cls_low = class_name.strip().lower()
    class_hints = CLASS_PARAM_MAPS.get(cls_low, {}).get(control_key, ())

    # 1. Exact case-insensitive match from curated Live 12 class map
    for hint in class_hints:
        h_low = hint.lower()
        for p in enabled:
            if str(p.get("name", "")).strip().lower() == h_low:
                return p

    # 2. Substring match from curated class map
    for hint in class_hints:
        h_low = hint.lower()
        for p in enabled:
            if h_low in str(p.get("name", "")).strip().lower():
                return p

    # 3. Token-priority fuzzy fallback (works on Instrument Racks & 3rd-party synths)
    for token_group in _FUZZY_CONTROL_TOKENS.get(control_key, ()):
        for p in enabled:
            pname = str(p.get("name", "")).strip().lower()
            if all(tok in pname for tok in token_group):
                return p
    return None


def build_sound_sculpt_plan(
    *,
    class_name: str,
    dev_params: list[dict[str, Any]],
    controls: dict[str, Any],
    mode: str = "absolute",
) -> dict[str, Any]:
    """Translate semantic sound-design controls into normalized/raw device parameter updates.

    controls:
      - brightness, resonance, attack, release, grit, width, movement:
        * mode='absolute' (default): 0..100 scale
        * mode='relative': -100..+100 percentage-point delta from current normalized value
      - output_db: target dB string (e.g. -6.0 -> '-6.0 dB')
    """
    mode_norm = mode.strip().lower()
    if mode_norm not in ("absolute", "relative"):
        raise ValueError(f"sculpt_sound mode must be 'absolute' or 'relative', got {mode!r}.")

    norm_updates: dict[str, float] = {}
    raw_updates: dict[str, str | float] = {}
    matched: list[dict[str, Any]] = []
    unmatched: list[str] = []
    used_indices: set[int] = set()

    for raw_key, raw_val in controls.items():
        if raw_val is None:
            continue
        key = str(raw_key).strip().lower()
        if key not in _FUZZY_CONTROL_TOKENS:
            unmatched.append(raw_key)
            continue

        param = _find_matching_param(
            dev_params,
            class_name=class_name,
            control_key=key,
            used_indices=used_indices,
        )
        if param is None:
            unmatched.append(raw_key)
            continue

        used_indices.add(int(param["index"]))
        pname = str(param["name"])
        cur_norm = float(param.get("normalized_value", 0.5))

        if key == "output_db":
            db_val = max(-24.0, min(6.0, float(raw_val)))
            raw_updates[pname] = f"{db_val:.1f} dB"
            matched.append({"control": key, "param": pname, "target": f"{db_val:.1f} dB"})
            continue

        val_f = float(raw_val)
        if mode_norm == "relative":
            delta = max(-1.0, min(1.0, val_f / 100.0))
            target_norm = max(0.0, min(1.0, cur_norm + delta))
        else:
            # Accept either 0..100 or -1..1? Standardize 0..100 cleanly
            target_norm = max(0.0, min(1.0, val_f / 100.0))

        # Protect resonance from harsh self-oscillation (>0.82) unless explicitly pushed to 100
        if key == "resonance":
            target_norm = min(0.85, target_norm * 0.85)

        norm_updates[pname] = round(target_norm, 4)
        matched.append(
            {
                "control": key,
                "param": pname,
                "from_norm": round(cur_norm, 3),
                "to_norm": round(target_norm, 4),
            }
        )

    return {
        "normalized_updates": norm_updates,
        "raw_updates": raw_updates,
        "matched": matched,
        "unmatched_controls": unmatched,
    }
