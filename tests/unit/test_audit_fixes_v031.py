"""Comprehensive regression test suite for all 20 security, Live 12, musicality, and DSP fixes."""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ableton_agent.audio.analyzer import (
    _load_wav_float64,
    analyze_audio_array,
    compute_third_octave_spectrum,
)
from ableton_agent.audio.capture import rotate_captures
from ableton_agent.audio.masking import analyze_stem_masking
from ableton_agent.audio.reference import compare_mix_to_reference
from ableton_agent.browser_index.scanner import sync_browser_index
from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.cli import main as cli_main
from ableton_agent.client import READ_ONLY_COMMANDS, AbletonClient
from ableton_agent.config import RuntimeConfig, validate_local_audio_path
from ableton_agent.genres.registry import load_genre_registry
from ableton_agent.mcp_server.server import create_mcp_server
from ableton_agent.memory.store import ProjectMemoryStore
from ableton_agent.music.automation import RATE_TO_BEATS
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.patterns import generate_pattern, infer_drum_map_from_pads
from ableton_agent.music.scales import to_live12_scale_settings
from ableton_agent.music.semantic_chains import apply_semantic_chain
from ableton_agent.music.sound_sculpt import build_sound_sculpt_plan

REMOTE_ROOT = Path(__file__).resolve().parents[2] / "remote_script"
if str(REMOTE_ROOT) not in sys.path:
    sys.path.insert(0, str(REMOTE_ROOT))

from AbletonAgent.handlers import dispatch_command  # noqa: E402
from AbletonAgent.handlers.browser import (  # noqa: E402
    MAX_URI_CACHE_SIZE,
    _cache_put,
    find_browser_item_by_uri,
)
from AbletonAgent.handlers.common import CommandError, DeferredResponse  # noqa: E402
from AbletonAgent.handlers.devices import (  # noqa: E402
    handle_set_device_params,
    handle_set_device_routing,
    resolve_value_from_display_string,
)
from AbletonAgent.handlers.mixer import VolumeMapper, handle_set_mixer  # noqa: E402
from AbletonAgent.handlers.song import (  # noqa: E402
    handle_play_section,
    handle_set_locators,
    handle_set_song_settings,
)
from AbletonAgent.handlers.tracks import (  # noqa: E402
    handle_create_track,
    handle_delete_track,
    handle_set_track_routing,
)
from AbletonAgent.server import MAX_CONCURRENT_CLIENTS, FramedTcpServer  # noqa: E402

GUARD_SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "ableton-agent" / "hooks" / "guard.py"


def _run_guard(tool_name: str, tool_input: dict[str, Any], env: dict[str, str] | None = None) -> dict[str, Any]:
    merged_env = dict(os.environ)
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        [sys.executable, str(GUARD_SCRIPT)],
        input=json.dumps({"toolCall": {"name": tool_name, "args": tool_input}}),
        text=True,
        capture_output=True,
        env=merged_env,
        check=True,
    )
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


# ---------------------------------------------------------------------------
# 1. Security Guardrails, Path Sandboxing & CLI Hardening
# ---------------------------------------------------------------------------


def test_guard_blocks_main_master_neg1_and_parses_bool_overwrite(tmp_path):
    for ref in ("master", "Main", "MAIN", "-1", -1):
        out = _run_guard("delete_device", {"track_ref": ref, "device_ref": 0})
        assert out.get("decision") == "ask", f"Failed for {ref!r}: {out}"

    # Regular track delete_device passes through cleanly
    out_ok = _run_guard("delete_device", {"track_ref": "Drums", "device_ref": 0})
    assert out_ok.get("decision") == "allow"

    # Seed guard_state with active arrangement clips
    guard_dir = tmp_path / "data"
    guard_dir.mkdir(parents=True, exist_ok=True)
    (guard_dir / "guard_state.json").write_text(json.dumps({"arrangement_clip_count": 4}), encoding="utf-8")
    env = {"ABLETON_DATA_DIR": str(guard_dir)}

    # String "false" must NOT trigger overwrite confirmation
    out_false = _run_guard("batch_arrange", {"overwrite": "false"}, env=env)
    assert out_false.get("decision") == "allow"
    # String "true" MUST trigger overwrite confirmation
    out_true = _run_guard("batch_arrange", {"overwrite": "true"}, env=env)
    assert out_true.get("decision") == "ask"


def test_project_memory_workspace_file_sandboxing(tmp_path):
    store = ProjectMemoryStore(data_dir=tmp_path / "data", shared_dir=tmp_path / "shared")

    # Allowed inside data_dir
    ok_path = store.project_path(workspace_file=tmp_path / "data" / "song.json")
    assert ok_path.name == "song.json"

    # Reject UNC path
    with pytest.raises(ValueError, match="UNC"):
        store.project_path(workspace_file=r"\\192.0.2.1\share\evil.json")

    # Reject non-.json suffix
    with pytest.raises(ValueError, match=r"\.json"):
        store.project_path(workspace_file=tmp_path / "data" / "notes.txt")

    # Reject outside allowed roots
    outside = tmp_path / "outside_root" / "stolen.json"
    with pytest.raises(ValueError, match="outside allowed directories"):
        store.project_path(workspace_file=outside)


def test_validate_local_audio_path_blocks_unc_and_non_audio(tmp_path):
    with pytest.raises(ValueError, match="UNC"):
        validate_local_audio_path(r"\\127.0.0.1\c$\test.wav", allowed_extensions=frozenset({".wav"}))
    with pytest.raises(ValueError, match="UNC"):
        validate_local_audio_path("//server/share/test.wav", allowed_extensions=frozenset({".wav"}))

    bad_ext = tmp_path / "script.py"
    bad_ext.write_text("print(1)", encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported extension"):
        validate_local_audio_path(str(bad_ext), allowed_extensions=frozenset({".wav"}))


def test_cli_genres_scaffold_traversal_and_reload_mcp_ssrf(tmp_path, monkeypatch):
    monkeypatch.setenv("ABLETON_GENRES_DIR", str(tmp_path / "genres"))
    rc = cli_main(["genres", "scaffold", "../../escape_dir"])
    assert rc != 0
    assert not (tmp_path / "escape_dir.yaml").exists()

    # Non-loopback ANTIGRAVITY_LS_ADDRESS must be rejected before any HTTP call
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "http://169.254.169.254:80")
    rc_ssrf = cli_main(["reload-mcp"])
    assert rc_ssrf != 0


# ---------------------------------------------------------------------------
# 2. Remote Script & TCP/RPC Protocol
# ---------------------------------------------------------------------------


