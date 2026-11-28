"""Runtime configuration and path resolution for ableton-agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RuntimeConfig:
    host: str
    port: int
    default_timeout_sec: float
    data_dir: Path

    @property
    def browser_index_path(self) -> Path:
        return self.data_dir / "browser_index.db"

    @property
    def captures_dir(self) -> Path:
        return self.data_dir / "captures"


def resolve_data_dir() -> Path:
    """Resolve persistent data directory (respects ABLETON_DATA_DIR and PLUGIN_DATA)."""
    env_dir = os.environ.get("ABLETON_DATA_DIR") or os.environ.get("PLUGIN_DATA")
    if env_dir:
        path = Path(env_dir).expanduser()
    elif os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            path = Path(local_app_data) / "ableton-agent"
        else:
            path = Path.home() / ".ableton-agent"
    else:
        path = Path.home() / ".local" / "share" / "ableton-agent"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_config() -> RuntimeConfig:
    host = os.environ.get("ABLETON_HOST", "127.0.0.1")
    port = int(os.environ.get("ABLETON_PORT", "9877"))
    timeout = float(os.environ.get("ABLETON_TIMEOUT_SEC", "15.0"))
    return RuntimeConfig(
        host=host,
        port=port,
        default_timeout_sec=timeout,
        data_dir=resolve_data_dir(),
    )


def find_repo_root() -> Path | None:
    """Locate repository root when running from a source checkout."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "remote_script").is_dir():
            return parent
    return None
