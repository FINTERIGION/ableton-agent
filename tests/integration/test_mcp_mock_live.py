"""End-to-end integration tests wiring FastMCP (all 31 tools + 6 prompts) to a realistic Mock Live TCP Server."""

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
from ableton_agent.installer.hosts import install_antigravity_plugin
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
        self.cold_uris: set[str] = {"uri:sounds:rhodes"}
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
            {"uri": "uri:inst:wavetable", "name": "Wavetable", "category": "instruments", "path": "instruments/Wavetable", "is_loadable": True},
            {"uri": "uri:fx:eq8", "name": "EQ Eight", "category": "audio_effects", "path": "audio_effects/EQ Eight", "is_loadable": True},
            {"uri": "uri:fx:comp", "name": "Compressor", "category": "audio_effects", "path": "audio_effects/Compressor", "is_loadable": True},
            {"uri": "uri:fx:sat", "name": "Saturator", "category": "audio_effects", "path": "audio_effects/Saturator", "is_loadable": True},
            {"uri": "uri:fx:util", "name": "Utility", "category": "audio_effects", "path": "audio_effects/Utility", "is_loadable": True},
            {"uri": "uri:fx:autopan", "name": "Auto Pan", "category": "audio_effects", "path": "audio_effects/Auto Pan", "is_loadable": True},
            {"uri": "uri:fx:glue", "name": "Glue Compressor", "category": "audio_effects", "path": "audio_effects/Glue Compressor", "is_loadable": True},
            {"uri": "uri:fx:lim", "name": "Limiter", "category": "audio_effects", "path": "audio_effects/Limiter", "is_loadable": True},
            {"uri": "uri:fx:ott", "name": "OTT.adv", "category": "audio_effects", "path": "audio_effects/Multiband Dynamics/OTT.adv", "is_loadable": True},
            {"uri": "uri:fx:mbd", "name": "Multiband Dynamics", "category": "audio_effects", "path": "audio_effects/Multiband Dynamics", "is_loadable": True},
            {"uri": "uri:fx:roar", "name": "Roar", "category": "audio_effects", "path": "audio_effects/Roar", "is_loadable": True},
            {"uri": "uri:fx:hybrid", "name": "Hybrid Reverb", "category": "audio_effects", "path": "audio_effects/Hybrid Reverb", "is_loadable": True},
            {"uri": "uri:fx:echo", "name": "Echo", "category": "audio_effects", "path": "audio_effects/Echo", "is_loadable": True},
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
            msg = str(exc)
            code = "ERR_DEVICE_NOT_FOUND" if "Cold cache miss" in msg else "ERR_INVALID_PARAM"
            return {
                "id": req_id,
                "ok": False,
                "state_revision": self.revision,
                "error": {"code": code, "message": msg, "details": {}},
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
                "return_tracks": [{"index": i, "name": r["name"], "solo": r["solo"]} for i, r in enumerate(self.state["return_tracks"])],
                "master_track": {"name": "Master", "devices": [d["name"] for d in self.state["master_track"]["devices"]]},
            }
        if cmd == "get_musical_context":
            tracks_ctx = []
            for i, t in enumerate(self.state["tracks"]):
                s_clips = [
                    {
                        "slot_index": slot,
                        "name": c["name"],
                        "length_beats": c["length_beats"],
                        "is_midi_clip": True,
                        "notes": c["notes"],
                    }
                    for slot, c in sorted(t.get("session_clips", {}).items())
                ]
                has_drum = any("drum" in str(d.get("name", "")).lower() or "kit" in str(d.get("name", "")).lower() for d in t["devices"])
                tracks_ctx.append(
                    {
                        "index": i,
                        "name": t["name"],
                        "type": t["type"],
                        "volume_db": t["volume_db"],
                        "mute": t["mute"],
                        "devices": [d["name"] for d in t["devices"]],
                        "drum_pads": {36: "Kick Dusty", 38: "Snare Vinyl", 42: "CHH Tape"} if has_drum else {},
                        "session_clips": s_clips,
                    }
                )
            return {
                "state_revision": self.revision,
                "tempo": self.state["tempo"],
                "signature_numerator": self.state["sig_num"],
                "signature_denominator": self.state["sig_den"],
                "beats_per_bar": 4.0,
                "root_note": self.state["root_note"],
                "scale_name": self.state["scale_name"],
                "scale_mode": self.state["scale_mode"],
                "scenes": [{"index": 0, "name": "Scene 1"}],
                "locators": self.state["locators"],
                "tracks": tracks_ctx,
            }
        if cmd == "get_track_detail":
            t, kind, idx = self._resolve_track(p["track_ref"])
            s_clips = [
                {"slot_index": slot, "name": c["name"], "length_beats": c["length_beats"], "is_midi_clip": True}
                for slot, c in sorted(t.get("session_clips", {}).items())
            ]
            return {
                "index": idx,
                "kind": kind,
                "name": t["name"],
                "volume_db": t.get("volume_db", 0.0),
                "volume_raw": 0.78,
                "devices": t["devices"],
                "session_clips": s_clips,
            }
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
        if cmd == "rename_track":
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            old_name = t["name"]
            t["name"] = str(p["name"])
            self.revision += 1
            return {"kind": kind, "index": idx, "old_name": old_name, "name": t["name"]}
        if cmd == "set_track_routing":
            self._snapshot()
            t, _, idx = self._resolve_track(p["track_ref"])
            self.revision += 1
            return {"track_index": idx, "track_name": t["name"], "updated": p}
        if cmd == "scan_browser_chunk":
            cats = set(p.get("categories") or [])
            items = [it for it in self.browser_items if not cats or it["category"] in cats]
            for it in items:
                self.cold_uris.discard(it["uri"])
            return {"scan_id": "mock_1", "items": items, "done": True, "scanned_count": len(items)}
        if cmd == "close_browser_scan":
            return {"closed": True, "scan_id": p.get("scan_id")}
        if cmd == "load_device":
            if p["uri"] in self.cold_uris:
                raise KeyError(f"Cold cache miss for {p['uri']}")
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            added = self._add_device(t, p["uri"], p.get("rename_to"), position=p.get("position", "end"))
            self.revision += 1
            return {
                "track_kind": kind,
                "track_index": idx,
                "added_devices": added,
                "device_chain": [{"index": d["index"], "name": d["name"]} for d in t["devices"]],
            }
        if cmd == "get_device_params":
            t, kind, idx = self._resolve_track(p["track_ref"])
            d_ref = p["device_ref"]
            dev = t["devices"][int(d_ref)] if isinstance(d_ref, int) or str(d_ref).isdigit() else next(
                d for d in t["devices"] if str(d_ref).lower() in d["name"].lower()
            )
            all_p = dev.get("parameters") or [
                {"index": 0, "name": "Device On", "value": 1.0, "min": 0.0, "max": 1.0, "normalized_value": 1.0, "is_enabled": True, "display": "On"},
                {"index": 1, "name": "Osc 1 Transp", "value": 0.0, "min": -24.0, "max": 24.0, "normalized_value": 0.5, "is_enabled": True, "display": "0 st"},
                {"index": 26, "name": "Flt 1 Freq", "value": 0.55, "min": 0.0, "max": 1.0, "normalized_value": 0.55, "is_enabled": True, "display": "920 Hz"},
            ]
            q = str(p.get("query") or "").strip().lower()
            toks = q.split() if q else []
            matched = [it for it in all_p if all(tok in it["name"].lower() for tok in toks)]
            off = int(p.get("offset", 0))
            lim = int(p.get("limit", 64))
            page = matched[off : off + lim]
            return {
                "track_kind": kind,
                "track_index": idx,
                "device_index": dev["index"],
                "device_name": dev["name"],
                "total_parameters": len(all_p),
                "matched_count": len(matched),
                "has_more": (off + len(page)) < len(matched),
                "parameters": page,
            }
        if cmd == "delete_device":
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            d_ref = p["device_ref"]
            d_idx = int(d_ref) if isinstance(d_ref, int) or str(d_ref).isdigit() else next(
                i for i, d in enumerate(t["devices"]) if str(d_ref).lower() in d["name"].lower()
            )
            removed = t["devices"].pop(d_idx)
            for i, d in enumerate(t["devices"]):
                d["index"] = i
            self.revision += 1
            return {
                "deleted": True,
                "deleted_device_name": removed["name"],
                "remaining_devices": [{"index": d["index"], "name": d["name"]} for d in t["devices"]],
            }
        if cmd == "move_device":
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            d_ref = p["device_ref"]
            old_i = int(d_ref) if isinstance(d_ref, int) or str(d_ref).isdigit() else next(
                i for i, d in enumerate(t["devices"]) if str(d_ref).lower() in d["name"].lower()
            )
            dev = t["devices"].pop(old_i)
            dst_t = t if p.get("target_track_ref") is None else self._resolve_track(p["target_track_ref"])[0]
            pos_raw = p.get("target_position", "end")
            pos = len(dst_t["devices"]) if str(pos_raw) == "end" else (0 if str(pos_raw) == "start" else int(pos_raw))
            pos = max(0, min(pos, len(dst_t["devices"])))
            dst_t["devices"].insert(pos, dev)
            for tr_upd in (t, dst_t):
                for i, d in enumerate(tr_upd["devices"]):
                    d["index"] = i
            self.revision += 1
            return {
                "moved": True,
                "old_index": old_i,
                "new_index": dev["index"],
                "target_devices": [{"index": d["index"], "name": d["name"]} for d in dst_t["devices"]],
            }
        if cmd == "get_drum_pads":
            return {"pads": [{"note": 36, "name": "Kick Dusty"}, {"note": 38, "name": "Snare Vinyl"}, {"note": 42, "name": "CHH Tape"}]}
        if cmd == "set_device_params":
            self._snapshot()
            self.revision += 1
            return {"applied": [{"name": k, "value": v, "display": str(v)} for k, v in p["params"].items()], "warnings": []}
        if cmd == "set_device_routing":
            self._snapshot()
            t, kind, idx = self._resolve_track(p["track_ref"])
            self.revision += 1
            return {
                "track_kind": kind,
                "track_index": idx,
                "track_name": t["name"],
                "device_index": p["device_ref"],
                "sidechain_enabled": bool(p.get("enable_sidechain", True)),
                "input_routing_type": str(p.get("source_track", "Drums")),
                "input_routing_channel": str(p.get("tap_point", "Post FX")),
                "warnings": [],
            }
        if cmd == "write_midi_clip":
            self._snapshot()
            t, _, idx = self._resolve_track(p["track_ref"])
            slot = p["clip_target"].get("slot_index", 0)
            if p.get("mode") == "append" and slot in t["session_clips"]:
                existing = t["session_clips"][slot]["notes"]
                merged = list(existing) + list(p["notes"])
                t["session_clips"][slot]["notes"] = merged
            else:
                t["session_clips"][slot] = {"name": p.get("name", "Clip"), "length_beats": p["length_beats"], "notes": p["notes"]}
            self.revision += 1
            return {"track_index": idx, "notes_written": len(p["notes"]), "length_beats": p["length_beats"]}
        if cmd == "read_clip_notes":
            t, _, idx = self._resolve_track(p["track_ref"])
            slot = p["clip_target"].get("slot_index", 0)
            clip = t["session_clips"][slot]
            return {"track_index": idx, "notes": clip["notes"], "note_count": len(clip["notes"])}
        if cmd == "duplicate_clip":
            self._snapshot()
            src_t, _, src_idx = self._resolve_track(p["source_track_ref"])
            dst_t, _, dst_idx = (
                (src_t, "track", src_idx)
                if p.get("target_track_ref") is None
                else self._resolve_track(p["target_track_ref"])
            )
            src_clip = copy.deepcopy(src_t["session_clips"][int(p["source_slot_index"])])
            if p.get("name"):
                src_clip["name"] = str(p["name"])
            dst_t["session_clips"][int(p["target_slot_index"])] = src_clip
            self.revision += 1
            return {
                "duplicated": True,
                "source_track_index": src_idx,
                "target_track_index": dst_idx,
                "clip_name": src_clip["name"],
                "length_beats": src_clip["length_beats"],
            }
        if cmd == "edit_clip_notes":
            self._snapshot()
            t, _, idx = self._resolve_track(p["track_ref"])
            slot = p["clip_target"].get("slot_index", 0)
            clip = t["session_clips"][slot]
            act = p["action"]
            orig = list(clip["notes"])
            removed = 0
            modified = 0
            out = []
            if act == "trim_end":
                cut = clip["length_beats"] - float(p["pre_drop_gap_beats"]) if p.get("pre_drop_gap_beats") is not None else float(p["cut_beat"])
                for n in orig:
                    if n["start_time"] >= cut - 1e-4:
                        removed += 1
                    elif n["start_time"] + n["duration"] > cut + 1e-4:
                        upd = dict(n)
                        upd["duration"] = round(cut - n["start_time"], 5)
                        out.append(upd)
                        modified += 1
                    else:
                        out.append(n)
            elif act == "transpose":
                st = int(p["semitones"])
                for n in orig:
                    upd = dict(n)
                    upd["pitch"] = max(0, min(127, int(n["pitch"]) + st))
                    out.append(upd)
                    modified += 1
            else:
                out = orig
            clip["notes"] = out
            self.revision += 1
            return {"track_index": idx, "action": act, "removed_count": removed, "modified_count": modified, "remaining_note_count": len(out)}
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
                self.state["locators"] = [
                    {**loc, "bar": round(float(loc["time_beats"]) / 4.0 + 1.0, 3)}
                    for loc in p["locators"]
                ]
            self.revision += 1
            return {"stamped_clips": len(p["placements"]), "locators": self.state["locators"]}
        if cmd == "set_locators":
            self._snapshot()
            enriched = [
                {**loc, "bar": round(float(loc["time_beats"]) / 4.0 + 1.0, 3)}
                for loc in p["locators"]
            ]
            if p.get("clear_existing"):
                self.state["locators"] = enriched
            else:
                self.state["locators"] = list(self.state["locators"]) + enriched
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
            act = str(p.get("action", "play")).lower()
            if act == "prepare":
                self.state["is_playing"] = False
                self.state["back_to_arranger"] = False
                return {
                    "action": "prepare",
                    "is_playing": False,
                    "mode": p.get("mode", "arrangement"),
                    "current_beat": float(p.get("start_beat", 0.0)),
                    "back_to_arranger": False,
                }
            self.state["is_playing"] = act != "stop"
            if p.get("mode") == "arrangement":
                self.state["back_to_arranger"] = False
            return {
                "action": act,
                "is_playing": self.state["is_playing"],
                "mode": p.get("mode"),
                "current_beat": float(p.get("start_beat", 0.0)),
                "loop": bool(p.get("loop", False)),
                "back_to_arranger": self.state["back_to_arranger"],
            }
        raise ValueError(f"Unhandled mock command {cmd}")

    def _add_device(
        self, track: dict[str, Any], uri: str, rename_to: str | None, *, position: int | str = "end"
    ) -> list[dict[str, Any]]:
        cls_map = {
            "uri:inst:wavetable": "InstrumentVector",
            "uri:fx:eq8": "Eq8",
            "uri:fx:comp": "Compressor2",
            "uri:fx:sat": "Saturator",
            "uri:fx:util": "StereoGain",
            "uri:fx:autopan": "AutoPan",
            "uri:fx:glue": "GlueCompressor",
            "uri:fx:lim": "Limiter",
            "uri:fx:ott": "MultibandDynamics",
            "uri:fx:mbd": "MultibandDynamics",
            "uri:fx:roar": "Roar",
        }
        name = rename_to or next((b["name"] for b in self.browser_items if b["uri"] == uri), uri)
        dev = {"index": len(track["devices"]), "name": name, "class_name": cls_map.get(uri, "InstrumentDevice")}
        if str(position) == "end":
            track["devices"].append(dev)
        else:
            pos = 0 if str(position) == "start" else int(position)
            pos = max(0, min(pos, len(track["devices"])))
            track["devices"].insert(pos, dev)
        for i, d in enumerate(track["devices"]):
            d["index"] = i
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
async def test_full_31_tools_and_6_prompts_end_to_end(tmp_path, monkeypatch):
    mock_srv = MockLiveServer()
    mock_srv.start()
    cfg = RuntimeConfig(host="127.0.0.1", port=mock_srv.port, default_timeout_sec=5.0, data_dir=tmp_path)
    client = AbletonClient(cfg)
    mcp, _ctx = create_mcp_server(config=cfg, client=client)

    try:
        tools = await mcp.list_tools()
        prompts = await mcp.list_prompts()
        assert len(tools) == 39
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
        assert sync["ok"] is True and sync["synced_items"] == 15
        srch = await call("search_browser", {"query": "电钢"})
        assert srch["ok"] is True and srch["count"] >= 1
        srch_ott = await call("search_browser", {"query": "多段压缩"})
        assert srch_ott["ok"] is True and srch_ott["count"] >= 1

        # 3. Create Drums + Chords + Audio tracks
        t_drums = await call("create_track", {"track_type": "midi", "name": "Drums", "device_uri_or_query": "Dusty Boom Bap Kit"})
        assert t_drums["ok"] is True and t_drums["index"] == 0
        pads = await call("get_drum_pads", {"track_ref": "Drums"})
        assert pads["ok"] is True and pads["pads"][0]["note"] == 36

        t_keys = await call("create_track", {"track_type": "midi", "name": "Chords"})
        assert t_keys["ok"] is True
        # Simulate cold Live browser_uri_cache miss -> automatic category warmup retry
        mock_srv.cold_uris.add("uri:sounds:rhodes")
        ld = await call("load_device", {"track_ref": "Chords", "uri_or_query": "Warm Rhodes Electric"})
        assert ld["ok"] is True and len(ld["added_devices"]) == 1
        assert (await call("set_device_params", {"track_ref": "Chords", "device_ref": 0, "params": {"Tone": 0.6}, "normalized": True}))["ok"] is True

        t_audio = await call("create_track", {"track_type": "audio", "name": "Vinyl"})
        assert t_audio["ok"] is True
        vinyl_wav = tmp_path / "vinyl.wav"
        _write_test_wav(vinyl_wav)
        assert (await call("import_audio_clip", {"track_ref": "Vinyl", "file_path": str(vinyl_wav)}))["ok"] is True
        missing_aud = await call("import_audio_clip", {"track_ref": "Vinyl", "file_path": str(tmp_path / "missing.wav")})
        assert missing_aud["ok"] is False and missing_aud["error"]["code"] == "ERR_INVALID_PARAM"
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

        # 4b. v0.2 generate_pattern_clip (auto drum pad lookup + mode="add" + supersaw + snare roll)
        drum_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Drums",
                "pattern_type": "halftime_drums",
                "params": {"style": "chillstep"},
                "length_bars": 4.0,
                "humanize": "chillstep_lush",
            },
        )
        assert drum_pat["ok"] is True and drum_pat["drum_map_source"] == "drum_rack"
        hat_add = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Drums",
                "pattern_type": "trap_hats",
                "mode": "append",
                "params": {"roll_density": 0.5},
                "length_bars": 4.0,
            },
        )
        assert hat_add["ok"] is True
        rd_drums = await call("read_clip_notes", {"track_ref": "Drums"})
        assert rd_drums["note_count"] == drum_pat["notes_written"] + hat_add["notes_written"]

        saw_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Chords",
                "pattern_type": "supersaw_chords",
                "params": {"rhythm": "future_bass_stabs"},
                "length_bars": 4.0,
                "clip_target": {"view": "session", "slot_index": 1},
                "scale_lock": "snap",
                "humanize": "halftime_heavy",
            },
        )
        assert saw_pat["ok"] is True and saw_pat["notes_written"] > 0

        roll_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Drums",
                "pattern_type": "buildup_snare_roll",
                "clip_target": {"view": "session", "slot_index": 2},
                "length_bars": 2.0,
                "params": {"pre_drop_gap_beats": 0.5},
            },
        )
        assert roll_pat["ok"] is True and roll_pat["notes_written"] > 10

        # 4c. P1 creative engines: bassline (kick-locked + chord-aware), motif, boombap, and A/B/C sketches
        t_bass = await call("create_track", {"track_type": "midi", "name": "Bass"})
        assert t_bass["ok"] is True
        bass_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Bass",
                "pattern_type": "bassline",
                "length_bars": 4.0,
                "drum_track_ref": "Drums",
                "chord_track_ref": "Chords",
                "params": {"pocket": "lock_kick"},
            },
        )
        assert bass_pat["ok"] is True and bass_pat["notes_written"] > 0
        assert bass_pat["pattern_metadata"]["kick_locked_count"] > 0

        t_motif = await call("create_track", {"track_type": "midi", "name": "Motif"})
        assert t_motif["ok"] is True
        motif_pat = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Motif",
                "pattern_type": "motif",
                "length_bars": 4.0,
                "chord_track_ref": "Chords",
            },
        )
        assert motif_pat["ok"] is True and motif_pat["notes_written"] > 0

        sketches = await call(
            "create_sketch_variations",
            {
                "genre": "chillstep",
                "bars": 8.0,
                "count": 3,
                "start_slot": 4,
                "apply_song_settings": False,
            },
        )
        assert sketches["ok"] is True and len(sketches["sketches"]) == 3
        assert sketches["sketches"][0]["chords"] != sketches["sketches"][1]["chords"]
        assert sketches["sketches"][0]["seed_used"] != sketches["sketches"][2]["seed_used"]
        assert sketches["constraint_card"] is not None

        # 4d. P3 musical context snapshot + project memory
        mctx = await call("get_musical_context", {})
        assert mctx["ok"] is True and len(mctx["tracks"]) >= 4
        chords_track_ctx = next(t for t in mctx["tracks"] if t["name"] == "Chords")
        assert any(c.get("role") == "chords" and c.get("detected_chords") for c in chords_track_ctx["session_clips"])

        pm_init = await call(
            "project_memory",
            {"action": "init_project", "project_name": "TestSong", "data": {"genre": "chillstep", "workflow_mode": "fast"}},
        )
        assert pm_init["ok"] is True and pm_init["effective_workflow_mode"] == "fast"
        pm_dec = await call(
            "project_memory",
            {"action": "record_decision", "project_name": "TestSong", "data": {"kind": "accepted", "summary": "Keep Sketch A"}},
        )
        assert pm_dec["ok"] is True and len(pm_dec["project"]["accepted_decisions"]) == 1

        # 5. Automation (points + v0.2 wobble template), locators, batch_arrange & revision mismatch guard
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

        wobble_auto = await call(
            "write_clip_automation",
            {
                "track_ref": "Chords",
                "device_ref": 0,
                "param_name": "Tone",
                "slot_index": 1,
                "template": "wobble",
                "length_bars": 4.0,
                "template_params": {
                    "waveform": "sine",
                    "rate_sequence": [{"bars": 2, "rate": "1/2"}, {"bars": 2, "rate": "1/4"}],
                },
            },
        )
        assert wobble_auto["ok"] is True and wobble_auto["template"] == "wobble" and wobble_auto["steps_inserted"] > 16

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

        # 6. Mixer + dual-track semantic chains + new v0.2.1 tools (get_device_params, move/delete device, rename_track, duplicate_clip, edit_clip_notes, riser auto_sweep, pump_duck active_slots)
        mx = await call("set_mixer", {"updates": [{"track_ref": "Chords", "volume_db": -9.0, "pan": 0.1}]})
        assert mx["ok"] is True
        cs = await call("apply_semantic_chain", {"track_ref": "Chords", "chain_type": "channel_strip", "controls": {"low_cut_hz": 160, "warmth": 40}})
        assert cs["ok"] is True and cs["mode"] == "native_chain_fallback"
        ott = await call("apply_semantic_chain", {"track_ref": "Chords", "chain_type": "ott_polish", "controls": {"amount": 35, "time": "slow", "low_cut_hz": 160, "output_db": -2.0}})
        assert ott["ok"] is True and ott["mode"] == "native_chain_fallback"
        assert ott["device_indices"]["[AI:OTT] EQ Eight"] != cs["device_indices"]["[AI:CS] EQ Eight"]

        # Load Roar at exact position 1, inspect deep params, reorder, and delete cleanly
        ld_roar = await call("load_device", {"track_ref": "Chords", "uri_or_query": "Roar", "position": 1})
        assert ld_roar["ok"] is True and ld_roar["added_devices"][0]["index"] == 1
        dp = await call("get_device_params", {"track_ref": "Chords", "device_ref": 0, "query": "flt freq"})
        assert dp["ok"] is True and dp["parameters"][0]["name"] == "Flt 1 Freq"
        sc_snd = await call("sculpt_sound", {"track_ref": "Chords", "device_ref": 0, "controls": {"brightness": 72}})
        assert sc_snd["ok"] is True and sc_snd["matched"][0]["param"] == "Flt 1 Freq"
        mv_roar = await call("move_device", {"track_ref": "Chords", "device_ref": "Roar", "target_position": 2})
        assert mv_roar["ok"] is True and mv_roar["new_index"] == 2
        del_roar = await call("delete_device", {"track_ref": "Chords", "device_ref": "Roar"})
        assert del_roar["ok"] is True and del_roar["deleted_device_name"] == "Roar"

        # pump_duck with active_slots auto-writes bypass envelope on slot 1 and active on slot 0
        pd = await call(
            "apply_semantic_chain",
            {
                "track_ref": "Chords",
                "chain_type": "pump_duck",
                "controls": {"duck_amount": 60, "rate": "1/2", "shape": "sharp", "active_slots": [0]},
            },
        )
        assert pd["ok"] is True and pd["clip_automation_applied"]["active_slots"] == [0]
        assert 1 in pd["clip_automation_applied"]["bypass_slots"]

        # rename_track + duplicate_clip + edit_clip_notes (transpose & trim_end) + riser auto_sweep
        t_layer = await call("create_track", {"track_type": "midi", "name": "1-MIDI", "device_uri_or_query": "Wavetable"})
        assert t_layer["ok"] is True
        rn = await call("rename_track", {"track_ref": "1-MIDI", "name": "Chords High"})
        assert rn["ok"] is True and rn["name"] == "Chords High"
        dup = await call(
            "duplicate_clip",
            {
                "source_track_ref": "Chords",
                "source_slot_index": 0,
                "target_track_ref": "Chords High",
                "target_slot_index": 0,
                "name": "Fm9 High",
            },
        )
        assert dup["ok"] is True and dup["clip_name"] == "Fm9 High"
        tp = await call("edit_clip_notes", {"track_ref": "Chords High", "action": "transpose", "semitones": 12})
        assert tp["ok"] is True and tp["modified_count"] == 3
        trm = await call("edit_clip_notes", {"track_ref": "Chords High", "action": "trim_end", "pre_drop_gap_beats": 1.0})
        assert trm["ok"] is True

        riser_res = await call(
            "generate_pattern_clip",
            {
                "track_ref": "Chords High",
                "pattern_type": "riser",
                "clip_target": {"view": "session", "slot_index": 2},
                "length_bars": 4.0,
                "params": {"pre_drop_gap_beats": 1.0, "pitch_semitones": 12},
            },
        )
        assert riser_res["ok"] is True
        auto_params = {a["param"] for a in riser_res.get("applied_automations", [])}
        assert {"Osc 1 Transp", "Flt 1 Freq", "volume"}.issubset(auto_params)

        mc = await call("apply_semantic_chain", {"track_ref": "master", "chain_type": "master_chain", "controls": {"glue": 30, "loudness": 40, "ceiling_db": -1.0}})
        assert mc["ok"] is True and mc["mode"] == "native_chain_fallback"

        # 6b. P2 semantic chains: true sidechain_duck, space_send, bus_glue
        sc_res = await call(
            "apply_semantic_chain",
            {"track_ref": "Chords", "chain_type": "sidechain_duck", "controls": {"source_track": "Drums", "duck_amount": 55}},
        )
        assert sc_res["ok"] is True and sc_res["mode"] == "true_sidechain"
        sp_res = await call(
            "apply_semantic_chain",
            {"track_ref": "return:0", "chain_type": "space_send", "controls": {"decay_sec": 2.5, "source_sends": {"Chords": -12.0}}},
        )
        assert sp_res["ok"] is True and "[AI:SP] Space FX" in sp_res["device_indices"]
        t_bus = await call("create_track", {"track_type": "audio", "name": "Drum Bus"})
        assert t_bus["ok"] is True
        bg_res = await call(
            "apply_semantic_chain",
            {"track_ref": "Drum Bus", "chain_type": "bus_glue", "controls": {"glue": 35, "source_tracks": ["Drums"]}},
        )
        assert bg_res["ok"] is True and bg_res["routed_source_tracks"] == ["Drums"]

        # 7. Playback & mocked WASAPI loopback listen_and_analyze (with verified pre-capture seek)
        ps = await call("play_section", {"mode": "arrangement", "start_bar": 1, "end_bar": 5, "loop": True})
        assert ps["ok"] is True and ps["loop"] is True and ps["back_to_arranger"] is False

        def _fake_record(*, duration_sec, output_path, audio_device=None, on_stream_ready=None):
            if callable(on_stream_ready):
                on_stream_ready()
            _write_test_wav(output_path)
            return {"wav_path": str(output_path), "device_name": "Mock WASAPI Loopback", "recorded_sec": 2.0}

        monkeypatch.setattr("ableton_agent.mcp_server.tools_audio.record_loopback_wav", _fake_record)
        listen = await call("listen_and_analyze", {"mode": "arrangement", "start_bar": 5, "bars": 2, "genre": "lofi_hiphop"})
        assert listen["ok"] is True
        assert listen["playback"]["current_beat"] == pytest.approx(16.0)
        assert listen["playback"]["back_to_arranger"] is False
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
            {"mode": "session", "bars": 2, "genre": "chillstep", "solo_tracks": ["Drums"]},
        )
        assert listen_solo["ok"] is True
        assert listen_solo["analysis"]["genre_key"] == "chillstep"
        assert listen_solo["solo_tracks"] == ["Drums"]
        assert ("Drums", True) in solo_seen[0] and ("Chords", False) in solo_seen[0]
        # Original un-soloed state restored cleanly
        assert all(t["solo"] is False for t in mock_srv.state["tracks"])

        # Unknown solo_tracks name must error cleanly rather than recording full mix silently
        bad_solo = await call(
            "listen_and_analyze",
            {"mode": "session", "bars": 2, "genre": "chillstep", "solo_tracks": ["NoSuchTrack"]},
        )
        assert bad_solo["ok"] is False and bad_solo["error"]["code"] == "ERR_INVALID_PARAM"

        # Return track soloing works and restores cleanly
        ret_solo = await call(
            "listen_and_analyze",
            {"mode": "session", "bars": 2, "genre": "chillstep", "solo_tracks": ["return:A"]},
        )
        assert ret_solo["ok"] is True
        assert all(r["solo"] is False for r in mock_srv.state["return_tracks"])

        # 7b. P2 advanced audio tools: diagnose_stems, compare_to_reference, calibrate_master_loudness
        stems_diag = await call(
            "diagnose_stems",
            {"tracks": ["Drums", "Bass"], "mode": "session", "bars": 2, "genre": "chillstep"},
        )
        assert stems_diag["ok"] is True and stems_diag["stem_count"] == 2
        assert all(t["solo"] is False for t in mock_srv.state["tracks"])

        ref_wav = tmp_path / "ref_track.wav"
        _write_test_wav(ref_wav)
        ref_cmp = await call(
            "compare_to_reference",
            {"reference_wav": str(ref_wav), "mode": "session", "bars": 2, "genre": "lofi_hiphop"},
        )
        assert ref_cmp["ok"] is True and "deltas" in ref_cmp

        cal_res = await call(
            "calibrate_master_loudness",
            {"genre": "lofi_hiphop", "mode": "session", "bars": 2, "max_iterations": 2},
        )
        assert cal_res["ok"] is True and len(cal_res["iterations"]) >= 1

        # 7c. P4 arrangement energy arc verification
        arc_res = await call("analyze_arrangement_energy", {"bars_per_section": 2.0})
        assert arc_res["ok"] is True and arc_res["section_count"] >= 2

        # write_clip_automation(template=...) auto-detects clip length when length_bars is omitted
        w8 = await call(
            "write_midi_clip",
            {
                "track_ref": "Chords",
                "clip_target": {"view": "session", "slot_index": 3},
                "length_bars": 8.0,
                "notes": [{"pitch": "F3", "bar": 1, "beat": 1, "duration_beats": 4.0}],
            },
        )
        assert w8["ok"] is True
        auto_auto_len = await call(
            "write_clip_automation",
            {
                "track_ref": "Chords",
                "device_ref": 0,
                "param_name": "Tone",
                "slot_index": 3,
                "template": "filter_sweep",
            },
        )
        assert auto_auto_len["ok"] is True and auto_auto_len["steps_inserted"] == 128

        # 8. Verify all 10 genre playbooks bundle cleanly via install_antigravity_plugin
        plugin_dest = install_antigravity_plugin(target_dir=tmp_path / "ableton-producer")
        genres_dir = plugin_dest / "skills" / "ableton-producer" / "references" / "genres"
        expected_playbooks = {
            "ambient.md",
            "chillstep.md",
            "deep-house.md",
            "dubstep.md",
            "future-bass.md",
            "liquid-dnb.md",
            "lofi-hiphop.md",
            "melodic-techno.md",
            "synthwave.md",
            "uk-garage.md",
        }
        assert expected_playbooks == {p.name for p in genres_dir.glob("*.md")}
        agents_dir = plugin_dest / "agents"
        assert {"ar-critic.md", "sound-designer.md", "mix-engineer.md"} == {
            p.name for p in agents_dir.glob("*.md")
        }
    finally:
        client.close()
        mock_srv.stop()