def _send_raw_frame(sock: socket.socket, payload: dict[str, Any]) -> dict[str, Any]:
    raw = json.dumps(payload).encode("utf-8")
    sock.sendall(struct.pack(">I", len(raw)) + raw)
    hdr = b""
    while len(hdr) < 4:
        chunk = sock.recv(4 - len(hdr))
        if not chunk:
            raise ConnectionError("EOF")
        hdr += chunk
    length = struct.unpack(">I", hdr)[0]
    body = b""
    while len(body) < length:
        chunk = sock.recv(length - len(body))
        if not chunk:
            raise ConnectionError("EOF")
        body += chunk
    return json.loads(body.decode("utf-8"))


def test_tcp_server_auth_token_and_connection_cap(tmp_path):
    def _handler(req: dict[str, Any]) -> dict[str, Any]:
        return {"id": req.get("id", "x"), "ok": True, "result": {"pong": True}}

    srv = FramedTcpServer(
        dispatch_fn=_handler,
        log_fn=lambda _msg: None,
        host="127.0.0.1",
        port=0,
        auth_token="supersecret",
    )
    srv.start()
    try:
        port = srv._server_sock.getsockname()[1]

        # Missing token rejected
        with socket.create_connection(("127.0.0.1", port), timeout=2.0) as s:
            resp = _send_raw_frame(s, {"id": "1", "command": "ping", "params": {}})
            assert resp["ok"] is False
            assert resp["error"]["code"] == "ERR_PROTOCOL"

        # Valid token succeeds via AbletonClient
        cfg = RuntimeConfig(
            host="127.0.0.1",
            port=port,
            default_timeout_sec=5.0,
            data_dir=tmp_path,
            auth_token="supersecret",
        )
        cli = AbletonClient(cfg)
        assert cli.send_command("ping", {}) == {"pong": True}
        cli.close()
        assert "get_musical_context" in READ_ONLY_COMMANDS

        # Hold MAX_CONCURRENT_CLIENTS open and confirm extra client gets ERR_BUSY
        held: list[socket.socket] = []
        try:
            for _ in range(MAX_CONCURRENT_CLIENTS):
                s = socket.create_connection(("127.0.0.1", port), timeout=2.0)
                resp = _send_raw_frame(
                    s, {"id": "ok", "command": "ping", "params": {}, "token": "supersecret"}
                )
                assert resp["ok"] is True
                held.append(s)

            with socket.create_connection(("127.0.0.1", port), timeout=2.0) as overflow:
                overflow.settimeout(2.0)
                hdr = overflow.recv(4)
                length = struct.unpack(">I", hdr)[0]
                body = json.loads(overflow.recv(length).decode("utf-8"))
                assert body["ok"] is False
                assert body["error"]["code"] == "ERR_BUSY"
        finally:
            for s in held:
                s.close()
    finally:
        srv.stop()


def test_remote_script_set_song_settings_reverts_silent_scale_rewrite():
    class _FakeSong:
        tempo = 120.0
        signature_numerator = 4
        signature_denominator = 4
        root_note = 0
        scale_mode = True
        groove_amount = 0.0
        _scale = "Minor"

        @property
        def scale_name(self):
            return self._scale

        @scale_name.setter
        def scale_name(self, val):
            # Simulate Live 12 silently rewriting unsupported "Blues" to "Major"
            self._scale = "Major" if val == "Blues" else val

    class _Ctx:
        def __init__(self, song):
            self._song = song

        def get_song(self):
            return self._song

    song = _FakeSong()
    with pytest.raises(CommandError) as exc_info:
        handle_set_song_settings(_Ctx(song), {"scale_name": "Blues", "bpm": 128.0})
    assert exc_info.value.code == "ERR_INVALID_PARAM"
    # Previous scale restored and tempo untouched!
    assert song.scale_name == "Minor"
    assert song.tempo == 120.0


def test_remote_script_play_section_prepare_session_and_deferred_stop():
    class _FakeClipSlot:
        def __init__(self):
            self.fired = False
            self.has_clip = True

        def fire(self):
            self.fired = True

    class _FakeTrack:
        def __init__(self):
            self.clip_slots = [_FakeClipSlot()]

        def stop_all_clips(self):
            pass

    class _FakeSong:
        def __init__(self):
            self.is_playing = True
            self.current_song_time = 0.0
            self.loop = False
            self.loop_start = 0.0
            self.loop_length = 4.0
            self.back_to_arranger = 0
            self.tracks = [_FakeTrack()]
            self.scenes = []
            self._stop_calls = 0

        def stop_playing(self):
            self._stop_calls += 1
            # Simulate Live committing stop on the NEXT tick, not synchronously!

        def stop_all_clips(self):
            pass

    class _Ctx:
        def __init__(self, song):
            self._song = song
            self.scheduled = []

        def get_song(self):
            return self._song

        def schedule_message(self, ticks, fn):
            self.scheduled.append((ticks, fn))

    song = _FakeSong()
    ctx = _Ctx(song)

    # 1. prepare + session MUST NOT fire clip_slots and waits for stop to settle
    res_prep = handle_play_section(ctx, {"action": "prepare", "mode": "session", "scene_index": 0})
    assert isinstance(res_prep, DeferredResponse)
    prep_out: dict[str, Any] = {}
    res_prep.starter_fn(lambda r: prep_out.setdefault("ok", r), lambda e: prep_out.setdefault("err", e))
    song.is_playing = False
    while ctx.scheduled:
        _, cb = ctx.scheduled.pop(0)
        cb()
    assert prep_out["ok"]["action"] == "prepare"
    assert prep_out["ok"]["is_playing"] is False
    assert song.tracks[0].clip_slots[0].fired is False

    # 2. stop waits for Live tick until is_playing becomes False
    song.is_playing = True
    res_stop = handle_play_section(ctx, {"action": "stop"})
    assert isinstance(res_stop, DeferredResponse)
    captured: dict[str, Any] = {}
    res_stop.starter_fn(lambda r: captured.setdefault("ok", r), lambda e: captured.setdefault("err", e))
    assert ctx.scheduled
    song.is_playing = False
    _, cb = ctx.scheduled.pop(0)
    cb()
    assert captured["ok"]["is_playing"] is False

    # 3. Arrangement end_beat <= start_beat rejected
    with pytest.raises(CommandError) as exc_info:
        handle_play_section(ctx, {"action": "play", "mode": "arrangement", "start_beat": 8.0, "end_beat": 4.0})
    assert exc_info.value.code == "ERR_INVALID_PARAM"


