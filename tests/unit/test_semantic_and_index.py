"""Unit tests for SQLite FTS5 index, dual-track semantic chains, and Live VolumeMapper."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.music.semantic_chains import apply_semantic_chain

# Import pure-stdlib VolumeMapper directly from Remote Script for verification
REMOTE_HANDLERS_PARENT = Path(__file__).resolve().parents[2] / "remote_script"
if str(REMOTE_HANDLERS_PARENT) not in sys.path:
    sys.path.insert(0, str(REMOTE_HANDLERS_PARENT))

from AbletonAgent.handlers.browser import find_browser_item_by_uri  # noqa: E402
from AbletonAgent.handlers.common import resolve_parameter  # noqa: E402
from AbletonAgent.handlers.devices import resolve_value_from_display_string  # noqa: E402
from AbletonAgent.handlers.mixer import VolumeMapper  # noqa: E402


def test_browser_index_fts5_bilingual_and_exact_boost(tmp_path):
    store = BrowserIndexStore(tmp_path / "idx.db")
    store.upsert_items(
        [
            {"uri": "query:AudioFx#EQ8_preset", "name": "EQ Eight Warm Vocal.adv", "category": "audio_effects", "path": "audio_effects/EQ Eight/Presets/EQ Eight Warm Vocal.adv"},
            {"uri": "query:AudioFx#EQ8", "name": "EQ Eight", "category": "audio_effects", "path": "audio_effects/EQ Eight"},
            {"uri": "query:Sounds#Rhodes1", "name": "Warm Rhodes MK1.adg", "category": "sounds", "path": "sounds/Piano & Keys/Warm Rhodes MK1.adg"},
            {"uri": "query:Drums#BoomBap", "name": "Dusty Boom Bap Kit.adg", "category": "drums", "path": "drums/Dusty Boom Bap Kit.adg"},
        ]
    )

    assert store.find_exact_device_uri("EQ Eight", category="audio_effects") == "query:AudioFx#EQ8"

    # Chinese synonym search: 电钢 -> Rhodes/Electric
    hits_zh = store.search("电钢")
    assert hits_zh and hits_zh[0]["uri"] == "query:Sounds#Rhodes1"

    # Lo-fi synonym search -> Dusty Boom Bap Kit
    hits_lofi = store.search("lofi", category="drums")
    assert hits_lofi and hits_lofi[0]["uri"] == "query:Drums#BoomBap"

    # v0.2 genre & OTT synonyms
    store.upsert_items(
        [
            {"uri": "query:AudioFx#OTT", "name": "OTT.adv", "category": "audio_effects", "path": "audio_effects/Multiband Dynamics/OTT.adv"},
            {"uri": "query:Sounds#Supersaw", "name": "Lush Supersaw Unison.adv", "category": "sounds", "path": "sounds/Synth Lead/Lush Supersaw Unison.adv"},
            {"uri": "query:Sounds#ChillPad", "name": "Ethereal Chillstep Pad.adv", "category": "sounds", "path": "sounds/Pad/Ethereal Chillstep Pad.adv"},
            {"uri": "query:Sounds#Wobble", "name": "Dubstep Wobble Bass.adv", "category": "sounds", "path": "sounds/Bass/Dubstep Wobble Bass.adv"},
        ]
    )
    assert store.search("超锯齿")[0]["uri"] == "query:Sounds#Supersaw"
    assert store.search("摇摆贝斯")[0]["uri"] == "query:Sounds#Wobble"
    assert store.search("多段压缩")[0]["uri"] == "query:AudioFx#OTT"
    assert store.search("chillstep")[0]["uri"] == "query:Sounds#ChillPad"
    assert store.find_exact_device_uri("OTT", category="audio_effects") == "query:AudioFx#OTT"
    assert store.get_item_by_uri("query:AudioFx#OTT")["category"] == "audio_effects"


def test_semantic_chain_dual_track_fallback_and_idempotency():
    track_devices: list[dict] = []
    param_calls: list[tuple] = []

    def _get_detail(_tref):
        return {"devices": list(track_devices)}

    uri_map = {
        "EQ Eight": "uri:eq8",
        "Compressor": "uri:comp",
        "Saturator": "uri:sat",
        "Utility": "uri:util",
        "Glue Compressor": "uri:glue",
        "Limiter": "uri:lim",
    }
    class_map = {
        "uri:eq8": "Eq8",
        "uri:comp": "Compressor2",
        "uri:sat": "Saturator",
        "uri:util": "StereoGain",
        "uri:glue": "GlueCompressor",
        "uri:lim": "Limiter",
    }

    def _search_uri(query, _cat):
        return uri_map.get(query)

    def _load_device(_tref, uri, rename_to):
        idx = len(track_devices)
        dev = {"index": idx, "name": rename_to or uri, "class_name": class_map[uri]}
        track_devices.append(dev)
        return {"added_devices": [dev]}

    def _set_params(tref, dref, params, normalized):
        param_calls.append((dref, params, normalized))
        return {"applied": [{"name": k, "value": v} for k, v in params.items()], "warnings": []}

    # First call: no .adg present -> auto-assembles 4 native devices
    res1 = apply_semantic_chain(
        track_ref=0,
        chain_type="channel_strip",
        controls={"low_cut_hz": 160, "warmth": 40, "punch": 35, "stereo_width": 120},
        get_track_detail_fn=_get_detail,
        search_uri_fn=_search_uri,
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert res1["mode"] == "native_chain_fallback"
    assert len(res1["loaded_devices"]) == 4
    assert len(track_devices) == 4

    # Second call: idempotently reuses all 4 existing devices (zero new loads!)
    res2 = apply_semantic_chain(
        track_ref=0,
        chain_type="channel_strip",
        controls={"low_cut_hz": 200},
        get_track_detail_fn=_get_detail,
        search_uri_fn=_search_uri,
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert res2["loaded_devices"] == []
    assert len(track_devices) == 4

    # Master chain hard-clamps ceiling_db <= -1.0 even if caller passes 0.0
    track_devices.clear()
    param_calls.clear()
    res_m = apply_semantic_chain(
        track_ref="master",
        chain_type="master_chain",
        controls={"glue": 30, "loudness": 50, "ceiling_db": 0.0},
        get_track_detail_fn=_get_detail,
        search_uri_fn=_search_uri,
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert res_m["mode"] == "native_chain_fallback"
    limiter_raw_calls = [p for (_d, p, norm) in param_calls if not norm and "Ceiling" in p]
    limiter_norm_calls = [p for (_d, p, norm) in param_calls if norm and "Input Gain" in p]
    assert limiter_raw_calls and limiter_raw_calls[0]["Ceiling"] == "-1.0 dB"
    assert limiter_raw_calls[0]["Mode"] == 2.0
    assert limiter_raw_calls[0]["Auto"] == 1.0
    assert limiter_norm_calls and limiter_norm_calls[0]["Input Gain"] > 0.50


def test_semantic_chain_prefers_adg_rack_when_available():
    calls = []
    res = apply_semantic_chain(
        track_ref=0,
        chain_type="pump_duck",
        controls={"duck_amount": 50, "shape": "sharp"},
        get_track_detail_fn=lambda _: {"devices": [{"index": 2, "name": "AI_PumpDuck", "class_name": "AudioEffectGroupDevice"}]},
        search_uri_fn=lambda _q, _c: None,
        load_device_fn=lambda *a: (_ for _ in ()).throw(AssertionError("Should not reload existing rack")),
        set_params_fn=lambda t, d, p, norm: (calls.append((d, p, norm)) or {"applied": [], "warnings": []}),
    )
    assert res["mode"] == "adg_rack"
    assert res["device_index"] == 2
    assert calls[0][1]["Duck Amount"] == 0.5
    assert calls[0][2] is True


def test_ott_polish_three_tier_and_cross_chain_tag_isolation():
    track_devices: list[dict] = []
    param_calls: list[tuple] = []

    uri_map = {
        "EQ Eight": "uri:eq8",
        "Compressor": "uri:comp",
        "Saturator": "uri:sat",
        "Utility": "uri:util",
        "OTT": "uri:ott",
        "Multiband Dynamics": "uri:mbd",
    }
    class_map = {
        "uri:eq8": "Eq8",
        "uri:comp": "Compressor2",
        "uri:sat": "Saturator",
        "uri:util": "StereoGain",
        "uri:ott": "MultibandDynamics",
        "uri:mbd": "MultibandDynamics",
    }

    def _get_detail(_tref):
        return {"devices": list(track_devices)}

    def _load_device(_tref, uri, rename_to):
        idx = len(track_devices)
        dev = {"index": idx, "name": rename_to or uri, "class_name": class_map[uri]}
        track_devices.append(dev)
        return {"added_devices": [dev]}

    def _set_params(tref, dref, params, normalized):
        param_calls.append((dref, params, normalized))
        return {"applied": [{"name": k, "value": v} for k, v in params.items()], "warnings": []}

    # 1. Stack channel_strip first on track
    cs = apply_semantic_chain(
        track_ref=0,
        chain_type="channel_strip",
        controls={"low_cut_hz": 150, "warmth": 30},
        get_track_detail_fn=_get_detail,
        search_uri_fn=lambda q, _c: uri_map.get(q),
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert len(cs["loaded_devices"]) == 4

    # 2. Stack ott_polish on SAME track -> must NOT hijack [AI:CS] EQ Eight or [AI:CS] Utility!
    ott = apply_semantic_chain(
        track_ref=0,
        chain_type="ott_polish",
        controls={"amount": 45, "time": "slow", "low_cut_hz": 160, "high_tame_db": -1.5, "output_db": -2.0},
        get_track_detail_fn=_get_detail,
        search_uri_fn=lambda q, _c: uri_map.get(q),
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert ott["mode"] == "native_chain_fallback"
    assert ott["loaded_devices"] == ["Multiband Dynamics", "EQ Eight", "Utility"]
    assert len(track_devices) == 7
    assert ott["device_indices"]["[AI:OTT] EQ Eight"] != cs["device_indices"]["[AI:CS] EQ Eight"]
    assert ott["device_indices"]["[AI:OTT] Utility"] != cs["device_indices"]["[AI:CS] Utility"]

    # Check authentic OTT multiband curve + Time Scaling + Amount applied
    ott_idx = ott["device_indices"]["[AI:OTT] OTT"]
    ott_raw = [p for d, p, norm in param_calls if d == ott_idx and not norm]
    ott_norm = [p for d, p, norm in param_calls if d == ott_idx and norm]
    assert ott_raw[0]["Time Scaling"] == "250 %"
    assert ott_raw[0]["Above Ratio (Low)"] == -0.985
    assert ott_raw[0]["Below Ratio (Low)"] == 0.76
    assert ott_raw[0]["Low-Mid Crossover"] == "88.3 Hz"
    assert ott_raw[0]["Output Gain (Low)"] == 10.3
    assert ott_norm[0]["Amount"] == 0.45

    # Re-calling ott_polish is 100% idempotent (0 new loads)
    ott_again = apply_semantic_chain(
        track_ref=0,
        chain_type="ott_polish",
        controls={"amount": 30},
        get_track_detail_fn=_get_detail,
        search_uri_fn=lambda q, _c: uri_map.get(q),
        load_device_fn=_load_device,
        set_params_fn=_set_params,
    )
    assert ott_again["loaded_devices"] == []

    # 3. User AI_OTTPolish.adg takes top priority
    ott_adg = apply_semantic_chain(
        track_ref=0,
        chain_type="ott_polish",
        controls={"amount": 50, "time": "medium"},
        get_track_detail_fn=lambda _: {"devices": [{"index": 1, "name": "AI_OTTPolish", "class_name": "AudioEffectGroupDevice"}]},
        search_uri_fn=lambda _q, _c: None,
        load_device_fn=lambda *a: (_ for _ in ()).throw(AssertionError("Should not reload")),
        set_params_fn=_set_params,
    )
    assert ott_adg["mode"] == "adg_rack"
    assert ott_adg["device_index"] == 1


def test_remote_script_find_browser_item_expands_non_folder_category_roots():
    class _FakeBrowserItem:
        def __init__(self, name, uri=None, is_folder=False, children=None):
            self.name = name
            self.uri = uri
            self.is_folder = is_folder
            self.children = children or []

    class _FakeApp:
        class _Browser:
            # Live 12 category roots have is_folder=False!
            instruments = _FakeBrowserItem(
                "Instruments",
                is_folder=False,
                children=[_FakeBrowserItem("Drift", uri="query:Synths#Drift", is_folder=False)],
            )
            drums = _FakeBrowserItem("Drums", is_folder=False)
            sounds = _FakeBrowserItem("Sounds", is_folder=False)
            audio_effects = _FakeBrowserItem("Audio Effects", is_folder=False)
            midi_effects = _FakeBrowserItem("MIDI Effects", is_folder=False)
            packs = _FakeBrowserItem("Packs", is_folder=False)
            user_library = _FakeBrowserItem("User Library", is_folder=False)
            user_folders = _FakeBrowserItem("User Folders", is_folder=False)
            samples = _FakeBrowserItem("Samples", is_folder=False)

        browser = _Browser()

    class _FakeCtx:
        browser_uri_cache: dict = {}

        def get_application(self):
            return _FakeApp()

    found = find_browser_item_by_uri(_FakeCtx(), "query:Synths#Drift", category_hint="instruments")
    assert found.name == "Drift"


def test_remote_script_volume_mapper_exact_ableton_taper():
    class _FakeAbletonVolumeParam:
        """Simulates Ableton's nonlinear track volume taper: 0.0=-inf, 0.85=0.0 dB, 1.0=+6.0 dB."""

        min = 0.0
        max = 1.0

        def str_for_value(self, v: float) -> str:
            if v <= 0.001:
                return "-inf dB"
            if v >= 0.85:
                db = 6.0 * ((v - 0.85) / 0.15)
            else:
                db = 20.0 * math.log10((v / 0.85) ** 1.65)
            return f"{db:.2f} dB"

    class _FakeAbletonSendParam:
        """Simulates Ableton's send taper: 0.0=-inf, 1.0=0.0 dB (different curve from volume!)."""

        min = 0.0
        max = 1.0

        def str_for_value(self, v: float) -> str:
            if v <= 0.001:
                return "-inf dB"
            db = 20.0 * math.log10(v**1.8)
            return f"{db:.2f} dB"

    vol_param = _FakeAbletonVolumeParam()
    send_param = _FakeAbletonSendParam()
    mapper = VolumeMapper()

    v_zero = mapper.db_to_value(vol_param, 0.0)
    assert abs(v_zero - 0.85) < 0.002
    db_zero = mapper.value_to_db(vol_param, v_zero)
    assert db_zero is not None and abs(db_zero - 0.0) < 0.05

    v_m6 = mapper.db_to_value(vol_param, -6.0)
    db_m6 = mapper.value_to_db(vol_param, v_m6)
    assert db_m6 is not None and abs(db_m6 - (-6.0)) < 0.05

    # Regression: setting a Send to -10 dB must NOT poison the Track Volume -10 dB cache!
    s_m10 = mapper.db_to_value(send_param, -10.0)
    v_m10 = mapper.db_to_value(vol_param, -10.0)
    assert abs(s_m10 - v_m10) > 0.05
    assert abs((mapper.value_to_db(send_param, s_m10) or 99.0) - (-10.0)) < 0.05
    assert abs((mapper.value_to_db(vol_param, v_m10) or 99.0) - (-10.0)) < 0.05
    assert mapper.db_to_value(send_param, 0.0) == 1.0

    assert mapper.db_to_value(vol_param, -75.0) == 0.0
    assert mapper.db_to_value(vol_param, 6.0) == 1.0


