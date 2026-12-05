"""Unit tests for P3: user-editable genre YAML registry, doc sync, project memory, musical context, and guard.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from ableton_agent.audio.analyzer import resolve_genre_target
from ableton_agent.cli import main as cli_main
from ableton_agent.genres.docs_gen import sync_genre_docs
from ableton_agent.genres.registry import (
    load_genre_registry,
    reload_genre_registry,
    render_custom_genre_template,
)
from ableton_agent.memory.store import ProjectMemoryStore
from ableton_agent.music.harmony import generate_chord_progression

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD_SCRIPT = REPO_ROOT / "plugins" / "ableton-producer" / "hooks" / "guard.py"
REMOTE_HANDLERS_PARENT = REPO_ROOT / "remote_script"
if str(REMOTE_HANDLERS_PARENT) not in sys.path:
    sys.path.insert(0, str(REMOTE_HANDLERS_PARENT))

from AbletonAgent.handlers.song import handle_get_musical_context  # noqa: E402


def test_genre_docs_in_sync_with_yaml():
    in_sync, drifted = sync_genre_docs(REPO_ROOT, check_only=True)
    assert in_sync is True, f"Genre docs drifted from YAML: {drifted}. Run `uv run ableton-agent sync-docs`."


def test_user_editable_yaml_partial_override_and_custom_genre(tmp_path, monkeypatch):
    user_genres = tmp_path / "user_genres"
    user_genres.mkdir()

    # 1. Partial override of built-in lofi_hiphop (only override bpm_sweet_spot & lufs_min!)
    (user_genres / "lofi_hiphop.yaml").write_text(
        "bpm_sweet_spot: 86\nacoustic_targets:\n  lufs_min: -14.0\n",
        encoding="utf-8",
    )

    # 2. Brand-new user-created genre `hyperpop.yaml`
    (user_genres / "hyperpop.yaml").write_text(
        render_custom_genre_template("hyperpop", display_name="Hyperpop Glitch"),
        encoding="utf-8",
    )

    monkeypatch.setenv("ABLETON_GENRES_DIR", str(user_genres))
    reg = reload_genre_registry()

    # Partial override merged cleanly while preserving built-in progressions & lufs_max
    lofi = reg.get("lofi_hiphop")
    assert lofi.bpm_sweet_spot == 86
    assert lofi.acoustic_targets.lufs_min == -14.0
    assert lofi.acoustic_targets.lufs_max == -10.5
    assert len(lofi.progressions) >= 4
    assert lofi.source_layer == "user"

    # Brand-new custom genre works end-to-end across analyzer & harmony engine!
    gkey, target = resolve_genre_target("hyperpop")
    assert gkey == "hyperpop"
    assert target.name == "Hyperpop Glitch"
    prog = generate_chord_progression(root_note="C", scale_name="Minor", bars=4, genre="hyperpop")
    assert prog["genre_key"] == "hyperpop"
    assert len(prog["chords"]) == 4

    # CLI scaffold & copy work cleanly into custom directory
    rc_scaf = cli_main(["genres", "scaffold", "afrobeats", "--dir", str(user_genres)])
    assert rc_scaf == 0
    assert (user_genres / "afrobeats.yaml").is_file()
    rc_copy = cli_main(["genres", "copy", "chillstep", "--dir", str(user_genres)])
    assert rc_copy == 0
    assert (user_genres / "chillstep.yaml").is_file()

    # Clean reload restores default registry when env var cleared
    monkeypatch.delenv("ABLETON_GENRES_DIR", raising=False)
    reg_builtin = load_genre_registry(include_user_dirs=False)
    assert "hyperpop" not in reg_builtin.genres


def test_project_memory_store_persistence_and_taste_profile(tmp_path):
    store = ProjectMemoryStore(data_dir=tmp_path / "proj_data", shared_dir=tmp_path / "shared")

    taste = store.get_taste()
    assert taste["default_workflow_mode"] == "guided"

    updated_taste = store.update_taste(
        {
            "default_workflow_mode": "fast",
            "add_preferred_instrument": "Warm Rhodes",
            "add_disliked_trait": "harsh 8k hi-hats",
            "mix_preferences": {"target_headroom_db": -6.0},
        }
    )
    assert updated_taste["default_workflow_mode"] == "fast"
    assert "Warm Rhodes" in updated_taste["preferred_instruments"]
    assert "harsh 8k hi-hats" in updated_taste["disliked_traits"]

    proj = store.update_project(
        {
            "genre": "chillstep",
            "bpm": 140.0,
            "signature_sound": "glassy reversed kalimba",
            "workflow_mode": "jam",
            "project_seed": 98765,
        },
        project_name="Midnight Rain",
    )
    assert proj["genre"] == "chillstep"
    assert proj["workflow_mode"] == "jam"

    proj = store.record_decision(
        kind="accepted",
        summary="Keep Sketch A drums + Sketch C chords",
        reason="Lush drop-2 voicings sit cleaner",
        project_name="Midnight Rain",
    )
    assert len(proj["accepted_decisions"]) == 1

    reloaded = store.get_project("Midnight Rain")
    assert reloaded["signature_sound"] == "glassy reversed kalimba"
    assert reloaded["project_seed"] == 98765


def test_remote_handler_get_musical_context():
    note_objs = [
        SimpleNamespace(pitch=53, start_time=0.0, duration=4.0, velocity=85.0),
        SimpleNamespace(pitch=56, start_time=0.0, duration=4.0, velocity=82.0),
        SimpleNamespace(pitch=60, start_time=0.0, duration=4.0, velocity=80.0),
    ]
    clip = SimpleNamespace(
        name="Fm Loop",
        length=4.0,
        is_midi_clip=True,
        get_notes_extended=lambda *a: note_objs,
    )
    slot = SimpleNamespace(has_clip=True, clip=clip)
    vol_param = SimpleNamespace(value=0.85, str_for_value=lambda v: "0.0 dB")
    pan_param = SimpleNamespace(value=0.0)
    track = SimpleNamespace(
        name="Chords",
        has_midi_input=True,
        has_audio_input=False,
        is_foldable=False,
        mute=False,
        solo=False,
        can_be_armed=True,
        arm=False,
        mixer_device=SimpleNamespace(volume=vol_param, panning=pan_param),
        devices=[SimpleNamespace(name="Drift", can_have_drum_pads=False)],
        clip_slots=[slot],
        arrangement_clips=[],
    )
    song = SimpleNamespace(
        tempo=140.0,
        signature_numerator=4,
        signature_denominator=4,
        root_note=5,
        scale_name="Minor",
        scale_mode=True,
        scenes=[SimpleNamespace(name="Sketch A")],
        cue_points=[],
        tracks=[track],
        return_tracks=[],
        master_track=SimpleNamespace(name="Master", devices=[]),
    )
    ctx = SimpleNamespace(
        get_song=lambda: song,
        state_revision=4,
        volume_mapper=SimpleNamespace(value_to_db=lambda _p, _v: 0.0),
    )
    res = handle_get_musical_context(ctx, {})
    assert res["tempo"] == 140.0
    assert res["scenes"][0]["name"] == "Sketch A"
    assert len(res["tracks"]) == 1
    assert len(res["tracks"][0]["session_clips"][0]["notes"]) == 3


def test_hardened_guard_hook_master_device_and_post_arrange_bpm(tmp_path):
    guard_state = tmp_path / "guard_state.json"

    def _run_guard(payload: dict, *, arr_clips: int) -> dict:
        guard_state.write_text(json.dumps({"arrangement_clip_count": arr_clips}), encoding="utf-8")
        env = dict(os.environ)
        env["ABLETON_GUARD_STATE_PATH"] = str(guard_state)
        proc = subprocess.run(
            [sys.executable, str(GUARD_SCRIPT)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
            env=env,
        )
        return json.loads(proc.stdout.strip())

    # 1. Deleting a device on Master -> ask; deleting on normal track -> allow
    r_master = _run_guard(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ToolName": "delete_device", "Arguments": {"track_ref": "master", "device_ref": "Limiter"}}}},
        arr_clips=0,
    )
    assert r_master["decision"] == "ask"

    r_regular = _run_guard(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ToolName": "delete_device", "Arguments": {"track_ref": "Chords", "device_ref": "Roar"}}}},
        arr_clips=0,
    )
    assert r_regular["decision"] == "allow"

    # 2. set_song_settings(bpm=...) when arrangement_clip_count == 0 -> allow (Step 1 friction-free!)
    r_step1 = _run_guard(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ToolName": "set_song_settings", "Arguments": {"bpm": 140}}}},
        arr_clips=0,
    )
    assert r_step1["decision"] == "allow"

    # 3. set_song_settings(bpm=...) when arrangement_clip_count > 0 -> ask!
    r_post_arr = _run_guard(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ToolName": "set_song_settings", "Arguments": {"bpm": 128}}}},
        arr_clips=6,
    )
    assert r_post_arr["decision"] == "ask"