def test_remote_script_track_delete_guard_create_rollback_and_exact_routing():
    class _RoutingType:
        def __init__(self, name):
            self.display_name = name

    class _FakeTrack:
        def __init__(self, name):
            self.name = name
            self.color_index = 0
            self.devices = []
            self.available_input_routing_types = [_RoutingType("Ext. In")]
            self.available_output_routing_types = [_RoutingType("Bass Bus"), _RoutingType("Bass")]
            self.input_routing_type = self.available_input_routing_types[0]
            self.output_routing_type = self.available_output_routing_types[0]
            self.current_monitoring_state = 1

    class _FakeSong:
        def __init__(self):
            self.tracks = [_FakeTrack("Only Track")]
            self.return_tracks = []
            self.master_track = _FakeTrack("Main")
            self.deleted_indices: list[int] = []

        def delete_track(self, idx):
            self.deleted_indices.append(idx)
            self.tracks.pop(idx)

        def create_midi_track(self, idx):
            t = _FakeTrack("New MIDI")
            if idx < 0:
                self.tracks.append(t)
            else:
                self.tracks.insert(idx, t)
            return t

    class _Ctx:
        def __init__(self, song):
            self._song = song
            self.browser_uri_cache: dict[str, Any] = {}

        def get_song(self):
            return self._song

        def get_application(self):
            class _B:
                instruments = type("I", (), {"name": "I", "uri": "", "is_folder": False, "children": []})()
                drums = sounds = audio_effects = midi_effects = packs = user_library = user_folders = samples = instruments

            return type("App", (), {"browser": _B()})()

    song = _FakeSong()
    ctx = _Ctx(song)

    # Cannot delete last regular track
    with pytest.raises(CommandError) as exc_del:
        handle_delete_track(ctx, {"track_ref": 0})
    assert exc_del.value.code == "ERR_LOM_UNSUPPORTED"
    assert len(song.tracks) == 1

    # create_track with missing device_uri fails BEFORE creating orphan track
    with pytest.raises(CommandError):
        handle_create_track(ctx, {"track_type": "midi", "name": "Orphan", "device_uri": "query:Nonexistent"})
    assert len(song.tracks) == 1

    # set_track_routing matches exact "Bass" over substring "Bass Bus" & validates before mutating
    with pytest.raises(CommandError):
        handle_set_track_routing(ctx, {"track_ref": 0, "output_routing": "Bass", "monitor_state": 99})
    assert song.tracks[0].output_routing_type.display_name == "Bass Bus"  # untouched!

    res = handle_set_track_routing(ctx, {"track_ref": 0, "output_routing": "Bass", "monitor_state": 2})
    assert song.tracks[0].output_routing_type.display_name == "Bass"
    assert res["updated"]["output_routing"] == "Bass"
    assert song.tracks[0].current_monitoring_state == 2


def test_remote_script_devices_atomic_inf_and_sc_routing():
    class _Param:
        def __init__(self, name, pmin, pmax, val, fn, quantized=False, items=None):
            self.name = name
            self.min = pmin
            self.max = pmax
            self.value = val
            self._fn = fn
            self.is_quantized = quantized
            self.is_enabled = True
            if items is not None:
                self.value_items = items

        def str_for_value(self, v):
            return self._fn(v)

    # Positive "inf" (e.g. Reverb decay) must NOT parse as -120 dB
    p_decay = _Param("Decay Time", 0.0, 1.0, 0.5, lambda v: "inf s" if v > 0.98 else f"{1.0 + v * 50.0:.1f} s")
    val_inf = resolve_value_from_display_string(p_decay, "inf")
    assert val_inf == pytest.approx(1.0)

    # Quantized parameter with > 64 items resolves via value_items
    many_items = [f"Preset {i}" for i in range(100)]
    p_many = _Param("Wave", 0.0, 99.0, 0.0, lambda v: many_items[int(round(v))], quantized=True, items=many_items)
    assert resolve_value_from_display_string(p_many, "Preset 85") == 85.0

    # Two-phase set_device_params: NaN / bad second param leaves first param untouched
    p1 = _Param("Gain", 0.0, 1.0, 0.25, lambda v: f"{v:.2f}")
    p2 = _Param("Mix", 0.0, 1.0, 0.50, lambda v: f"{v:.2f}")
    sc_on = _Param("S/C On", 0.0, 1.0, 0.0, lambda v: "On" if v >= 0.5 else "Off", quantized=True)

    class _Dev:
        name = "Comp"
        class_name = "Compressor2"
        parameters = [p1, p2, sc_on]
        available_input_routing_types = [type("RT", (), {"display_name": "1-Kick"})()]
        available_input_routing_channels = [type("RC", (), {"display_name": "Post FX"})()]
        input_routing_type = available_input_routing_types[0]
        input_routing_channel = available_input_routing_channels[0]

    class _Track:
        name = "Bass"
        devices = [_Dev()]

    class _Song:
        tracks = [_Track()]
        return_tracks = []
        master_track = _Track()

    class _Ctx:
        def get_song(self):
            return _Song()

    ctx = _Ctx()
    with pytest.raises(CommandError):
        handle_set_device_params(ctx, {"track_ref": 0, "device_ref": 0, "params": {"Gain": 0.9, "Mix": float("nan")}})
    assert p1.value == pytest.approx(0.25)

    # set_device_routing fails before turning S/C On to 1.0 when source_track missing
    with pytest.raises(CommandError):
        handle_set_device_routing(ctx, {"track_ref": 0, "device_ref": 0, "source_track": "NonExistent"})
    assert sc_on.value == 0.0


def test_remote_script_mixer_atomic_and_browser_cache_bounds():
    class _VolParam:
        min = 0.0
        max = 1.0
        value = 0.85

        def str_for_value(self, v):
            return "-inf dB" if v <= 0.001 else f"{(v - 0.85) * 40.0:.2f} dB"

    class _Mixer:
        def __init__(self):
            self.volume = _VolParam()
            self.panning = type("P", (), {"min": -1.0, "max": 1.0, "value": 0.0})()
            self.sends = []

    class _Track:
        def __init__(self, name):
            self.name = name
            self.mixer_device = _Mixer()
            self.mute = False
            self.solo = False

    class _Song:
        def __init__(self):
            self.tracks = [_Track("A"), _Track("B")]
            self.return_tracks = []
            self.master_track = _Track("Main")

    class _Ctx:
        def __init__(self):
            self._song = _Song()
            self.volume_mapper = VolumeMapper()
            self.browser_uri_cache: dict[str, Any] = {}

        def get_song(self):
            return self._song

    ctx = _Ctx()
    with pytest.raises(CommandError):
        ctx.volume_mapper.db_to_value(ctx._song.tracks[0].mixer_device.volume, float("inf"))

    # Atomic batch: second update has bad send_key -> first track mute stays False
    with pytest.raises(CommandError):
        handle_set_mixer(
            ctx,
            {
                "updates": [
                    {"track_ref": 0, "mute": True},
                    {"track_ref": 1, "sends": {"Z": -6.0}},
                ]
            },
        )
    assert ctx._song.tracks[0].mute is False

    # Bounded browser_uri_cache eviction
    for i in range(MAX_URI_CACHE_SIZE + 50):
        _cache_put(ctx, f"uri:{i}", i)
    assert len(ctx.browser_uri_cache) == MAX_URI_CACHE_SIZE

    # Bounded fallback DFS aborts cleanly on huge tree
    class _Node:
        def __init__(self, idx, children=None):
            self.name = f"n{idx}"
            self.uri = f"u:{idx}"
            self.is_folder = bool(children)
            self.children = children or []

    huge = _Node(0, [_Node(i) for i in range(1, 5000)])

    class _AppCtx:
        browser_uri_cache: dict[str, Any] = {}

        def get_application(self):
            b = type(
                "B",
                (),
                {
                    "instruments": huge,
                    "drums": _Node(0),
                    "sounds": _Node(0),
                    "audio_effects": _Node(0),
                    "midi_effects": _Node(0),
                    "packs": _Node(0),
                    "user_library": _Node(0),
                    "user_folders": _Node(0),
                    "samples": _Node(0),
                },
            )()
            return type("App", (), {"browser": b})()

    with pytest.raises(CommandError) as exc_nf:
        find_browser_item_by_uri(_AppCtx(), "u:4999", category_hint="instruments")
    assert exc_nf.value.code == "ERR_DEVICE_NOT_FOUND"