def test_resolve_parameter_strips_stray_quotes_and_physical_display_search():
    class _FakeParam:
        def __init__(self, name, p_min, p_max, fn, quantized=False):
            self.name = name
            self.min = p_min
            self.max = p_max
            self._fn = fn
            self.is_quantized = quantized

        def str_for_value(self, v):
            return self._fn(v)

    class _FakeDev:
        name = "TestDevice"
        parameters = [
            _FakeParam("Filter Cutoff", 0.0, 1.0, lambda v: f"{10.0 * (2200.0 ** v):.1f} Hz"),
            _FakeParam("Ceiling", 0.0, 1.0, lambda v: f"{-24.0 + 24.0 * v:.2f} dB"),
            _FakeParam(
                "Mode",
                0.0,
                2.0,
                lambda v: ["Standard", "Soft Clip", "True Peak"][int(round(v))],
                quantized=True,
            ),
        ]

    p_cut, idx = resolve_parameter(_FakeDev(), '"Filter Cutoff"')
    assert idx == 0 and p_cut.name == "Filter Cutoff"

    raw_160 = resolve_value_from_display_string(p_cut, "160 Hz")
    resolved_hz = float(p_cut.str_for_value(raw_160).replace("Hz", "").strip())
    assert abs(resolved_hz - 160.0) < 1.0

    p_ceil = _FakeDev.parameters[1]
    raw_ceil = resolve_value_from_display_string(p_ceil, "-1.2 dB")
    resolved_db = float(p_ceil.str_for_value(raw_ceil).replace("dB", "").strip())
    assert abs(resolved_db - (-1.2)) < 0.05

    p_mode = _FakeDev.parameters[2]
    assert resolve_value_from_display_string(p_mode, "True Peak") == 2.0


