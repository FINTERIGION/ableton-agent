"""Antigravity PreToolUse safety guard for destructive Ableton Live operations."""

from __future__ import annotations

import json
import sys
from typing import Any


def evaluate_hook(payload: dict[str, Any]) -> dict[str, Any]:
    """Prompt for confirmation before deleting tracks or overwriting an existing Arrangement."""
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") or {}

    # Support nested MCP tool wrappers where inner tool name sits inside args
    inner_name = str(
        args.get("tool_name")
        or args.get("toolName")
        or args.get("name")
        or ""
    ).lower()
    effective_name = f"{tool_name} {inner_name}"

    if "delete_track" in effective_name:
        track_ref = args.get("track_ref", "unknown")
        return {
            "decision": "ask",
            "reason": (
                f"Ableton Live 安全护栏：即将删除轨道 ({track_ref})。"
                "确认后执行（若误删可立即调用 undo 恢复）。"
            ),
        }

    if "batch_arrange" in effective_name and bool(args.get("overwrite", False)):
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