def test_remote_script_locators_restore_cursor_on_error_and_dispatch_revision():
    class _FakeSong:
        is_playing = False
        current_song_time = 12.0
        cue_points: list[Any] = []

        def set_or_delete_cue(self):
            raise RuntimeError("boom")

    class _Ctx:
        def __init__(self):
            self._song = _FakeSong()
            self.state_revision = 10
            self.scheduled = []

        def get_song(self):
            return self._song

        def bump_revision(self):
            self.state_revision += 1
            return self.state_revision

        def schedule_message(self, ticks, fn):
            self.scheduled.append((ticks, fn))

    ctx = _Ctx()
    deferred = handle_set_locators(ctx, {"locators": [{"time_beats": 0.0, "name": "Intro"}]})
    assert isinstance(deferred, DeferredResponse)
    errs: list[Any] = []
    deferred.starter_fn(lambda _: None, lambda e: errs.append(e))
    while ctx.scheduled:
        _, cb = ctx.scheduled.pop(0)
        cb()
    assert errs
    assert ctx._song.current_song_time == 12.0  # restored!

    # Dispatching a deferred mutating command does NOT double-bump before completion
    ctx2 = _Ctx()
    res = dispatch_command(ctx2, "set_locators", {"locators": [{"time_beats": 0.0, "name": "Intro"}]})
    assert isinstance(res, DeferredResponse)
    assert ctx2.state_revision == 10


# ---------------------------------------------------------------------------
# 3. Semantic Mixing & Sound Sculpt
# ---------------------------------------------------------------------------


def test_space_send_eq8_lowpass_echo_delay_and_adg_post_routing():
    track_devices: list[dict[str, Any]] = []
    param_calls: list[tuple[Any, dict[str, Any], bool]] = []
    mixer_calls: list[list[dict[str, Any]]] = []
    routing_calls: list[tuple[Any, str]] = []

    uri_map = {
        "EQ Eight": "uri:eq8",
        "Echo": "uri:echo",
        "Delay": "uri:delay",
        "Reverb": "uri:reverb",
    }
    cls_map = {
        "uri:eq8": "Eq8",
        "uri:echo": "Echo",
        "uri:delay": "Delay",
        "uri:reverb": "Reverb",
    }

    def _load(_tref, uri, rename_to):
        idx = len(track_devices)
        dev = {"index": idx, "name": rename_to or uri, "class_name": cls_map[uri]}
        track_devices.append(dev)
        return {"added_devices": [dev]}

    def _set_params(_tref, dref, params, normalized):
        param_calls.append((dref, params, normalized))
        return {"applied": [], "warnings": []}

    # 1. Reverb space_send -> EQ Eight band 4 MUST be 6.0 (Low Pass 12dB), NOT 4.0 (Notch)
    apply_semantic_chain(
        track_ref="return:0",
        chain_type="space_send",
        controls={"space_type": "reverb", "low_cut_hz": 300, "high_cut_hz": 7000},
        get_track_detail_fn=lambda _: {"devices": list(track_devices)},
        search_uri_fn=lambda q, _c: uri_map.get(q),
        load_device_fn=_load,
        set_params_fn=_set_params,
    )
    eq_raw = [p for _d, p, norm in param_calls if not norm and "4 Filter Type A" in p]
    assert eq_raw and eq_raw[0]["4 Filter Type A"] == 6.0

    # 2. Delay space_send on Echo -> uses "Dry Wet" (space, no slash) + Sync + Feedback
    track_devices.clear()
    param_calls.clear()
    apply_semantic_chain(
        track_ref="return:1",
        chain_type="space_send",
        controls={"space_type": "delay", "decay_sec": 3.0, "wet": 100},
        get_track_detail_fn=lambda _: {"devices": list(track_devices)},
        search_uri_fn=lambda q, _c: uri_map.get(q),
        load_device_fn=_load,
        set_params_fn=_set_params,
    )
    echo_norm = [p for _d, p, norm in param_calls if norm and "Dry Wet" in p]
    assert echo_norm and echo_norm[0]["Dry Wet"] == 1.0
    assert "Feedback" in echo_norm[0]
    assert not any("Dry/Wet" in p for _, p, _ in param_calls)

    # 3. Track A (.adg) space_send & bus_glue STILL run source_sends / source_tracks
    res_adg_space = apply_semantic_chain(
        track_ref="return:0",
        chain_type="space_send",
        controls={"wet": 100, "source_sends": {"Chords": -12.0}},
        get_track_detail_fn=lambda _: {
            "name": "A-Reverb",
            "devices": [{"index": 0, "name": "AI_SpaceSend", "class_name": "AudioEffectGroupDevice"}],
        },
        search_uri_fn=lambda _q, _c: None,
        load_device_fn=lambda *a: {},
        set_params_fn=_set_params,
        set_mixer_fn=lambda ups: (mixer_calls.append(ups) or {}),
    )
    assert res_adg_space["mode"] == "adg_rack"
    assert mixer_calls and mixer_calls[0][0]["track_ref"] == "Chords"

    res_adg_bus = apply_semantic_chain(
        track_ref="Drum Bus",
        chain_type="bus_glue",
        controls={"glue": 40, "source_tracks": ["Drums"]},
        get_track_detail_fn=lambda _: {
            "name": "Drum Bus",
            "devices": [{"index": 0, "name": "AI_BusGlue", "class_name": "AudioEffectGroupDevice"}],
        },
        search_uri_fn=lambda _q, _c: None,
        load_device_fn=lambda *a: {},
        set_params_fn=_set_params,
        set_track_routing_fn=lambda tref, out, mon: (routing_calls.append((tref, out, mon)) or {}),
    )
    assert res_adg_bus["mode"] == "adg_rack"
    assert ("Drum Bus", None, "in") in routing_calls
    assert ("Drums", "Drum Bus", None) in routing_calls


