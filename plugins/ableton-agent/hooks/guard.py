"""Antigravity PreToolUse safety guard for destructive Ableton Live operations."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def _extract_inner_args(args: dict[str, Any]) -> dict[str, Any]:
    """Unwrap nested MCP tool arguments (e.g. Antigravity call_mcp_tool's Arguments dict or JSON string)."""
    for key in ("Arguments", "arguments", "tool_args", "toolArgs", "params"):
        nested = args.get(key)
        if isinstance(nested, dict):
            return nested
        if isinstance(nested, str) and nested.strip().startswith("{"):
            try:
                parsed = json.loads(nested)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    return args


def _has_existing_arrangement() -> bool:
    """Read local zero-network guard_state.json written by MCP overview/arrange calls."""
    candidates: list[Path] = []
    explicit = os.environ.get("ABLETON_GUARD_STATE_PATH")
    if explicit:
        candidates.append(Path(explicit).expanduser())
    for env_key in ("ABLETON_DATA_DIR", "PLUGIN_DATA"):
        val = os.environ.get(env_key)
        if val:
            candidates.append(Path(val).expanduser() / "guard_state.json")
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "ableton-agent" / "guard_state.json")
    else:
        candidates.append(Path.home() / ".local" / "share" / "ableton-agent" / "guard_state.json")

    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and int(data.get("arrangement_clip_count", 0)) > 0:
                return True
            if isinstance(data, dict) and "arrangement_clip_count" in data:
                return False
        except Exception:
            continue
    return False


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off", ""):
            return False
    return bool(value)


def evaluate_hook(payload: dict[str, Any]) -> dict[str, Any]:
    """Prompt for confirmation before destructive track, arrangement, Master device, or post-arrange tempo edits."""
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    raw_args = tool_call.get("args")
    args = raw_args if isinstance(raw_args, dict) else {}

    inner_name = str(
        args.get("ToolName")
        or args.get("toolName")
        or args.get("tool_name")
        or args.get("name")
        or ""
    ).lower()
    effective_name = f"{tool_name} {inner_name}"
    eff_args = _extract_inner_args(args)

    if "delete_track" in effective_name:
        track_ref = eff_args.get("track_ref", args.get("track_ref", "unknown"))
        return {
            "decision": "ask",
            "reason": (
                f"Ableton Live 安全护栏：即将删除轨道 ({track_ref})。"
                "确认后执行（若误删可立即调用 undo 恢复）。"
            ),
        }

    if "delete_device" in effective_name:
        track_ref = str(eff_args.get("track_ref", args.get("track_ref", ""))).strip().lower()
        if track_ref in ("master", "main", "-1"):
            dev_ref = eff_args.get("device_ref", args.get("device_ref", "unknown"))
            return {
                "decision": "ask",
                "reason": (
                    f"Ableton Live 安全护栏：即将删除 Master 母带总线上的设备 ({dev_ref})，"
                    "可能导致真峰值失控或失真。请确认继续。"
                ),
            }

    overwrite_flag = eff_args.get("overwrite")
    if overwrite_flag is None:
        overwrite_flag = args.get("overwrite", False)
    if "batch_arrange" in effective_name and _parse_bool(overwrite_flag, False):
        return {
            "decision": "ask",
            "reason": (
                "Ableton Live 安全护栏：batch_arrange 开启了 overwrite=True，"
                "将清除并覆盖目标小节范围内的现有 Arrangement 片段。请确认继续。"
            ),
        }

    if "set_song_settings" in effective_name:
        touches_timing = any(
            eff_args.get(k) is not None or args.get(k) is not None
            for k in ("bpm", "signature_numerator", "signature_denominator")
        )
        if touches_timing and _has_existing_arrangement():
            return {
                "decision": "ask",
                "reason": (
                    "Ableton Live 安全护栏：当前工程已存在 Arrangement 编排片段，"
                    "修改 BPM 或拍号会影响时间线对齐与音频拉伸。请确认继续。"
                ),
            }

    return {"decision": "allow"}


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        sys.stdout.write('{"decision":"allow"}\n')
        return 0
    try:
        payload = json.loads(raw)
        result = evaluate_hook(payload if isinstance(payload, dict) else {})
    except Exception:
        result = {"decision": "allow"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
