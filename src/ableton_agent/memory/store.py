"""Atomic JSON persistence for project briefs/decisions and global user taste profiles."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from ableton_agent.config import is_unc_path, resolve_shared_data_dir

_VALID_MODES = frozenset({"guided", "fast", "jam"})


def _slugify(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return cleaned or "default"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return dict(default)
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else dict(default)
    except Exception:
        return dict(default)


def _default_taste_profile() -> dict[str, Any]:
    return {
        "default_workflow_mode": "guided",
        "preferred_genres": [],
        "preferred_instruments": [],
        "disliked_traits": [],
        "mix_preferences": {},
        "custom_notes": [],
    }


def _default_project_state(project_name: str) -> dict[str, Any]:
    return {
        "project_name": project_name,
        "genre": None,
        "bpm": None,
        "key": None,
        "scale": None,
        "workflow_mode": None,
        "project_seed": None,
        "brief": "",
        "signature_sound": "",
        "active_constraints": [],
        "accepted_decisions": [],
        "rejected_ideas": [],
        "updated_at": None,
    }


class ProjectMemoryStore:
    """Stores per-project production context alongside a cross-session global user taste profile."""

    def __init__(self, data_dir: Path, shared_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.shared_dir = Path(shared_dir) if shared_dir is not None else resolve_shared_data_dir()

    @property
    def taste_path(self) -> Path:
        return self.shared_dir / "taste_profile.json"

    def _validate_workspace_file(self, workspace_file: Path) -> Path:
        raw_str = str(workspace_file).strip()
        if not raw_str:
            raise ValueError("workspace_file must be a non-empty .json file path.")
        if is_unc_path(raw_str):
            raise ValueError(f"Network/UNC paths are not allowed for workspace_file: {raw_str!r}")
        resolved = Path(raw_str).expanduser().resolve()
        if resolved.suffix.lower() != ".json":
            raise ValueError(
                f"workspace_file must have a .json extension, got {resolved.name!r}."
            )
        allowed_roots = [
            Path.cwd().resolve(),
            self.data_dir.resolve(),
            self.shared_dir.resolve(),
        ]
        if not any(resolved == root or root in resolved.parents for root in allowed_roots):
            raise ValueError(
                f"workspace_file {resolved} is outside allowed directories "
                "(current workspace, data_dir, or shared_dir)."
            )
        return resolved

    def project_path(self, project_name: str = "default", *, workspace_file: Path | None = None) -> Path:
        if workspace_file is not None:
            return self._validate_workspace_file(Path(workspace_file))
        return self.data_dir / "projects" / f"{_slugify(project_name)}.json"

    def get_taste(self) -> dict[str, Any]:
        base = _default_taste_profile()
        base.update(_read_json(self.taste_path, {}))
        return base

    def update_taste(self, updates: dict[str, Any]) -> dict[str, Any]:
        taste = self.get_taste()
        if "default_workflow_mode" in updates and updates["default_workflow_mode"]:
            mode = str(updates["default_workflow_mode"]).strip().lower()
            if mode not in _VALID_MODES:
                raise ValueError(f"workflow_mode must be one of {sorted(_VALID_MODES)}, got {mode!r}.")
            taste["default_workflow_mode"] = mode

        for list_field in ("preferred_genres", "preferred_instruments", "disliked_traits", "custom_notes"):
            if list_field in updates and isinstance(updates[list_field], list):
                taste[list_field] = list(dict.fromkeys(str(x) for x in updates[list_field] if str(x).strip()))
            add_key = f"add_{list_field.rstrip('s')}"
            if add_key in updates and updates[add_key]:
                val = str(updates[add_key]).strip()
                if val and val not in taste[list_field]:
                    taste[list_field].append(val)

        if "mix_preferences" in updates and isinstance(updates["mix_preferences"], dict):
            taste["mix_preferences"] = {**taste.get("mix_preferences", {}), **updates["mix_preferences"]}

        _atomic_write_json(self.taste_path, taste)
        return taste

    def get_project(self, project_name: str = "default", *, workspace_file: Path | None = None) -> dict[str, Any]:
        path = self.project_path(project_name, workspace_file=workspace_file)
        base = _default_project_state(project_name)
        base.update(_read_json(path, {}))
        return base

    def update_project(
        self,
        updates: dict[str, Any],
        *,
        project_name: str = "default",
        workspace_file: Path | None = None,
    ) -> dict[str, Any]:
        proj = self.get_project(project_name, workspace_file=workspace_file)
        if "workflow_mode" in updates and updates["workflow_mode"] is not None:
            mode = str(updates["workflow_mode"]).strip().lower()
            if mode not in _VALID_MODES:
                raise ValueError(f"workflow_mode must be one of {sorted(_VALID_MODES)}, got {mode!r}.")
            proj["workflow_mode"] = mode
        for key in (
            "genre",
            "bpm",
            "key",
            "scale",
            "project_seed",
            "brief",
            "signature_sound",
            "active_constraints",
        ):
            if key in updates and updates[key] is not None:
                proj[key] = updates[key]
        proj["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _atomic_write_json(self.project_path(project_name, workspace_file=workspace_file), proj)
        return proj

    def record_decision(
        self,
        *,
        kind: str,
        summary: str,
        reason: str = "",
        project_name: str = "default",
        workspace_file: Path | None = None,
    ) -> dict[str, Any]:
        k = kind.strip().lower()
        if k not in ("accepted", "rejected"):
            raise ValueError("decision kind must be 'accepted' or 'rejected'.")
        proj = self.get_project(project_name, workspace_file=workspace_file)
        entry = {
            "summary": summary.strip(),
            "reason": reason.strip(),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        field_name = "accepted_decisions" if k == "accepted" else "rejected_ideas"
        items = list(proj.get(field_name) or [])
        items.append(entry)
        proj[field_name] = items[-40:]
        proj["updated_at"] = entry["timestamp"]
        _atomic_write_json(self.project_path(project_name, workspace_file=workspace_file), proj)
        return proj

    def reset_project(
        self,
        project_name: str = "default",
        *,
        workspace_file: Path | None = None,
    ) -> dict[str, Any]:
        fresh = _default_project_state(project_name)
        fresh["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _atomic_write_json(self.project_path(project_name, workspace_file=workspace_file), fresh)
        return fresh
