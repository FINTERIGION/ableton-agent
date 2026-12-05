"""Unit tests for Windows Library.cfg parsing, Remote Script deployment, and PreToolUse Hook guard."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

from ableton_agent import MCP_SERVER_NAME, PLUGIN_NAME
from ableton_agent.config import RuntimeConfig, load_config
from ableton_agent.installer.ableton_paths import parse_user_library_from_cfg
from ableton_agent.installer.hosts import install_antigravity_plugin, render_multi_host_configs
from ableton_agent.installer.remote_script import check_remote_script_sync, deploy_remote_script
from ableton_agent.mcp_server.server import create_mcp_server

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD_SCRIPT = REPO_ROOT / "plugins" / PLUGIN_NAME / "hooks" / "guard.py"


def test_parse_library_cfg_xml(tmp_path):
    # Real Live 12.4.5 format: <LibraryProject><ProjectPath Value="..." />
    cfg_live12 = tmp_path / "Library12.cfg"
    cfg_live12.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<Ableton MajorVersion="5" Creator="Ableton Live 12.4.5">
  <ContentLibrary>
    <UserLibrary>
      <LibraryProject Id="1">
        <ProjectName Value="User Library" />
        <ProjectPath Value="D:/Ableton/User Library" />
      </LibraryProject>
    </UserLibrary>
  </ContentLibrary>
</Ableton>
""",
        encoding="utf-8",
    )
    assert parse_user_library_from_cfg(cfg_live12) == Path("D:/Ableton/User Library/User Library")

    # Alternative nested <Path Value="..." /> format
    cfg_alt = tmp_path / "LibraryAlt.cfg"
    cfg_alt.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<Ableton MajorVersion="5">
  <ContentLibrary>
    <UserLibrary>
      <ProjectPath>
        <Path Value="D:\\Audio\\Ableton User Library" />
      </ProjectPath>
    </UserLibrary>
  </ContentLibrary>
</Ableton>
""",
        encoding="utf-8",
    )
    assert parse_user_library_from_cfg(cfg_alt) == Path("D:\\Audio\\Ableton User Library")


def test_deploy_and_verify_remote_script(tmp_path):
    rs_root = tmp_path / "Remote Scripts"
    res = deploy_remote_script(rs_root)
    assert res.files_copied >= 10
    assert (res.target_dir / "__init__.py").is_file()
    synced, msg = check_remote_script_sync(res.target_dir)
    assert synced is True, msg

    # Mutate a file -> re-deploy creates a backup cleanly
    (res.target_dir / "__init__.py").write_text("# modified", encoding="utf-8")
    synced_after_edit, _ = check_remote_script_sync(res.target_dir)
    assert synced_after_edit is False
    res2 = deploy_remote_script(rs_root, backup_existing=True)
    assert res2.backup_dir is not None and res2.backup_dir.is_dir()


def test_install_antigravity_plugin_stamps_python_paths(tmp_path):
    dest = install_antigravity_plugin(target_dir=tmp_path / PLUGIN_NAME)
    assert (dest / "plugin.json").is_file()
    assert (dest / "rules" / "AGENTS.md").is_file()
    assert (dest / "skills" / PLUGIN_NAME / "SKILL.md").is_file()

    mcp_cfg = json.loads((dest / "mcp_config.json").read_text(encoding="utf-8"))
    srv = mcp_cfg["mcpServers"][MCP_SERVER_NAME]
    assert Path(srv["command"]).name.lower().startswith("python")
    assert srv["args"] == ["-m", "ableton_agent.mcp_server.server"]
    assert srv["env"]["ABLETON_DATA_DIR"] == "${PLUGIN_DATA}"


def test_mcp_tool_names_fit_antigravity_64_char_limit(tmp_path):
    """Ensure every registered MCP tool fits Antigravity's ^[a-zA-Z0-9_-]{1,64}$ full-name rule."""
    plugin_mcp_cfg = json.loads(
        (REPO_ROOT / "plugins" / PLUGIN_NAME / "mcp_config.json").read_text(encoding="utf-8")
    )
    assert list(plugin_mcp_cfg["mcpServers"].keys()) == [MCP_SERVER_NAME]

    multi = render_multi_host_configs()
    assert MCP_SERVER_NAME in multi["claude_desktop_json"]["mcpServers"]
    assert f"claude mcp add {MCP_SERVER_NAME} -- " in multi["claude_code_cli"]
    assert f"[mcp_servers.{MCP_SERVER_NAME}]" in multi["codex_toml"]

    cfg = RuntimeConfig(host="127.0.0.1", port=9877, default_timeout_sec=5.0, data_dir=tmp_path)
    mcp, _ = create_mcp_server(config=cfg)
    tools = asyncio.run(mcp.list_tools())
    tool_names = {t.name for t in tools}
    assert {"create_sketch_variations", "calibrate_master_loudness", "analyze_arrangement_energy"} <= tool_names

    pattern = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
    violations = []
    for name in sorted(tool_names):
        full_name = f"mcp_{PLUGIN_NAME}_{MCP_SERVER_NAME}_{name}"
        if not pattern.match(full_name):
            violations.append(f"{full_name} (len={len(full_name)})")
    assert not violations, f"Antigravity MCP tool names exceed 64-char/regex limit: {violations}"


