"""Regression tests for all v0.2.2 P0-P3 audit fixes (AutoPan2, locators, arrange trim, FTS5 ZH, framing, audio)."""

from __future__ import annotations

import socket
import struct
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from ableton_agent import __version__
from ableton_agent.audio.analyzer import analyze_audio_array
from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.cli import main as cli_main
from ableton_agent.installer.hosts import check_antigravity_plugin_sync, install_antigravity_plugin
from ableton_agent.installer.remote_script import (
    check_remote_script_sync,
    deploy_remote_script,
    read_source_script_version,
)
from ableton_agent.music.semantic_chains import apply_semantic_chain, compute_native_param_plan
from ableton_agent.music.units import interpolate_automation_curve, normalize_note_input

REMOTE_HANDLERS_PARENT = Path(__file__).resolve().parents[2] / "remote_script"
if str(REMOTE_HANDLERS_PARENT) not in sys.path:
    sys.path.insert(0, str(REMOTE_HANDLERS_PARENT))

from AbletonAgent.framing import FramingError, recv_frame  # noqa: E402
from AbletonAgent.handlers.arrangement import (  # noqa: E402
    handle_batch_arrange,
    handle_write_clip_automation,
)
from AbletonAgent.handlers.browser import (  # noqa: E402
    handle_close_browser_scan,
    handle_scan_browser_chunk,
)
from AbletonAgent.handlers.clips import handle_edit_clip_properties  # noqa: E402
from AbletonAgent.handlers.common import CommandError, DeferredResponse  # noqa: E402
from AbletonAgent.handlers.devices import (  # noqa: E402
    _parse_physical_display,
    resolve_value_from_display_string,
)
from AbletonAgent.handlers.song import handle_set_locators, handle_set_song_settings  # noqa: E402


def test_pump_duck_autopan2_and_stereo_width_and_no_user_hijack():
    # 1. AutoPan2 (Live 12.2-12.4+) parameter plan uses real LFO Wave/Mode/16th/Amount/Tremolo Morph
    plan_v2 = compute_native_param_plan(
        "pump_duck",
        {"duck_amount": 50, "rate": "1/2", "shape": "sharp"},
        device_classes={"[AI:PD] Auto Pan": "AutoPan2"},
    )
    ap2 = plan_v2["[AI:PD] Auto Pan"]
    assert ap2["raw"]["Mode"] == 1.0
    assert ap2["raw"]["LFO Wave"] == 4.0
    assert ap2["raw"]["LFO Invert"] == 1.0
    assert ap2["raw"]["LFO Mode"] == 5.0
    assert ap2["raw"]["LFO 16th"] == 8.0
    assert ap2["raw"]["LFO Phase"] == 0.0
    assert "Waveform" not in ap2["raw"]
    assert "Time Mode" not in ap2["raw"]
    assert "Tremolo Shape" not in ap2["normalized"]
    assert ap2["normalized"]["LFO Amount"] == pytest.approx(0.425)
    assert ap2["normalized"]["Tremolo Morph"] == 0.75

    # 2. Legacy Live 12.1 AutoPan still works cleanly
    plan_v1 = compute_native_param_plan(
        "pump_duck",
        {"duck_amount": 50, "rate": "1/4", "shape": "smooth"},
        device_classes={"[AI:PD] Auto Pan": "AutoPan"},
    )
    assert plan_v1["[AI:PD] Auto Pan"]["raw"]["Waveform"] == 2.0
    assert plan_v1["[AI:PD] Auto Pan"]["normalized"]["Amount"] == pytest.approx(0.425)

    # 3. channel_strip stereo_width sends exact percentage display string instead of raw nonlinear float
    cs_plan = compute_native_param_plan("channel_strip", {"stereo_width": 125})
    assert cs_plan["[AI:CS] Utility"]["raw"]["Stereo Width"] == "125 %"

    # 4. Untagged user EQ Eight must NOT be hijacked by channel_strip
    track_devices = [{"index": 0, "name": "EQ Eight", "class_name": "Eq8"}]
    loaded = []

    def _load(_tref, uri, rename_to):
        idx = len(track_devices)
        d = {"index": idx, "name": rename_to, "class_name": "Eq8" if "eq" in uri else "AudioFx"}
        track_devices.append(d)
        loaded.append(rename_to)
        return {"added_devices": [d]}

    res = apply_semantic_chain(
        track_ref=0,
        chain_type="channel_strip",
        controls={"low_cut_hz": 140},
        get_track_detail_fn=lambda _: {"devices": list(track_devices)},
        search_uri_fn=lambda q, cat: None if cat == "user_library" else f"uri:{q.lower().replace(' ', '_')}",
        load_device_fn=_load,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
    )
    assert res["device_indices"]["[AI:CS] EQ Eight"] != 0
    assert "[AI:CS] EQ Eight" in loaded


