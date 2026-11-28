"""End-to-end integration tests wiring FastMCP (all 24 tools + 6 prompts) to a realistic Mock Live TCP Server."""

from __future__ import annotations

import copy
import json
import socket
import threading
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ableton_agent import PROTOCOL_VERSION
from ableton_agent.client import AbletonClient
from ableton_agent.config import RuntimeConfig
from ableton_agent.mcp_server.server import create_mcp_server
from ableton_agent.protocol import recv_frame, send_frame


class MockLiveServer:
    """Stateful TCP mock implementing AbletonAgent's framed protocol, atomic undo, and revision tracking."""

    def __init__(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(4)
        self._sock.settimeout(0.2)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

        self.revision = 1
        self.undo_stack: list[dict[str, Any]] = []
        self.redo_stack: list[dict[str, Any]] = []
        self.state: dict[str, Any] = {
            "tempo": 82.0,
            "sig_num": 4,
            "sig_den": 4,
            "root_note": 5,
            "scale_name": "Minor",
            "scale_mode": True,
            "is_playing": False,
            "back_to_arranger": False,
            "locators": [],
            "tracks": [],
            "return_tracks": [
                {"name": "A-Reverb", "volume_db": 0.0, "pan": 0.0, "mute": False, "solo": False, "devices": []}
            ],
            "master_track": {"name": "Master", "volume_db": 0.0, "pan": 0.0, "devices": []},
        }
        self.browser_items = [
            {"uri": "uri:drums:lofi_kit", "name": "Dusty Boom Bap Kit", "category": "drums", "path": "drums/Dusty Boom Bap Kit", "is_loadable": True},
            {"uri": "uri:sounds:rhodes", "name": "Warm Rhodes Electric", "category": "sounds", "path": "sounds/Keys/Warm Rhodes Electric", "is_loadable": True},
            {"uri": "uri:fx:eq8", "name": "EQ Eight", "category": "audio_effects", "path": "audio_effects/EQ Eight", "is_loadable": True},
            {"uri": "uri:fx:comp", "name": "Compressor", "category": "audio_effects", "path": "audio_effects/Compressor", "is_loadable": True},
            {"uri": "uri:fx:sat", "name": "Saturator", "category": "audio_effects", "path": "audio_effects/Saturator", "is_loadable": True},
            {"uri": "uri:fx:util", "name": "Utility", "category": "audio_effects", "path": "audio_effects/Utility", "is_loadable": True},
            {"uri": "uri:fx:autopan", "name": "Auto Pan", "category": "audio_effects", "path": "audio_effects/Auto Pan", "is_loadable": True},
            {"uri": "uri:fx:glue", "name": "Glue Compressor", "category": "audio_effects", "path": "audio_effects/Glue Compressor", "is_loadable": True},
            {"uri": "uri:fx:lim", "name": "Limiter", "category": "audio_effects", "path": "audio_effects/Limiter", "is_loadable": True},
        ]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=1.5)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_conn, args=(conn,), daemon=True).start()

    def _handle_conn(self, conn: socket.socket) -> None:
        conn.settimeout(2.0)
        try:
            while not self._stop.is_set():
                try:
                    req = recv_frame(conn)
                except Exception:
                    break
                resp = self._dispatch(req)
                send_frame(conn, resp)
        finally:
            conn.close()

    def _resolve_track(self, tref: int | str) -> tuple[dict[str, Any], str, int]:
        if isinstance(tref, int):
            return self.state["tracks"][tref], "track", tref
        s = str(tref)
        if s.lower() == "master":
            return self.state["master_track"], "master", -1
        if s.lower().startswith("return:"):
            idx = int(s.split(":")[1])
            return self.state["return_tracks"][idx], "return", idx
        for i, t in enumerate(self.state["tracks"]):
            if t["name"].lower() == s.lower():
                return t, "track", i
        raise KeyError(f"Track {tref!r} not found")

    def _snapshot(self) -> None:
        self.undo_stack.append(copy.deepcopy(self.state))
        self.redo_stack.clear()

    def _dispatch(self, req: dict[str, Any]) -> dict[str, Any]:
        cmd = req["command"]
        p = req.get("params") or {}
        req_id = req["id"]

        if p.get("expected_revision") is not None and int(p["expected_revision"]) != self.revision:
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.revision,
                "error": {"code": "ERR_REVISION_MISMATCH", "message": "Revision mismatch", "details": {}},
            }

        try:
            res = self._run_cmd(cmd, p)
            return {"id": req_id, "ok": True, "state_revision": self.revision, "result": res, "error": None}
        except Exception as exc:
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.revision,
                "error": {"code": "ERR_INVALID_PARAM", "message": str(exc), "details": {}},
            }

    def _run_cmd(self, cmd: str, p: dict[str, Any]) -> dict[str, Any]:
        if cmd == "get_script_info":
            return {"script_name": "AbletonAgent", "protocol_version": PROTOCOL_VERSION, "live_version": "12.1.5", "framework": "ableton.v2"}
        if cmd == "get_project_overview":
            return {
                "state_revision": self.revision,
                "tempo": self.state["tempo"],
                "signature_numerator": self.state["sig_num"],
                "signature_denominator": self.state["sig_den"],
                "beats_per_bar": 4.0,
                "root_note": self.state["root_note"],
                "scale_name": self.state["scale_name"],
                "scale_mode": self.state["scale_mode"],
                "is_playing": self.state["is_playing"],
                "back_to_arranger": self.state["back_to_arranger"],
                "locators": self.state["locators"],
                "tracks": [{"index": i, "name": t["name"], "type": t["type"], "volume_db": t["volume_db"], "solo": t["solo"]} for i, t in enumerate(self.state["tracks"])],
                "return_tracks": [{"index": i, "name": r["name"]} for i, r in enumerate(self.state["return_tracks"])],
                "master_track": {"name": "Master", "devices": [d["name"] for d in self.state["master_track"]["devices"]]},
            }
        if cmd == "get_track_detail":
            t, kind, idx = self._resolve_track(p["track_ref"])
            return {"index": idx, "kind": kind, "name": t["name"], "devices": t["devices"]}
        if cmd == "undo":
            if self.undo_stack:
                self.redo_stack.append(copy.deepcopy(self.state))
                self.state = self.undo_stack.pop()
                self.revision += 1
                return {"undone_steps": 1}
            return {"undone_steps": 0}
        if cmd == "redo":
            if self.redo_stack:
                self.undo_stack.append(copy.deepcopy(self.state))
                self.state = self.redo_stack.pop()
                self.revision += 1
                return {"redone_steps": 1}
            return {"redone_steps": 0}
        if cmd == "set_song_settings":
            self._snapshot()
            upd = {}
            for k in ("bpm", "signature_numerator", "signature_denominator", "root_note", "scale_name", "scale_mode"):
                if k in p:
                    key = "tempo" if k == "bpm" else ("sig_num" if k == "signature_numerator" else ("sig_den" if k == "signature_denominator" else k))
                    self.state[key] = p[k]
                    upd[k] = p[k]
            self.revision += 1
            return {"updated": upd}
        if cmd == "create_track":
            self._snapshot()
            idx = len(self.state["tracks"])
            tr = {
                "type": p.get("track_type", "midi"),
                "name": p.get("name") or f"Track {idx}",
                "volume_db": 0.0,
                "pan": 0.0,
                "mute": False,
                "solo": False,
                "devices": [],
                "session_clips": {},
                "arrangement_clips": [],
            }
            self.state["tracks"].append(tr)
            loaded = []
            if p.get("device_uri"):
                loaded = self._add_device(tr, p["device_uri"], None)
            self.revision += 1
            return {"index": idx, "kind": "track", "name": tr["name"], "loaded_devices": loaded}
        if cmd == "delete_track":
            self._snapshot()
            _, _, idx = self._resolve_track(p["track_ref"])
            removed = self.state["tracks"].pop(idx)
            self.revision += 1
            return {"deleted": True, "index": idx, "name": removed["name"]}
        if cmd == "set_track_routing":
            self._snapshot()
            t, _, idx = self._resolve_track(p["track_ref"])
            self.revision += 1
            return {"track_index": idx, "track_name": t["name"], "updated": p}
        if cmd == "scan_browser_chunk":
            return {"scan_id": "mock_1", "items": self.browser_items, "done": True, "scanned_count": len(self.browser_items)}
        if cmd == "load_device":
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            added = self._add_device(t, p["uri"], p.get("rename_to"))
            self.revision += 1
            return {"track_kind": kind, "track_index": idx, "added_devices": added}
        if cmd == "get_drum_pads":
            return {"pads": [{"note": 36, "name": "Kick Dusty"}, {"note": 38, "name": "Snare Vinyl"}, {"note": 42, "name": "CHH Tape"}]}
        if cmd == "set_device_params":
            self._snapshot()
            self.revision += 1
            return {"applied": [{"name": k, "value": v, "display": str(v)} for k, v in p["params"].items()], "warnings": []}
        if cmd == "write_midi_clip":
            self._snapshot()
            t, _, idx = self._resolve_track(p["track_ref"])
            slot = p["clip_target"].get("slot_index", 0)
            t["session_clips"][slot] = {"name": p.get("name", "Clip"), "length_beats": p["length_beats"], "notes": p["notes"]}
            self.revision += 1
            return {"track_index": idx, "notes_written": len(p["notes"]), "length_beats": p["length_beats"]}
        if cmd == "read_clip_notes":
            t, _, idx = self._resolve_track(p["track_ref"])
            slot = p["clip_target"].get("slot_index", 0)
            clip = t["session_clips"][slot]
            return {"track_index": idx, "notes": clip["notes"], "note_count": len(clip["notes"])}
        if cmd == "import_audio_clip":
            self._snapshot()
            self.revision += 1
            return {"imported": True, "file_path": p["file_path"]}
        if cmd == "edit_clip_properties":
            self._snapshot()
            self.revision += 1
            return {"updated": p}
        if cmd == "batch_arrange":
            self._snapshot()
            for pl in p["placements"]:
                t, _, _ = self._resolve_track(pl["track_ref"])
                t["arrangement_clips"].append(pl)
            if p.get("locators"):
                self.state["locators"] = p["locators"]
            self.revision += 1
            return {"stamped_clips": len(p["placements"]), "locators": self.state["locators"]}
        if cmd == "set_locators":
            self._snapshot()
            self.state["locators"] = p["locators"]
            self.revision += 1
            return {"locators": self.state["locators"]}
        if cmd == "write_clip_automation":
            self._snapshot()
            self.revision += 1
            return {"steps_inserted": len(p["steps"])}
        if cmd == "set_mixer":
            self._snapshot()
            for u in p["updates"]:
                t, _, _ = self._resolve_track(u["track_ref"])
                if "volume_db" in u:
                    t["volume_db"] = u["volume_db"]
                if "solo" in u:
                    t["solo"] = bool(u["solo"])
            self.revision += 1
            return {"updated": p["updates"]}
        if cmd == "play_section":
            self.state["is_playing"] = p.get("action") != "stop"
            if p.get("mode") == "arrangement":
                self.state["back_to_arranger"] = False
            return {"is_playing": self.state["is_playing"], "mode": p.get("mode")}
        raise ValueError(f"Unhandled mock command {cmd}")

    def _add_device(self, track: dict[str, Any], uri: str, rename_to: str | None) -> list[dict[str, Any]]:
        cls_map = {
            "uri:fx:eq8": "Eq8",
            "uri:fx:comp": "Compressor2",
            "uri:fx:sat": "Saturator",
            "uri:fx:util": "StereoGain",
            "uri:fx:autopan": "AutoPan",
            "uri:fx:glue": "GlueCompressor",
            "uri:fx:lim": "Limiter",
        }
        name = rename_to or next((b["name"] for b in self.browser_items if b["uri"] == uri), uri)
        dev = {"index": len(track["devices"]), "name": name, "class_name": cls_map.get(uri, "InstrumentDevice")}
        track["devices"].append(dev)
        return [dev]