def test_pre_tool_use_guard_hook_subprocess():
    def _run_guard(payload: dict) -> dict:
        proc = subprocess.run(
            [sys.executable, str(GUARD_SCRIPT)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(proc.stdout.strip())

    # Destructive delete_track -> ask
    r1 = _run_guard({"toolCall": {"name": f"{MCP_SERVER_NAME}__delete_track", "args": {"track_ref": 1}}})
    assert r1["decision"] == "ask"

    # batch_arrange with overwrite=True -> ask
    r2 = _run_guard({"toolCall": {"name": f"{MCP_SERVER_NAME}__batch_arrange", "args": {"overwrite": True}}})
    assert r2["decision"] == "ask"

    # batch_arrange with overwrite=False -> allow
    r3 = _run_guard({"toolCall": {"name": f"{MCP_SERVER_NAME}__batch_arrange", "args": {"overwrite": False}}})
    assert r3["decision"] == "allow"

    # Non-destructive write_midi_clip -> allow
    r4 = _run_guard({"toolCall": {"name": f"{MCP_SERVER_NAME}__write_midi_clip", "args": {"track_ref": 0}}})
    assert r4["decision"] == "allow"

    # Antigravity lazy MCP wrapper (call_mcp_tool with PascalCase ToolName & nested Arguments)
    r5 = _run_guard(
        {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": f"{PLUGIN_NAME}_{MCP_SERVER_NAME}",
                    "ToolName": "delete_track",
                    "Arguments": {"track_ref": "Bass"},
                },
            }
        }
    )
    assert r5["decision"] == "ask" and "Bass" in r5["reason"]

    r6 = _run_guard(
        {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": f"{PLUGIN_NAME}_{MCP_SERVER_NAME}",
                    "ToolName": "batch_arrange",
                    "Arguments": {"overwrite": True, "sections": []},
                },
            }
        }
    )
    assert r6["decision"] == "ask"

    r7 = _run_guard(
        {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ServerName": f"{PLUGIN_NAME}_{MCP_SERVER_NAME}",
                    "ToolName": "batch_arrange",
                    "Arguments": {"overwrite": False, "sections": []},
                },
            }
        }
    )
    assert r7["decision"] == "allow"

    # JSON-stringified Arguments wrapper
    r8 = _run_guard(
        {
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {
                    "ToolName": "batch_arrange",
                    "Arguments": json.dumps({"overwrite": True}),
                },
            }
        }
    )
    assert r8["decision"] == "ask"


def test_shared_browser_index_path_and_overrides(tmp_path, monkeypatch):
    local_app = tmp_path / "localappdata"
    plugin_data = tmp_path / "plugin_data"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setenv("PLUGIN_DATA", str(plugin_data))
    monkeypatch.setenv("ABLETON_DATA_DIR", str(plugin_data))
    monkeypatch.delenv("ABLETON_INDEX_PATH", raising=False)

    cfg = load_config()
    assert cfg.data_dir == plugin_data
    assert cfg.browser_index_path == local_app / "ableton-agent" / "browser_index.db"

    custom_idx = tmp_path / "custom" / "my_idx.db"
    monkeypatch.setenv("ABLETON_INDEX_PATH", str(custom_idx))
    cfg_override = load_config()
    assert cfg_override.browser_index_path == custom_idx

    isolated_dir = tmp_path / "iso"
    cfg_iso = RuntimeConfig(
        host="127.0.0.1",
        port=9877,
        default_timeout_sec=5.0,
        data_dir=isolated_dir,
    )
    assert cfg_iso.browser_index_path == isolated_dir / "browser_index.db"