def test_set_locators_multi_tick_clears_and_creates_without_ghost_cues():
    """Simulate Live 12's real behavior: set_or_delete_cue() only sees current_song_time from previous tick."""

    class _Cue:
        def __init__(self, t: float, name: str):
            self.time = t
            self.name = name

    class _TickedLiveSong:
        def __init__(self):
            self.is_playing = False
            self._pending_time = 32.0
            self._committed_time = 32.0
            self.cue_points = [_Cue(0.0, "OldIntro"), _Cue(16.0, "OldDrop")]

        @property
        def current_song_time(self):
            return self._pending_time

        @current_song_time.setter
        def current_song_time(self, val):
            self._pending_time = float(val)

        def commit_tick(self):
            self._committed_time = self._pending_time

        def stop_playing(self):
            self.is_playing = False

        def set_or_delete_cue(self):
            # Crucially acts on _committed_time (from prior tick), NOT same-tick _pending_time!
            t = self._committed_time
            for i, cp in enumerate(self.cue_points):
                if abs(cp.time - t) <= 0.01:
                    self.cue_points.pop(i)
                    return
            self.cue_points.append(_Cue(t, "1"))

    class _Ctx:
        def __init__(self, song):
            self._song = song
            self._disconnected = False
            self.state_revision = 1
            self.scheduled = []

        def get_song(self):
            return self._song

        def bump_revision(self):
            self.state_revision += 1

        def schedule_message(self, ticks, cb):
            self.scheduled.append(cb)

        def run_all_ticks(self, limit=40):
            for _ in range(limit):
                if not self.scheduled:
                    break
                self._song.commit_tick()
                batch = list(self.scheduled)
                self.scheduled.clear()
                for cb in batch:
                    cb()

    song = _TickedLiveSong()
    ctx = _Ctx(song)

    deferred = handle_set_locators(
        ctx,
        {
            "clear_existing": True,
            "locators": [
                {"name": "Intro", "time_beats": 0.0},
                {"name": "Hook", "time_beats": 64.0},
            ],
        },
    )
    assert isinstance(deferred, DeferredResponse)
    out = {}
    deferred.starter_fn(lambda r: out.setdefault("ok", r), lambda e: out.setdefault("err", e))
    ctx.run_all_ticks()

    assert "ok" in out
    assert out["ok"]["cleared_count"] == 2
    assert [(cp.time, cp.name) for cp in song.cue_points] == [(0.0, "Intro"), (64.0, "Hook")]
    # Original cursor restored cleanly (never left at 64.0)
    assert song.current_song_time == pytest.approx(32.0)


