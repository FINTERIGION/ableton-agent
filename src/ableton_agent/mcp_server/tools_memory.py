"""MCP tool for cross-session project memory, workflow mode selection, and user taste profile."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool


def register_memory_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def project_memory(
        action: str = "get",
        project_name: str = "default",
        data: dict[str, Any] | None = None,
        workspace_file: str | None = None,
    ) -> str:
        """Read or update persistent project brief/decisions and cross-session user taste profile.
        action:
          - 'get': return project state, global taste_profile, effective workflow_mode ('guided'|'fast'|'jam'), and project_seed.
          - 'update_project' / 'init_project': update brief, genre, bpm, key, scale, signature_sound, workflow_mode, active_constraints.
          - 'record_decision': data={kind: 'accepted'|'rejected', summary: str, reason?: str}.
          - 'update_taste': update global preferences (default_workflow_mode, add_preferred_instrument, add_disliked_trait, mix_preferences).
          - 'reset_project': clear current project memory and rotate project_seed.
        """

        def _op():
            act = action.strip().lower()
            ws_path = Path(workspace_file).expanduser() if workspace_file else None
            payload = dict(data or {})

            if act == "get":
                proj = ctx.memory.get_project(project_name, workspace_file=ws_path)
                taste = ctx.memory.get_taste()
                if proj.get("project_seed") is not None:
                    ctx.project_seed = int(proj["project_seed"])
                eff_mode = proj.get("workflow_mode") or taste.get("default_workflow_mode") or "guided"
                return {
                    "action": "get",
                    "effective_workflow_mode": eff_mode,
                    "active_project_seed": ctx.project_seed,
                    "project": proj,
                    "taste_profile": taste,
                }

            if act in ("init_project", "update_project"):
                if act == "init_project" and "project_seed" not in payload:
                    payload["project_seed"] = ctx.project_seed
                elif "project_seed" in payload and payload["project_seed"] is not None:
                    ctx.project_seed = int(payload["project_seed"])
                proj = ctx.memory.update_project(payload, project_name=project_name, workspace_file=ws_path)
                taste = ctx.memory.get_taste()
                eff_mode = proj.get("workflow_mode") or taste.get("default_workflow_mode") or "guided"
                return {
                    "action": act,
                    "effective_workflow_mode": eff_mode,
                    "active_project_seed": ctx.project_seed,
                    "project": proj,
                }

            if act == "record_decision":
                kind = str(payload.get("kind", "accepted"))
                summary = str(payload.get("summary", "")).strip()
                if not summary:
                    raise ValueError("data.summary is required for action='record_decision'.")
                proj = ctx.memory.record_decision(
                    kind=kind,
                    summary=summary,
                    reason=str(payload.get("reason", "")),
                    project_name=project_name,
                    workspace_file=ws_path,
                )
                return {"action": "record_decision", "project": proj}

            if act == "update_taste":
                taste = ctx.memory.update_taste(payload)
                return {"action": "update_taste", "taste_profile": taste}

            if act == "reset_project":
                ctx.project_seed = random.SystemRandom().randint(1, 2**31 - 1)
                proj = ctx.memory.reset_project(project_name, workspace_file=ws_path)
                proj = ctx.memory.update_project(
                    {"project_seed": ctx.project_seed},
                    project_name=project_name,
                    workspace_file=ws_path,
                )
                return {
                    "action": "reset_project",
                    "active_project_seed": ctx.project_seed,
                    "project": proj,
                }

            raise ValueError(
                f"Unsupported project_memory action {action!r}. "
                "Choose from: get, init_project, update_project, record_decision, update_taste, reset_project."
            )

        return run_tool(_op)