def test_sidechain_duck_fallback_deletes_orphan_compressor():
    track_devices: list[dict[str, Any]] = []
    deleted: list[int] = []

    def _load(_tref, uri, rename_to):
        idx = len(track_devices)
        cls = "Compressor2" if "comp" in uri else "AutoPan2"
        dev = {"index": idx, "name": rename_to or uri, "class_name": cls}
        track_devices.append(dev)
        return {"added_devices": [dev]}

    def _delete(_tref, dref):
        deleted.append(int(dref))
        track_devices.pop(int(dref))
        for i, d in enumerate(track_devices):
            d["index"] = i
        return {"deleted": dref}

    res = apply_semantic_chain(
        track_ref="Bass",
        chain_type="sidechain_duck",
        controls={"source_track": "Drums", "duck_amount": 60},
        get_track_detail_fn=lambda _: {"devices": list(track_devices)},
        search_uri_fn=lambda q, _c: {"Compressor": "uri:comp", "Auto Pan": "uri:autopan"}.get(q),
        load_device_fn=_load,
        set_params_fn=lambda *a: {"applied": [], "warnings": []},
        set_device_routing_fn=lambda *a: (_ for _ in ()).throw(RuntimeError("No sidechain input")),
        delete_device_fn=_delete,
    )
    assert res["mode"] == "pump_duck_fallback"
    assert res["requested_chain_type"] == "sidechain_duck"
    assert deleted == [0]
    assert all(d["class_name"] != "Compressor2" for d in track_devices)


def test_sound_sculpt_live12_synths_blacklist_and_relative_resonance():
    # Electric (LoungeLizard): MUST NEVER hit Semitone!
    electric_params = [
        {"index": 4, "name": "Volume", "normalized_value": 0.7, "is_enabled": True},
        {"index": 5, "name": "Semitone", "normalized_value": 0.5, "is_enabled": True},
        {"index": 22, "name": "F Tine Color", "normalized_value": 0.4, "is_enabled": True},
        {"index": 11, "name": "M Force", "normalized_value": 0.5, "is_enabled": True},
        {"index": 33, "name": "Damp Balance", "normalized_value": 0.5, "is_enabled": True},
    ]
    el_plan = build_sound_sculpt_plan(
        class_name="LoungeLizard",
        dev_params=electric_params,
        controls={"brightness": 80, "attack": 60, "release": 70, "output_db": -6.0},
    )
    assert "Semitone" not in el_plan["normalized_updates"]
    assert el_plan["normalized_updates"]["F Tine Color"] == 0.8

    # Analog (UltraAnalog): MUST NEVER hit F1 Reso < Key!
    analog_params = [
        {"index": 57, "name": "F1 Freq", "normalized_value": 0.5, "is_enabled": True},
        {"index": 58, "name": "F1 Reso < Key", "normalized_value": 0.5, "is_enabled": True},
        {"index": 59, "name": "F1 Resonance", "normalized_value": 0.4, "is_enabled": True},
    ]
    an_plan = build_sound_sculpt_plan(
        class_name="UltraAnalog",
        dev_params=analog_params,
        controls={"resonance": +10},
        mode="relative",
    )
    assert "F1 Reso < Key" not in an_plan["normalized_updates"]
    # Relative resonance=+10 from 0.4 -> 0.50 (NOT 0.50 * 0.85 = 0.425!)
    assert an_plan["normalized_updates"]["F1 Resonance"] == pytest.approx(0.5)

    # Meld (InstrumentMeld): hits A Filter Q, Drive, Voice Spread, master Volume (NOT A Volume)
    meld_params = [
        {"index": 15, "name": "A Filter Freq", "normalized_value": 0.5, "is_enabled": True},
        {"index": 16, "name": "A Filter Q", "normalized_value": 0.2, "is_enabled": True},
        {"index": 58, "name": "A Volume", "normalized_value": 0.8, "is_enabled": True},
        {"index": 122, "name": "Drive", "normalized_value": 0.1, "is_enabled": True},
        {"index": 126, "name": "Voice Spread", "normalized_value": 0.3, "is_enabled": True},
        {"index": 127, "name": "Volume", "normalized_value": 0.85, "is_enabled": True},
    ]
    meld_plan = build_sound_sculpt_plan(
        class_name="InstrumentMeld",
        dev_params=meld_params,
        controls={"brightness": 70, "resonance": 50, "grit": 40, "width": 60, "output_db": -3.0},
    )
    assert meld_plan["normalized_updates"]["A Filter Q"] == pytest.approx(0.425)
    assert meld_plan["normalized_updates"]["Drive"] == pytest.approx(0.4)
    assert meld_plan["normalized_updates"]["Voice Spread"] == pytest.approx(0.6)
    assert meld_plan["raw_updates"] == {"Volume": "-3.0 dB"}
    assert "A Volume" not in meld_plan["raw_updates"]

    # Drift & Operator real names
    drift_plan = build_sound_sculpt_plan(
        class_name="Drift",
        dev_params=[{"index": 2, "name": "LP Res", "normalized_value": 0.3, "is_enabled": True}],
        controls={"resonance": 50},
    )
    assert "LP Res" in drift_plan["normalized_updates"]

    op_plan = build_sound_sculpt_plan(
        class_name="Operator",
        dev_params=[
            {"index": 29, "name": "Ae Attack", "normalized_value": 0.1, "is_enabled": True},
            {"index": 34, "name": "Ae Release", "normalized_value": 0.3, "is_enabled": True},
            {"index": 47, "name": "Osc-B Level", "normalized_value": 0.2, "is_enabled": True},
            {"index": 170, "name": "Filter Freq", "normalized_value": 0.6, "is_enabled": True},
        ],
        controls={"attack": 25, "release": 55, "grit": 45, "brightness": 75},
    )
    assert set(op_plan["normalized_updates"].keys()) == {"Ae Attack", "Ae Release", "Osc-B Level", "Filter Freq"}