def test_pump_duck_multi_slot_hint_and_auto_clip_envelopes():
    track_devices: list[dict] = [
        {"index": 0, "name": "Wavetable", "class_name": "InstrumentVector"},
    ]
    auto_writes: list[tuple] = []

    def _get_detail(_tref):
        return {
            "devices": list(track_devices),
            "session_clips": [
                {"slot_index": 0, "name": "Drop Chords", "length_beats": 32.0},
                {"slot_index": 1, "name": "Intro Chords", "length_beats": 16.0},
                {"slot_index": 3, "name": "Build Chords", "length_beats": 16.0},
            ],
        }

    def _load_device(_tref, uri, rename_to):
        idx = len(track_devices)
        dev = {"index": idx, "name": rename_to or uri, "class_name": "AutoPan2"}
        track_devices.append(dev)
        return {"added_devices": [dev]}

    def _write_auto(tref, slot_idx, dref, pname, steps):
        auto_writes.append((slot_idx, dref, pname, steps))
        return {"steps_inserted": len(steps)}

    # Without active_slots/bypass_slots on a multi-clip track -> emits helpful hint
    res_hint = apply_semantic_chain(
        track_ref="Supersaw Chords",
        chain_type="pump_duck",
        controls={"duck_amount": 60, "rate": "1/2", "shape": "sharp"},
        get_track_detail_fn=_get_detail,
        search_uri_fn=lambda q, _c: "uri:autopan" if q == "Auto Pan" else None,
        load_device_fn=_load_device,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        write_clip_auto_fn=_write_auto,
    )
    assert "hint" in res_hint and "[0, 1, 3]" in res_hint["hint"]
    assert auto_writes == []

    # With active_slots=[0] -> auto-writes flat Amount=0.0 on slots 1 & 3 and active on slot 0
    res_auto = apply_semantic_chain(
        track_ref="Supersaw Chords",
        chain_type="pump_duck",
        controls={"duck_amount": 60, "rate": "1/2", "shape": "sharp", "active_slots": [0]},
        get_track_detail_fn=_get_detail,
        search_uri_fn=lambda q, _c: "uri:autopan" if q == "Auto Pan" else None,
        load_device_fn=_load_device,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        write_clip_auto_fn=_write_auto,
    )
    assert res_auto["clip_automation_applied"]["active_slots"] == [0]
    assert res_auto["clip_automation_applied"]["bypass_slots"] == [1, 3]
    by_slot = {slot: steps[0]["value"] for slot, _d, _p, steps in auto_writes}
    assert by_slot[0] == pytest.approx(0.51)
    assert by_slot[1] == 0.0
    assert by_slot[3] == 0.0
