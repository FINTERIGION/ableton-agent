"""Deploy, verify, and uninstall the AbletonAgent Remote Script in Live 12 User Library."""

from __future__ import annotations

import hashlib
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from ableton_agent import SCRIPT_NAME
from ableton_agent.config import find_repo_root


@dataclass(frozen=True)
class RemoteScriptDeployResult:
    source_dir: Path
    target_dir: Path
    backup_dir: Path | None
    files_copied: int


def locate_remote_script_source() -> Path:
    """Find remote_script/AbletonAgent from either source checkout or installed wheel."""
    repo_root = find_repo_root()
    if repo_root is not None:
        candidate = repo_root / "remote_script" / SCRIPT_NAME
        if candidate.is_dir():
            return candidate
    bundled = Path(__file__).resolve().parent.parent / "_bundled" / "remote_script" / SCRIPT_NAME
    if bundled.is_dir():
        return bundled
    raise FileNotFoundError(
        f"Could not locate bundled Remote Script '{SCRIPT_NAME}'. Reinstall ableton-agent."
    )


def _dir_digest(directory: Path) -> dict[str, str]:
    digests: dict[str, str] = {}
    if not directory.is_dir():
        return digests
    for p in sorted(directory.rglob("*.py")):
        rel = p.relative_to(directory).as_posix()
        digests[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digests


_SCRIPT_VERSION_RE = re.compile(r'SCRIPT_VERSION\s*=\s*["\']([^"\']+)["\']')


def read_source_script_version() -> str | None:
    """Read SCRIPT_VERSION from the bundled Remote Script __init__.py."""
    try:
        init_file = locate_remote_script_source() / "__init__.py"
        match = _SCRIPT_VERSION_RE.search(init_file.read_text(encoding="utf-8"))
        return match.group(1) if match else None
    except Exception:
        return None


def check_remote_script_sync(target_dir: Path) -> tuple[bool, str]:
    """Verify whether the deployed Remote Script matches the bundled source."""
    source_dir = locate_remote_script_source()
    if not target_dir.is_dir():
        return False, f"Not installed at {target_dir}"
    src_map = _dir_digest(source_dir)
    dst_map = _dir_digest(target_dir)
    if src_map == dst_map:
        return True, f"Up to date ({len(src_map)} Python modules matched)"
    missing = set(src_map) - set(dst_map)
    extra = set(dst_map) - set(src_map)
    diff = [k for k in src_map if k in dst_map and src_map[k] != dst_map[k]]
    return False, f"Out of sync (missing={len(missing)}, modified={len(diff)}, extra={len(extra)})"


def deploy_remote_script(
    remote_scripts_dir: Path,
    *,
    backup_existing: bool = True,
) -> RemoteScriptDeployResult:
    """Copy AbletonAgent Remote Script cleanly into <User Library>/Remote Scripts/AbletonAgent."""
    source_dir = locate_remote_script_source()
    remote_scripts_dir.mkdir(parents=True, exist_ok=True)
    target_dir = remote_scripts_dir / SCRIPT_NAME
    backup_dir: Path | None = None

    if target_dir.exists():
        in_sync, _ = check_remote_script_sync(target_dir)
        if backup_existing and not in_sync:
            ts = time.strftime("%Y%m%d_%H%M%S")
            backups_root = remote_scripts_dir.parent / ".ableton-agent-backups"
            backups_root.mkdir(parents=True, exist_ok=True)
            candidate = backups_root / f"{SCRIPT_NAME}.bak.{ts}"
            suffix = 1
            while candidate.exists():
                candidate = backups_root / f"{SCRIPT_NAME}.bak.{ts}_{suffix}"
                suffix += 1
            backup_dir = candidate
            shutil.copytree(target_dir, backup_dir)
        shutil.rmtree(target_dir)

    shutil.copytree(
        source_dir,
        target_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    py_count = len(list(target_dir.rglob("*.py")))
    return RemoteScriptDeployResult(
        source_dir=source_dir,
        target_dir=target_dir,
        backup_dir=backup_dir,
        files_copied=py_count,
    )


def remove_remote_script(remote_scripts_dir: Path) -> bool:
    target_dir = remote_scripts_dir / SCRIPT_NAME
    if target_dir.exists():
        shutil.rmtree(target_dir)
        return True
    return False
