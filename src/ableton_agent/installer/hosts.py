"""Install Antigravity plugin globally and generate MCP configs for Codex / Claude Desktop / Claude Code."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

from ableton_agent import PLUGIN_NAME
from ableton_agent.config import find_repo_root


def locate_plugin_source() -> Path:
    repo_root = find_repo_root()
    if repo_root is not None:
        candidate = repo_root / "plugins" / PLUGIN_NAME
        if candidate.is_dir():
            return candidate
    bundled = Path(__file__).resolve().parent.parent / "_bundled" / "plugins" / PLUGIN_NAME
    if bundled.is_dir():
        return bundled
    raise FileNotFoundError(f"Could not locate plugin bundle '{PLUGIN_NAME}'.")


def antigravity_global_plugin_dir() -> Path:
    return Path.home() / ".gemini" / "config" / "plugins" / PLUGIN_NAME


def _python_exe_str() -> str:
    return str(Path(sys.executable).resolve())


def install_antigravity_plugin(target_dir: Path | None = None) -> Path:
    """Install ableton-producer plugin into ~/.gemini/config/plugins/ableton-producer/ with resolved Python paths."""
    source = locate_plugin_source()
    dest = target_dir or antigravity_global_plugin_dir()
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    py_exe = _python_exe_str()

    # Stamp installed mcp_config.json with direct venv python.exe for fast, cwd-independent startup
    mcp_cfg = {
        "mcpServers": {
            "ableton-producer-daw": {
                "command": py_exe,
                "args": ["-m", "ableton_agent.mcp_server.server"],
                "env": {
                    "ABLETON_DATA_DIR": "${PLUGIN_DATA}",
                },
            }
        }
    }
    (dest / "mcp_config.json").write_text(
        json.dumps(mcp_cfg, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # Stamp hooks.json to invoke the resolved Python interpreter so Windows cmd /c never misses PATH
    hooks_path = dest / "hooks.json"
    if hooks_path.is_file():
        hooks_data = json.loads(hooks_path.read_text(encoding="utf-8"))
        for hook_group in hooks_data.values():
            if not isinstance(hook_group, dict):
                continue
            for pre_entry in hook_group.get("PreToolUse", []):
                for handler in pre_entry.get("hooks", []):
                    if isinstance(handler, dict) and "guard.py" in str(handler.get("command", "")):
                        handler["command"] = f'"{py_exe}" hooks/guard.py'
        hooks_path.write_text(
            json.dumps(hooks_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return dest


def remove_antigravity_plugin(target_dir: Path | None = None) -> bool:
    dest = target_dir or antigravity_global_plugin_dir()
    if dest.exists():
        shutil.rmtree(dest)
        return True
    return False


def render_multi_host_configs() -> dict[str, Any]:
    """Generate ready-to-paste MCP server configs for Claude Desktop, Claude Code, and Codex."""
    py_exe = _python_exe_str()
    mcp_entry = {
        "command": py_exe,
        "args": ["-m", "ableton_agent.mcp_server.server"],
    }
    return {
        "claude_desktop_json": {
            "mcpServers": {
                "ableton-producer-daw": mcp_entry,
            }
        },
        "claude_code_cli": (
            f'claude mcp add ableton-producer-daw -- "{py_exe}" -m ableton_agent.mcp_server.server'
        ),
        "codex_toml": (
            "[mcp_servers.ableton_producer_daw]\n"
            f'command = "{py_exe.replace(chr(92), chr(92) * 2)}"\n'
            'args = ["-m", "ableton_agent.mcp_server.server"]\n'
        ),
    }