@pytest.mark.asyncio
async def test_mcp_sculpt_sound_paginates_deep_synth_and_pins_device_index(tmp_path):
    set_calls: list[dict[str, Any]] = []
    # Build 280 params with Filter Freq at index 265 (page 2!)
    all_params = [
        {"index": i, "name": f"Param {i}", "normalized_value": 0.5, "is_enabled": True}
        for i in range(280)
    ]
    all_params[265]["name"] = "Filter Freq"

    class _StubClient:
        def send_command(self, cmd: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if cmd == "get_track_detail":
                return {
                    "devices": [
                        {"index": 0, "name": "Operator Pad", "class_name": "Operator"},
                        {"index": 1, "name": "Operator", "class_name": "Operator"},
                    ]
                }
            if cmd == "get_device_params":
                off = int(params.get("offset", 0))
                lim = int(params.get("limit", 128))
                page = all_params[off : off + lim]
                return {
                    "parameters": page,
                    "matched_count": len(all_params),
                    "has_more": (off + len(page)) < len(all_params),
                }
            if cmd == "set_device_params":
                set_calls.append(params)
                return {"applied": [], "warnings": []}
            return {}

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, _ = create_mcp_server(config=cfg, client=_StubClient())  # type: ignore[arg-type]
    res = await mcp.call_tool(
        "sculpt_sound",
        {"track_ref": 0, "device_ref": "Operator", "controls": {"brightness": 80}},
    )
    blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
    data = json.loads(blocks[0].text)
    assert data["ok"] is True
    # Exact device name "Operator" (index 1) selected over substring "Operator Pad" (index 0)
    assert set_calls and set_calls[0]["device_ref"] == 1
    assert set_calls[0]["params"] == {"Filter Freq": 0.8}


# ---------------------------------------------------------------------------
# 4. Scales, Composition, Sketch & Humanize
# ---------------------------------------------------------------------------


def test_live12_scale_mapping_and_1_32_rate():
    assert to_live12_scale_settings("Blues")[0] == "Minor Blues"
    assert to_live12_scale_settings("Half-Whole Diminished")[0] == "Half-whole Dim."
    sc_name, sc_mode, note = to_live12_scale_settings("Chromatic")
    assert sc_name is None and sc_mode is False and note is not None
    assert RATE_TO_BEATS["1/32"] == pytest.approx(0.125)


def test_chord_timeline_guard_inverted_bass_drum_regex_and_multibar_stabs():
    # Non-positive / NaN bars rejected cleanly (no infinite loop)
    for bad_bars in (0, -2, float("nan")):
        with pytest.raises(ValueError):
            generate_pattern("chords", length_bars=4.0, params={"chords": [{"chord": "Fm9", "bars": bad_bars}]})

    # Empty roll_subdivisions does not crash trap_hats
    hats = generate_pattern("trap_hats", length_bars=2.0, params={"roll_subdivisions": []})
    assert hats["notes"]

    # Explicit root_pc/bass_pitch preserved for inverted chords
    bass = generate_pattern(
        "bassline",
        length_bars=2.0,
        root_note="C",
        scale_name="Major",
        params={
            "chords": [
                {"name": "Cmaj7/E", "pitches": [52, 55, 59, 60], "root_pc": 0, "bass_pitch": 36, "bars": 2.0}
            ],
            "pocket": "reese_sustain",
        },
    )
    assert bass["notes"] and all(n["pitch"] % 12 == 0 for n in bass["notes"])

    # Drum pad word-boundary matching + ride/crash separation
    tricky_pads = [
        {"note": 36, "name": "SubDrop FX"},
        {"note": 37, "name": "Marimba Hit"},
        {"note": 38, "name": "Trim Perc"},
        {"note": 40, "name": "BD_808"},
        {"note": 41, "name": "SD_Tight"},
        {"note": 42, "name": "HH_Closed"},
        {"note": 49, "name": "Crash Cymbal"},
        {"note": 51, "name": "Ride Cymbal"},
    ]
    dmap, _ = infer_drum_map_from_pads(tricky_pads)
    assert dmap["kick"] == 40
    assert dmap["snare"] == 41
    assert dmap["rim"] == 41  # fallback to snare, NOT Marimba(37) or Trim(38)!
    assert dmap["crash"] == 49
    assert dmap["ride"] == 51

    # dnb_break_drums uses ride (51), NOT crash (49)
    dnb = generate_pattern("dnb_break_drums", length_bars=2.0, params={"include_ride": True}, pads=tricky_pads)
    dnb_pitches = {n["pitch"] for n in dnb["notes"]}
    assert 51 in dnb_pitches
    assert 49 not in dnb_pitches

    # house_stabs and lofi_keys repeat across multi-bar chord holds
    for rhy in ("house_stabs", "lofi_keys"):
        stabs = generate_pattern(
            "chords",
            length_bars=4.0,
            params={"chords": [{"chord": "Fm9", "bars": 2.0}, {"chord": "Dbmaj9", "bars": 2.0}], "rhythm": rhy},
        )
        bar2_hits = [n for n in stabs["notes"] if 4.0 <= n["start_time"] < 8.0]
        assert len(bar2_hits) > 0, f"{rhy} went silent on bar 2 of 2-bar chord!"


def test_humanize_is_drum_false_protects_melodic_bass_pitches():
    # Bass notes on MIDI 38 (D2) and 42 (F#2) collide numerically with GM snare/closed_hat!
    bass_notes = [
        {"pitch": 38, "start_time": 1.0, "duration": 0.5, "velocity": 100.0},
        {"pitch": 42, "start_time": 2.0, "duration": 0.5, "velocity": 100.0},
    ]
    hum_melodic = apply_humanize(
        bass_notes,
        bpm=82.0,
        clip_length_beats=16.0,
        spec={"preset": "lofi_dilla", "seed": 42, "timing_ms": 0.0, "velocity_jitter": 0.0},
        is_drum=False,
    )
    assert hum_melodic[0]["start_time"] == pytest.approx(1.0)
    assert hum_melodic[1]["start_time"] == pytest.approx(2.0)

    hum_drum = apply_humanize(
        bass_notes,
        bpm=82.0,
        clip_length_beats=16.0,
        spec={"preset": "lofi_dilla", "seed": 42, "timing_ms": 0.0, "velocity_jitter": 0.0},
        is_drum=True,
    )
    assert hum_drum[0]["start_time"] > 1.01  # snare layback applied for actual drum track


@pytest.mark.asyncio
async def test_create_sketch_variations_inherits_song_settings_warns_empty_and_keeps_borrowed_chords(tmp_path):
    written_clips: list[dict[str, Any]] = []
    song_settings_calls: list[dict[str, Any]] = []

    class _StubClient:
        def send_command(self, cmd: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if cmd == "get_project_overview":
                return {
                    "tempo": 133.0,
                    "signature_numerator": 4,
                    "signature_denominator": 4,
                    "root_note": 2,  # D
                    "scale_name": "Dorian",
                    "tracks": [
                        {"index": 0, "name": "Drums", "type": "midi", "device_count": 0},
                        {"index": 1, "name": "Chords", "type": "midi", "device_count": 1},
                        {"index": 2, "name": "Bass", "type": "midi", "device_count": 0},
                        {"index": 3, "name": "Motif", "type": "midi", "device_count": 1},
                    ],
                }
            if cmd == "set_song_settings":
                song_settings_calls.append(params)
                return params
            if cmd == "get_drum_pads":
                return {"pads": []}
            if cmd == "write_midi_clip":
                written_clips.append(params)
                return {"notes_written": len(params.get("notes") or [])}
            return {}

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, _ = create_mcp_server(config=cfg, client=_StubClient())  # type: ignore[arg-type]
    res = await mcp.call_tool(
        "create_sketch_variations",
        {
            "genre": "future_bass",
            "bars": 4.0,
            "count": 2,
            "apply_song_settings": False,
        },
    )
    blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
    data = json.loads(blocks[0].text)
    assert data["ok"] is True
    assert song_settings_calls == []
    # Inherited live song settings (133 BPM / D Dorian), NOT future_bass defaults (148 BPM / F Major)
    assert data["bpm"] == 133.0
    assert data["root_note"] == 2
    assert data["scale_name"] == "Dorian"
    # Warned about Drums & Bass having 0 devices
    assert "empty_tracks_warning" in data
    assert "Drums" in data["empty_tracks_warning"] and "Bass" in data["empty_tracks_warning"]


def test_borrowed_chord_scale_lock_preserves_eb_root_in_f_major():
    from ableton_agent.mcp_server.tools_creative import _apply_chord_aware_scale_lock

    chords = [
        {"symbol": "Fmaj7", "root_pc": 5, "pitches": [53, 57, 60, 64], "is_borrowed": False},
        {"symbol": "Ebmaj7", "root_pc": 3, "pitches": [51, 55, 58, 62], "is_borrowed": True},
    ]
    bass_notes = [
        {"pitch": 41, "start_time": 0.0, "duration": 2.0, "velocity": 100.0},  # F2 (bar 1)
        {"pitch": 39, "start_time": 4.0, "duration": 2.0, "velocity": 100.0},  # Eb2 (bar 2, borrowed!)
        {"pitch": 42, "start_time": 0.5, "duration": 0.5, "velocity": 90.0},   # F#2 (bar 1, diatonic -> must snap)
    ]
    locked = _apply_chord_aware_scale_lock(
        bass_notes, root_note=5, scale_name="Major", chords=chords, bpb=4.0
    )
    assert locked[0]["pitch"] == 41  # F stays F
    assert locked[1]["pitch"] == 39  # Eb stays Eb (NO minor-2nd clash with E natural!)
    assert (locked[2]["pitch"] % 12) in {5, 7, 9, 10, 0, 2, 4}  # bar 1 diatonic snapped


@pytest.mark.asyncio
async def test_mcp_generate_pattern_clip_chord_track_ref_inverted_bass_root(tmp_path):
    written_bass: list[dict[str, Any]] = []

    class _StubClient:
        def send_command(self, cmd: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if cmd == "get_project_overview":
                return {
                    "tempo": 120.0,
                    "signature_numerator": 4,
                    "signature_denominator": 4,
                    "root_note": 0,
                    "scale_name": "Major",
                }
            if cmd == "read_clip_notes":
                # Inverted Cmaj7: E3(52), G3(55), B3(59), C4(60)
                return {
                    "notes": [
                        {"pitch": 52, "start_time": 0.0, "duration": 4.0, "velocity": 90},
                        {"pitch": 55, "start_time": 0.0, "duration": 4.0, "velocity": 90},
                        {"pitch": 59, "start_time": 0.0, "duration": 4.0, "velocity": 90},
                        {"pitch": 60, "start_time": 0.0, "duration": 4.0, "velocity": 90},
                    ]
                }
            if cmd == "write_midi_clip":
                written_bass.extend(params.get("notes") or [])
                return {"notes_written": len(params.get("notes") or [])}
            return {}

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, _ = create_mcp_server(config=cfg, client=_StubClient())  # type: ignore[arg-type]
    res = await mcp.call_tool(
        "generate_pattern_clip",
        {
            "track_ref": "Bass",
            "pattern_type": "bassline",
            "length_bars": 1.0,
            "chord_track_ref": "Chords",
            "params": {"pocket": "reese_sustain"},
        },
    )
    blocks = res.content if hasattr(res, "content") else res[0]
    data = json.loads(blocks[0].text)
    assert data["ok"] is True
    assert written_bass
    # Bass hits true chord root C (pc=0), NOT inverted lowest note E (pc=4)!
    assert all(int(n["pitch"]) % 12 == 0 for n in written_bass)


# ---------------------------------------------------------------------------
# 5. Audio DSP, Capture Rotation, Master Rollback, Browser Index & YAML Resilience
# ---------------------------------------------------------------------------


def test_rotate_captures_cleans_all_wav_tags(tmp_path):
    for i, tag in enumerate(("capture", "stem", "cal", "arc", "refcmp", "capture", "stem", "cal")):
        p = tmp_path / f"{tag}_{i:02d}.wav"
        p.write_bytes(b"RIFF")
        os.utime(p, (1000 + i, 1000 + i))
    rotate_captures(tmp_path, max_files=4)
    remaining = sorted(p.name for p in tmp_path.glob("*.wav"))
    assert len(remaining) == 4
    assert remaining == ["cal_07.wav", "capture_05.wav", "refcmp_04.wav", "stem_06.wav"]


def test_analyzer_uint8_96khz_masking_and_silent_reference(tmp_path):
    # 1. Unsigned 8-bit PCM WAV centered at 128 -> zero DC offset (silence)
    u8_path = tmp_path / "silence_u8.wav"
    with wave.open(str(u8_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)
        wf.setframerate(44100)
        wf.writeframes(bytes([128] * 44100))
    sr_u8, arr_u8 = _load_wav_float64(u8_path)
    assert sr_u8 == 44100
    assert float(np.max(np.abs(arr_u8))) == pytest.approx(0.0)

    # 2. 96 kHz 25 Hz sine -> non-empty 25 Hz 1/3-octave bin
    sr96 = 96000
    t96 = np.linspace(0.0, 1.0, sr96, endpoint=False)
    sig25 = 0.5 * np.sin(2.0 * np.pi * 25.0 * t96)
    spec96, _ = compute_third_octave_spectrum(sig25, sr96)
    assert spec96["25"] > -15.0

    # 3. Silent reference WAV raises ValueError instead of bogus +80 dB deltas
    mix = 0.25 * np.sin(2.0 * np.pi * 440.0 * np.linspace(0.0, 2.0, 48000 * 2, endpoint=False))
    with pytest.raises(ValueError, match="silent"):
        compare_mix_to_reference(np.stack([mix, mix], axis=1), 48000, u8_path, cache_dir=tmp_path)

    # 4. analyze_stem_masking reuses trimmed analyzer spectrum cleanly
    rep = analyze_stem_masking({"A": (48000, mix), "B": (48000, mix)})
    assert rep["conflict_count"] >= 1
    assert analyze_audio_array(np.stack([mix, mix], axis=1), 48000)["psr_min_db"] is None  # <3s


@pytest.mark.asyncio
async def test_calibrate_master_rollback_and_diagnose_stems_skip_bus(tmp_path, monkeypatch):
    import ableton_agent.mcp_server.tools_audio as tools_audio

    applied_loudness: list[float] = []
    # Iteration 1: safe (-12.5 LUFS, -1.5 dBTP, crest 9.0); Iteration 2: unsafe clipping (+0.3 dBTP)
    fake_analyses = [
        {
            "silence_detected": False,
            "short_term_lufs_median": -12.5,
            "integrated_lufs": -12.5,
            "true_peak_dbtp": -1.5,
            "crest_factor_db": 9.0,
        },
        {
            "silence_detected": False,
            "short_term_lufs_median": -8.2,
            "integrated_lufs": -8.2,
            "true_peak_dbtp": 0.3,
            "crest_factor_db": 4.0,
        },
    ]
    idx_iter = {"i": 0}

    monkeypatch.setattr(
        tools_audio,
        "_capture_live_wav",
        lambda *_a, **_kw: (tmp_path / "dummy.wav", {}, {}),
    )
    monkeypatch.setattr(
        tools_audio,
        "analyze_wav_file",
        lambda *_a, **_kw: fake_analyses[min(idx_iter["i"], len(fake_analyses) - 1)],
    )

    def _fake_semantic_chain(**kw):
        applied_loudness.append(float(kw["controls"]["loudness"]))
        if len(applied_loudness) > 1 and idx_iter["i"] < len(fake_analyses) - 1:
            idx_iter["i"] += 1
        return {"mode": "native_chain_fallback"}

    monkeypatch.setattr(tools_audio, "run_semantic_chain", _fake_semantic_chain)

    sr = 48000
    t = np.linspace(0.0, 1.0, sr, endpoint=False)
    tone = np.stack([0.2 * np.sin(2.0 * np.pi * 220.0 * t)] * 2, axis=1)
    monkeypatch.setattr(tools_audio, "_load_wav_float64", lambda _p: (sr, tone))

    class _StubClient:
        def send_command(self, cmd: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if cmd == "get_project_overview":
                return {
                    "tempo": 120.0,
                    "signature_numerator": 4,
                    "signature_denominator": 4,
                    "tracks": [
                        {"index": 0, "name": "Drums", "type": "midi", "mute": False, "solo": False},
                        {"index": 1, "name": "Bass", "type": "midi", "mute": False, "solo": False},
                        {"index": 2, "name": "Drum Bus", "type": "audio", "mute": False, "solo": False},
                    ],
                    "return_tracks": [],
                }
            if cmd == "get_track_detail":
                tref = params["track_ref"]
                if tref in (0, "Drums"):
                    return {"routing": {"output_type": "Drum Bus"}}
                return {"routing": {"output_type": "Main"}}
            return {}

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, _ = create_mcp_server(config=cfg, client=_StubClient())  # type: ignore[arg-type]

    # 1. Master calibration rolls back from unsafe iteration 2 (72.5) to safe iteration 1 (45.0)
    res_cal = await mcp.call_tool(
        "calibrate_master_loudness",
        {"genre": "lofi_hiphop", "target_lufs": -11.0, "max_iterations": 2},
    )
    b_cal = res_cal.content if hasattr(res_cal, "content") else res_cal[0]
    d_cal = json.loads(b_cal[0].text)
    assert d_cal["ok"] is True
    assert d_cal["converged"] is False
    assert d_cal["rolled_back_to_safe"] is True
    assert d_cal["final_loudness_control"] == 45.0
    assert applied_loudness[-1] == 45.0

    # 2. diagnose_stems(tracks=None) skips downstream "Drum Bus"
    res_stems = await mcp.call_tool("diagnose_stems", {})
    b_stems = res_stems.content if hasattr(res_stems, "content") else res_stems[0]
    d_stems = json.loads(b_stems[0].text)
    assert d_stems["ok"] is True
    assert d_stems["skipped_bus_tracks"] == ["Drum Bus"]
    assert set(d_stems["stems"].keys()) == {"Drums", "Bass"}


def test_browser_sync_atomic_on_failure_and_like_escape(tmp_path):
    store = BrowserIndexStore(tmp_path / "idx.db")
    store.upsert_items(
        [
            {"uri": "u:eq8", "name": "EQ Eight", "category": "audio_effects", "path": "audio_effects/EQ Eight"},
        ]
    )

    # Empty string & LIKE wildcard safety
    assert store.find_exact_device_uri("") is None
    assert store.find_exact_device_uri("   ") is None
    assert store.find_exact_device_uri("%") is None
    assert store.find_exact_device_uri("____") is None

    # Mid-scan failure preserves existing index & closes scan_id
    closed_scans: list[str] = []
    calls = {"n": 0}

    class _FailingClient:
        def send_command(self, cmd: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            if cmd == "close_browser_scan":
                closed_scans.append(str(params["scan_id"]))
                return {"closed": True}
            if cmd == "scan_browser_chunk":
                calls["n"] += 1
                if calls["n"] == 1:
                    return {
                        "scan_id": "scan-99",
                        "done": False,
                        "items": [{"uri": "u:new", "name": "New", "category": "audio_effects", "path": "audio_effects/New"}],
                    }
                raise RuntimeError("Live disconnected mid-scan")
            return {}

    with pytest.raises(RuntimeError, match="Live disconnected"):
        sync_browser_index(
            _FailingClient(),  # type: ignore[arg-type]
            store,
            categories=["audio_effects"],
            clear_first=True,
        )

    assert closed_scans == ["scan-99"]
    # Existing EQ Eight item MUST still be intact!
    assert store.find_exact_device_uri("EQ Eight") == "u:eq8"


def test_genre_registry_skips_broken_custom_yaml(tmp_path):
    custom_dir = tmp_path / "custom_genres"
    custom_dir.mkdir()
    (custom_dir / "broken_syntax.yaml").write_text("key: [unclosed\n  bad: :", encoding="utf-8")
    (custom_dir / "broken_schema.yaml").write_text("key: lofi_hiphop\nbpm_sweet_spot: not_a_number\n", encoding="utf-8")
    (custom_dir / "good_custom.yaml").write_text("key: hyperpop\nname: Hyperpop\nbpm_sweet_spot: 155\n", encoding="utf-8")

    reg = load_genre_registry(extra_dirs=[custom_dir], include_user_dirs=False)
    assert "lofi_hiphop" in reg.genres
    assert reg.genres["lofi_hiphop"].bpm_sweet_spot == 82.0  # builtin preserved despite bad override
    assert "hyperpop" in reg.genres
    assert len(reg.load_warnings) == 2