def test_batch_arrange_trims_oversized_clip_and_preserves_middle_sections():
    class _Clip:
        def __init__(self, name: str, start_time: float, length: float, *, is_audio: bool = False):
            self.name = name
            self.start_time = start_time
            self.looping = True
            self.loop_start = 0.0
            self.loop_end = length
            self.start_marker = 0.0
            self.end_marker = length
            self.is_audio_clip = is_audio
            self.warping = True

        @property
        def length(self):
            return self.loop_end - self.loop_start if self.looping else self.end_marker - self.start_marker

        @property
        def end_time(self):
            return self.start_time + self.length

    class _Slot:
        def __init__(self, clip=None):
            self.clip = clip

        @property
        def has_clip(self):
            return self.clip is not None

    class _Track:
        def __init__(self, name: str):
            self.name = name
            self.clip_slots = [_Slot(_Clip("Loop8Bar", 0.0, 32.0))]
            # Existing clips: [0..16] (Intro), [16..48] (Verse - UNTOUCHED!), [48..64] (Outro)
            self.arrangement_clips = [
                _Clip("OldIntro", 0.0, 16.0),
                _Clip("KeepVerse", 16.0, 32.0),
                _Clip("OldOutro", 48.0, 16.0),
            ]

        def delete_clip(self, clip):
            self.arrangement_clips.remove(clip)

        def duplicate_clip_to_arrangement(self, source_clip, cursor):
            self.arrangement_clips.append(_Clip(source_clip.name, cursor, source_clip.length))

    tr = _Track("Chords")
    song = types.SimpleNamespace(tracks=[tr], return_tracks=[], master_track=None)
    ctx = types.SimpleNamespace(get_song=lambda: song)

    res = handle_batch_arrange(
        ctx,
        {
            "overwrite": True,
            "repeat_to_fill": True,
            "placements": [
                {"track_ref": 0, "slot_index": 0, "start_beat": 0.0, "end_beat": 16.0},
                {"track_ref": 0, "slot_index": 0, "start_beat": 48.0, "end_beat": 64.0},
            ],
        },
    )
    assert res["removed_clips"] == 2
    assert res["trimmed_clips"] == 2
    # Source Session clip braces were fully restored to 32.0 beats!
    assert tr.clip_slots[0].clip.length == pytest.approx(32.0)
    # Untouched middle clip [16..48] survived, and new stamped clips fit [0..16] and [48..64] with ZERO bleed!
    by_name = sorted((c.start_time, c.end_time, c.name) for c in tr.arrangement_clips)
    assert by_name == [
        (0.0, 16.0, "Loop8Bar"),
        (16.0, 48.0, "KeepVerse"),
        (48.0, 64.0, "Loop8Bar"),
    ]


def test_edit_clip_properties_ordering_and_arr_automation_rejection():
    class _StrictClip:
        def __init__(self):
            self.name = "AudioLoop"
            self.is_audio_clip = True
            self.is_arrangement_clip = True
            self._warping = False
            self._looping = False
            self._loop_start = 0.0
            self._loop_end = 8.0
            self.start_time = 0.0
            self.end_time = 8.0
            self.length = 8.0

        @property
        def warping(self):
            return self._warping

        @warping.setter
        def warping(self, v):
            self._warping = bool(v)

        @property
        def looping(self):
            return self._looping

        @looping.setter
        def looping(self, v):
            if v and not self._warping:
                raise RuntimeError("Cannot enable looping on unwarped audio clip")
            self._looping = bool(v)

        @property
        def loop_start(self):
            return self._loop_start

        @loop_start.setter
        def loop_start(self, v):
            if v >= self._loop_end:
                raise RuntimeError("Cannot set LoopStart behind LoopEnd")
            self._loop_start = float(v)

        @property
        def loop_end(self):
            return self._loop_end

        @loop_end.setter
        def loop_end(self, v):
            if v <= self._loop_start:
                raise RuntimeError("Cannot set LoopEnd before LoopStart")
            self._loop_end = float(v)

        def create_automation_envelope(self, _p):
            raise RuntimeError("Not a session clip")

    clip = _StrictClip()
    slot = types.SimpleNamespace(has_clip=True, clip=clip)
    tr = types.SimpleNamespace(name="Audio", clip_slots=[slot], arrangement_clips=[clip], devices=[])
    song = types.SimpleNamespace(tracks=[tr], return_tracks=[], master_track=None)
    ctx = types.SimpleNamespace(get_song=lambda: song)

    # Shifting loop_start past old loop_end AND enabling warping+looping simultaneously succeeds cleanly
    res = handle_edit_clip_properties(
        ctx,
        {
            "track_ref": 0,
            "clip_target": {"view": "session", "slot_index": 0},
            "warping": True,
            "looping": True,
            "loop_start_beat": 12.0,
            "loop_end_beat": 16.0,
        },
    )
    assert res["updated"]["warping"] is True
    assert res["updated"]["looping"] is True
    assert res["updated"]["loop_start_beat"] == 12.0
    assert res["updated"]["loop_end_beat"] == 16.0

    # Arrangement clip automation raises structured ERR_LOM_UNSUPPORTED (not ERR_INTERNAL)
    with pytest.raises(CommandError) as exc_info:
        handle_write_clip_automation(
            ctx,
            {
                "track_ref": 0,
                "clip_target": {"view": "arrangement", "start_beat": 0.0},
                "device_ref": "mixer",
                "param_name": "volume",
                "steps": [{"time": 0.0, "length": 4.0, "value": 0.5}],
            },
        )
    assert exc_info.value.code == "ERR_LOM_UNSUPPORTED"


