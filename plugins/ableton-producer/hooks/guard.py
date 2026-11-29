"""Antigravity PreToolUse safety guard for destructive Ableton Live operations."""

from __future__ import annotations

import json
import sys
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


def evaluate_hook(payload: dict[str, Any]) -> dict[str, Any]:
    """Prompt for confirmation before deleting tracks or overwriting an existing Arrangement."""
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    raw_args = tool_call.get("args")
    args = raw_args if isinstance(raw_args, dict) else {}

    # Support BOTH direct MCP tool names and nested wrapper calls (Antigravity call_mcp_tool uses PascalCase ToolName/Arguments)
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

    overwrite_flag = eff_args.get("overwrite")
    if overwrite_flag is None:
        overwrite_flag = args.get("overwrite", False)
    if "batch_arrange" in effective_name and bool(overwrite_flag):
        return {
            "decision": "ask",
            "reason": (
                "Ableton Live 安全护栏：batch_arrange 开启了 overwrite=True，"
                "将清除并覆盖目标小节范围内的现有 Arrangement 片段。请确认继续。"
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
        # Fail-open on malformed payloads so regular tools never break
        result = {"decision": "allow"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