def _write_test_wav(path: Path) -> None:
    sr = 48000
    t = np.linspace(0.0, 2.0, sr * 2, endpoint=False)
    sig = (0.18 * np.sin(2.0 * np.pi * 220.0 * t) + 0.08 * np.sin(2.0 * np.pi * 660.0 * t))
    pcm = (np.stack([sig, sig], axis=1) * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


@pytest.mark.asyncio
async def test_full_24_tools_and_6_prompts_end_to_end(tmp_path, monkeypatch):
    mock_srv = MockLiveServer()
    mock_srv.start()
    cfg = RuntimeConfig(host="127.0.0.1", port=mock_srv.port, default_timeout_sec=5.0, data_dir=tmp_path)
    client = AbletonClient(cfg)
    mcp, _ctx = create_mcp_server(config=cfg, client=client)

    try:
        tools = await mcp.list_tools()
        prompts = await mcp.list_prompts()
        assert len(tools) == 24
        assert len(prompts) == 6

        async def call(tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            res = await mcp.call_tool(tool_name, args or {})
            if hasattr(res, "content"):
                blocks = res.content
            else:
                blocks = res[0] if isinstance(res, tuple) else res
            return json.loads(blocks[0].text)

        # 1. Overview & Song settings
        ov = await call("get_project_overview")
        assert ov["ok"] is True and ov["tempo"] == 82.0

        s_res = await call("set_song_settings", {"bpm": 84.0, "root_note": "F", "scale_name": "Minor", "scale_mode": True})
        assert s_res["ok"] is True

        # 2. Browser sync & search
        sync = await call("sync_browser_index")
        assert sync["ok"] is True and sync["synced_items"] == 9
        srch = await call("search_browser", {"query": "电钢"})
        assert srch["ok"] is True and srch["count"] >= 1

        # 3. Create Drums + Chords + Audio tracks
        t_drums = await call("create_track", {"track_type": "midi", "name": "Drums", "device_uri_or_query": "Dusty Boom Bap Kit"})
        assert t_drums["ok"] is True and t_drums["index"] == 0
        pads = await call("get_drum_pads", {"track_ref": "Drums"})
        assert pads["ok"] is True and pads["pads"][0]["note"] == 36

        t_keys = await call("create_track", {"track_type": "midi", "name": "Chords"})
        assert t_keys["ok"] is True
        ld = await call("load_device", {"track_ref": "Chords", "uri_or_query": "Warm Rhodes Electric"})
        assert ld["ok"] is True and len(ld["added_devices"]) == 1
        assert (await call("set_device_params", {"track_ref": "Chords", "device_ref": 0, "params": {"Tone": 0.6}, "normalized": True}))["ok"] is True

        t_audio = await call("create_track", {"track_type": "audio", "name": "Vinyl"})
        assert t_audio["ok"] is True
        assert (await call("import_audio_clip", {"track_ref": "Vinyl", "file_path": "C:/samples/vinyl.wav"}))["ok"] is True
        assert (await call("set_track_routing", {"track_ref": "Vinyl", "monitor_state": "off"}))["ok"] is True

        # 4. Write & read MIDI with scale_lock + lofi_dilla humanize
        w_res = await call(
            "write_midi_clip",
            {
                "track_ref": "Chords",
                "length_bars": 4.0,
                "name": "Fm9 Loop",
                "scale_lock": "snap",
                "humanize": "lofi_dilla",
                "notes": [
                    {"pitch": "F3", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 80},
                    {"pitch": "Ab3", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 78},
                    {"pitch": "C4", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 76},
                ],
            },
        )
        assert w_res["ok"] is True and w_res["notes_written"] == 3
        rd = await call("read_clip_notes", {"track_ref": "Chords"})
        assert rd["ok"] is True and rd["note_count"] == 3 and rd["notes"][0]["pitch_name"] == "F3"
        assert (await call("edit_clip_properties", {"track_ref": "Chords", "looping": True}))["ok"] is True

        # 5. Automation, locators, batch_arrange & revision mismatch guard
        auto = await call(
            "write_clip_automation",
            {
                "track_ref": "Chords",
                "device_ref": 0,
                "param_name": "Tone",
                "points": [{"bar": 1.0, "value": 0.2}, {"bar": 5.0, "value": 0.85}],
                "curve": "s_curve",
            },
        )
        assert auto["ok"] is True and auto["steps_inserted"] == 64

        stale = await call(
            "delete_track",
            {"track_ref": "Vinyl", "expected_revision": 1},  # Intentionally stale
        )
        assert stale["ok"] is False and stale["error"]["code"] == "ERR_REVISION_MISMATCH"

        arr = await call(
            "batch_arrange",
            {
                "sections": [
                    {"name": "Intro", "start_bar": 1, "end_bar": 5, "tracks": [{"track_ref": "Chords", "slot_index": 0}]},
                    {"name": "Hook", "start_bar": 5, "end_bar": 13, "tracks": [{"track_ref": "Chords", "slot_index": 0}]},
                ],
            },
        )
        assert arr["ok"] is True and arr["stamped_clips"] == 2
        assert (await call("set_locators", {"locators": [{"name": "Outro", "bar": 13}]}))["ok"] is True

        # Atomic undo + redo
        assert (await call("undo", {"steps": 1}))["ok"] is True
        assert (await call("redo", {"steps": 1}))["ok"] is True

        # Delete & inspect track detail
        det = await call("get_track_detail", {"track_ref": "Chords"})
        assert det["ok"] is True
        assert (await call("delete_track", {"track_ref": "Vinyl"}))["ok"] is True

        # 6. Mixer + dual-track semantic chains (zero .adg -> native fallback)
        mx = await call("set_mixer", {"updates": [{"track_ref": "Chords", "volume_db": -9.0, "pan": 0.1}]})
        assert mx["ok"] is True
        cs = await call("apply_semantic_chain", {"track_ref": "Chords", "chain_type": "channel_strip", "controls": {"low_cut_hz": 160, "warmth": 40}})
        assert cs["ok"] is True and cs["mode"] == "native_chain_fallback"
        mc = await call("apply_semantic_chain", {"track_ref": "master", "chain_type": "master_chain", "controls": {"glue": 30, "loudness": 40, "ceiling_db": -1.0}})
        assert mc["ok"] is True and mc["mode"] == "native_chain_fallback"

        # 7. Playback & mocked WASAPI loopback listen_and_analyze
        assert (await call("play_section", {"mode": "arrangement", "start_bar": 1, "end_bar": 5}))["ok"] is True

        def _fake_record(*, duration_sec, output_path, audio_device=None, on_stream_ready=None):
            if callable(on_stream_ready):
                on_stream_ready()
            _write_test_wav(output_path)
            return {"wav_path": str(output_path), "device_name": "Mock WASAPI Loopback", "recorded_sec": 2.0}

        monkeypatch.setattr("ableton_agent.mcp_server.tools_audio.record_loopback_wav", _fake_record)
        listen = await call("listen_and_analyze", {"mode": "arrangement", "start_bar": 5, "bars": 2, "genre": "lofi_hiphop"})
        assert listen["ok"] is True
        assert listen["analysis"]["silence_detected"] is False
        assert listen["analysis"]["true_peak_dbtp"] < -1.0

        # Isolated stem solo check: Drums soloed during capture and cleanly restored to False afterward
        solo_seen = []

        def _fake_record_check_solo(*, duration_sec, output_path, audio_device=None, on_stream_ready=None):
            if callable(on_stream_ready):
                on_stream_ready()
            solo_seen.append([(t["name"], t["solo"]) for t in mock_srv.state["tracks"]])
            _write_test_wav(output_path)
            return {"wav_path": str(output_path), "device_name": "Mock WASAPI Loopback", "recorded_sec": 2.0}

        monkeypatch.setattr("ableton_agent.mcp_server.tools_audio.record_loopback_wav", _fake_record_check_solo)
        listen_solo = await call(
            "listen_and_analyze",
            {"mode": "session", "bars": 2, "genre": "lofi_hiphop", "solo_tracks": ["Drums"]},
        )
        assert listen_solo["ok"] is True
        assert listen_solo["solo_tracks"] == ["Drums"]
        assert ("Drums", True) in solo_seen[0] and ("Chords", False) in solo_seen[0]
        # Original un-soloed state restored cleanly
        assert all(t["solo"] is False for t in mock_srv.state["tracks"])
    finally:
        client.close()
        mock_srv.stop()