def test_physical_display_degrees_ratios_units_and_precision():
    assert _parse_physical_display("180.0°") == (180.0, "deg")
    assert _parse_physical_display("180 deg") == (180.0, "deg")
    assert _parse_physical_display("4.00 : 1") == (4.0, "ratio")
    assert _parse_physical_display("1 : 4.17") == (4.17, "inv_ratio")
    assert _parse_physical_display("-∞ dB") == (-120.0, "db")

    class _DegParam:
        name = "LFO Phase"
        min = 0.0
        max = 1.0
        is_quantized = False

        def str_for_value(self, v):
            return f"{v * 360.0:.1f}°"

    val_180 = resolve_value_from_display_string(_DegParam(), "180 °")
    assert abs(val_180 - 0.5) < 0.002

    # Unit mismatch ("100 Hz" on a degree param) must raise ERR_INVALID_PARAM
    with pytest.raises(CommandError) as exc_info:
        resolve_value_from_display_string(_DegParam(), "100 Hz")
    assert exc_info.value.code == "ERR_INVALID_PARAM"

    # Quantized 0.1 dB ceiling display hits exact -1.0 dB instead of -1.1 dB
    class _CeilingParam:
        name = "Ceiling"
        min = 0.0
        max = 1.0
        is_quantized = False

        def str_for_value(self, v):
            return f"{-10.0 + 10.0 * v:.1f} dB"

    raw_m1 = resolve_value_from_display_string(_CeilingParam(), "-1.0 dB")
    assert _CeilingParam().str_for_value(raw_m1) == "-1.0 dB"


def test_browser_scanner_descends_into_is_device_presets_and_closes_session():
    ott = types.SimpleNamespace(
        name="OTT.adv", uri="query:AudioFx#OTT", is_loadable=True, is_folder=False, is_device=False, children=[]
    )
    mbd = types.SimpleNamespace(
        name="Multiband Dynamics",
        uri="query:AudioFx#MBD",
        is_loadable=True,
        is_folder=False,
        is_device=True,
        children=[ott],
    )
    ae_root = types.SimpleNamespace(name="Audio Effects", is_folder=False, children=[mbd])
    ctx = types.SimpleNamespace(
        get_application=lambda: types.SimpleNamespace(
            browser=types.SimpleNamespace(audio_effects=ae_root)
        ),
        browser_uri_cache={},
        browser_scan_sessions={},
    )

    res = handle_scan_browser_chunk(
        ctx, {"categories": ["audio_effects"], "max_depth": 3, "max_items": 1}
    )
    assert res["done"] is False
    assert res["scan_id"] in ctx.browser_scan_sessions
    # Closing session explicitly frees Live RAM
    closed = handle_close_browser_scan(ctx, {"scan_id": res["scan_id"]})
    assert closed["closed"] is True
    assert res["scan_id"] not in ctx.browser_scan_sessions

    # Full scan descends into Multiband Dynamics (is_device=True, is_folder=False) and finds OTT.adv
    res_full = handle_scan_browser_chunk(
        ctx, {"categories": ["audio_effects"], "max_depth": 3, "max_items": 50}
    )
    assert {it["name"] for it in res_full["items"]} == {"Multiband Dynamics", "OTT.adv"}


def test_store_chinese_compound_queries_and_punctuation_safety(tmp_path):
    store = BrowserIndexStore(tmp_path / "idx.db")
    store.upsert_items(
        [
            {"uri": "u:1", "name": "Warm Rhodes Pad.adv", "category": "sounds", "path": "sounds/Keys/Warm Rhodes Pad.adv"},
            {"uri": "u:2", "name": "Supersaw Wavetable Synth.adv", "category": "sounds", "path": "sounds/Synth/Supersaw Wavetable Synth.adv"},
        ]
    )
    hits_compound1 = store.search("电钢铺底")
    assert hits_compound1 and hits_compound1[0]["uri"] == "u:1"
    hits_compound2 = store.search("超锯齿合成器")
    assert hits_compound2 and hits_compound2[0]["uri"] == "u:2"
    assert store.search("#") == []
    assert store.search("--") == []


