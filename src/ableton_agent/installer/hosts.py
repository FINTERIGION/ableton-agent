"""Install Antigravity plugin globally and generate MCP configs for Codex / Claude Desktop / Claude Code."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from ableton_agent import MCP_SERVER_NAME, PLUGIN_NAME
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


def _clear_directory_contents(directory: Path) -> None:
    """Delete files/subdirs inside a directory without failing if Windows holds a watch handle on the root."""
    for child in list(directory.iterdir()):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass


def install_antigravity_plugin(target_dir: Path | None = None) -> Path:
    """Install ableton-agent plugin into ~/.gemini/config/plugins/ableton-agent/ with resolved Python paths."""
    source = locate_plugin_source()
    dest = target_dir or antigravity_global_plugin_dir()
    dest.parent.mkdir(parents=True, exist_ok=True)

    if target_dir is None:
        # Clean up legacy pre-rename plugin directory so Antigravity does not load duplicate plugins
        legacy_dir = dest.parent / "ableton-producer"
        if legacy_dir.exists() and legacy_dir != dest:
            _clear_directory_contents(legacy_dir)
            try:
                legacy_dir.rmdir()
            except OSError:
                pass

    if dest.exists():
        # Clear stale files inside dest without deleting dest root itself (Windows IDE may hold a handle on dest)
        _clear_directory_contents(dest)

    shutil.copytree(
        source,
        dest,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    py_exe = _python_exe_str()

    # Stamp installed mcp_config.json with direct venv python.exe for fast, cwd-independent startup
    mcp_cfg = {
        "mcpServers": {
            MCP_SERVER_NAME: {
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


_STAMPED_PLUGIN_FILES = frozenset({"mcp_config.json", "hooks.json"})


def _plugin_digest(directory: Path) -> dict[str, str]:
    digests: dict[str, str] = {}
    if not directory.is_dir():
        return digests
    for p in sorted(directory.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.suffix == ".pyc":
            continue
        rel = p.relative_to(directory).as_posix()
        if rel in _STAMPED_PLUGIN_FILES:
            continue
        digests[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digests


def check_antigravity_plugin_sync(target_dir: Path | None = None) -> tuple[bool, str]:
    """Check whether the globally installed Antigravity plugin matches bundled source files."""
    dest = target_dir or antigravity_global_plugin_dir()
    if not (dest / "plugin.json").is_file():
        return False, "Not globally installed"
    source = locate_plugin_source()
    src_map = _plugin_digest(source)
    dst_map = _plugin_digest(dest)
    if src_map == dst_map:
        return True, f"Up to date at {dest} ({len(src_map)} files matched)"
    missing = set(src_map) - set(dst_map)
    extra = set(dst_map) - set(src_map)
    modified = [k for k in src_map if k in dst_map and src_map[k] != dst_map[k]]
    return (
        False,
        f"Out of sync at {dest} (missing={len(missing)}, modified={len(modified)}, extra={len(extra)}; "
        "run `ableton-agent install --antigravity`)",
    )


def remove_antigravity_plugin(target_dir: Path | None = None) -> bool:
    dest = target_dir or antigravity_global_plugin_dir()
    if dest.exists():
        _clear_directory_contents(dest)
        try:
            dest.rmdir()
        except OSError:
            pass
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
                MCP_SERVER_NAME: mcp_entry,
            }
        },
        "claude_code_cli": (
            f'claude mcp add {MCP_SERVER_NAME} -- "{py_exe}" -m ableton_agent.mcp_server.server'
        ),
        "codex_toml": (
            f"[mcp_servers.{MCP_SERVER_NAME}]\n"
            f'command = "{py_exe.replace(chr(92), chr(92) * 2)}"\n'
            'args = ["-m", "ableton_agent.mcp_server.server"]\n'
        ),
    }