def test_remote_framing_mid_frame_timeout_and_bad_json():
    a, b = socket.socketpair()
    try:
        # Idle timeout (0 bytes sent) -> raises TimeoutError (safe to retry)
        a.settimeout(0.05)
        with pytest.raises(TimeoutError):
            recv_frame(a)

        # Mid-frame timeout (partial header sent) -> raises FramingError (closes desynced conn)
        b.sendall(b"\x00\x00")
        with pytest.raises(FramingError):
            recv_frame(a)
    finally:
        a.close()
        b.close()

    a2, b2 = socket.socketpair()
    try:
        bad_body = b"{not valid json"
        b2.sendall(struct.pack(">I", len(bad_body)) + bad_body)
        with pytest.raises(FramingError):
            recv_frame(a2)
    finally:
        a2.close()
        b2.close()


def test_analyzer_low_correlation_warning_and_leading_silence_trim():
    sr = 48000
    t = np.linspace(0.0, 2.0, sr * 2, endpoint=False)
    # 0.3s leading silence followed by clean mono sine -> LUFS should match non-padded signal closely
    sig = 0.25 * np.sin(2.0 * np.pi * 220.0 * t)
    stereo_clean = np.stack([sig, sig], axis=1)
    pad = np.zeros((int(0.3 * sr), 2), dtype=np.float64)
    stereo_padded = np.vstack([pad, stereo_clean])
    rep_clean = analyze_audio_array(stereo_clean, sr, genre="general")
    rep_padded = analyze_audio_array(stereo_padded, sr, genre="general")
    assert abs((rep_clean["integrated_lufs"] or 0.0) - (rep_padded["integrated_lufs"] or 0.0)) < 0.2

    # Uncorrelated L/R (corr ~ 0.05, between 0.0 and 0.2) triggers LOW_STEREO_CORRELATION
    left = 0.2 * np.sin(2.0 * np.pi * 220.0 * t)
    right = 0.2 * np.sin(2.0 * np.pi * 331.0 * t)
    rep_wide = analyze_audio_array(np.stack([left, right], axis=1), sr, genre="general")
    assert any("LOW_STEREO_CORRELATION" in w for w in rep_wide["warnings"])


def test_song_settings_validation_units_and_cli_uninstall(tmp_path):
    song = types.SimpleNamespace(tempo=120.0, signature_numerator=4, signature_denominator=4)
    ctx = types.SimpleNamespace(get_song=lambda: song)
    with pytest.raises(CommandError):
        handle_set_song_settings(ctx, {"signature_denominator": 3})

    # Same-timestamp automation points return a valid hold step instead of []
    steps = interpolate_automation_curve(
        [{"time_beats": 4.0, "value": 0.2}, {"time_beats": 4.0, "value": 0.8}]
    )
    assert len(steps) == 1 and steps[0]["value"] == 0.8

    # Missing pitch raises ValueError (mapped to ERR_INVALID_PARAM) instead of KeyError
    with pytest.raises(ValueError):
        normalize_note_input({"bar": 1, "beat": 1})

    # CLI uninstall with no target flags returns 2
    assert cli_main(["uninstall"]) == 2

    # Plugin sync check + remote script extra-file detection + source version helper
    dest = install_antigravity_plugin(target_dir=tmp_path / "ableton-producer")
    ok_sync, _ = check_antigravity_plugin_sync(dest)
    assert ok_sync is True
    (dest / "plugin.json").write_text("{}", encoding="utf-8")
    ok_sync2, msg2 = check_antigravity_plugin_sync(dest)
    assert ok_sync2 is False and "modified=1" in msg2

    rs_root = tmp_path / "Remote Scripts"
    deploy_remote_script(rs_root)
    (rs_root / "AbletonAgent" / "stray.py").write_text("# stray", encoding="utf-8")
    rs_ok, rs_msg = check_remote_script_sync(rs_root / "AbletonAgent")
    assert rs_ok is False and "extra=1" in rs_msg
    assert read_source_script_version() == __version__
