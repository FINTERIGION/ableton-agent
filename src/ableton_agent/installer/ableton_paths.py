"""Windows Ableton Live 12 User Library, Preferences, and Log.txt path resolution."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AbletonEnvironment:
    live_prefs_dirs: list[Path]
    latest_live_version: str | None
    library_cfg_path: Path | None
    user_library_dir: Path
    remote_scripts_dir: Path
    log_txt_path: Path | None
    source: str  # "library_cfg" | "default_fallback" | "explicit"


_VERSION_RE = re.compile(r"Live\s+(\d+(?:\.\d+)*)", re.IGNORECASE)


def _version_sort_key(path: Path) -> tuple[int, ...]:
    match = _VERSION_RE.search(path.name)
    if not match:
        return (0,)
    return tuple(int(part) for part in match.group(1).split("."))


def discover_live12_prefs_dirs(appdata_dir: Path | None = None) -> list[Path]:
    """Find %APPDATA%/Ableton/Live 12.* folders ordered newest-first."""
    base = appdata_dir
    if base is None:
        raw = os.environ.get("APPDATA")
        base = Path(raw) if raw else (Path.home() / "AppData" / "Roaming")
    ableton_dir = base / "Ableton"
    if not ableton_dir.is_dir():
        return []
    candidates = [
        p
        for p in ableton_dir.iterdir()
        if p.is_dir() and p.name.lower().startswith("live 12")
    ]
    candidates.sort(key=_version_sort_key, reverse=True)
    return candidates


def parse_user_library_from_cfg(library_cfg: Path) -> Path | None:
    """Parse Ableton Live Library.cfg XML to locate the real User Library path."""
    if not library_cfg.is_file():
        return None
    try:
        tree = ET.parse(library_cfg)
        root = tree.getroot()
    except ET.ParseError:
        return None

    # Ableton Live 11/12 Library.cfg stores:
    #   <UserLibrary><LibraryProject>
    #     <ProjectName Value="User Library" />
    #     <ProjectPath Value="D:/Ableton/User Library" />
    #   </LibraryProject></UserLibrary>
    # Here ProjectPath is the parent directory and ProjectName is the library folder inside it
    # (unless ProjectPath itself directly holds Ableton Project Info).
    for user_lib in root.iter("UserLibrary"):
        for lib_proj in user_lib.iter("LibraryProject"):
            proj_path_val = ""
            proj_name_val = ""
            for elem in lib_proj.iter("ProjectPath"):
                val = elem.attrib.get("Value", "").strip()
                if val:
                    proj_path_val = val
                    break
            for elem in lib_proj.iter("ProjectName"):
                val = elem.attrib.get("Value", "").strip()
                if val:
                    proj_name_val = val
                    break
            if proj_path_val:
                base = Path(proj_path_val)
                if proj_name_val:
                    nested = base / proj_name_val
                    if (nested / "Ableton Project Info").is_dir() or not (
                        base / "Ableton Project Info"
                    ).is_dir():
                        return nested
                return base

        for tag in ("ProjectPath", "Path", "Value"):
            for elem in user_lib.iter(tag):
                val = elem.attrib.get("Value", "").strip()
                if val:
                    return Path(val)
        direct = user_lib.attrib.get("Value", "").strip()
        if direct:
            return Path(direct)

    # Secondary fallback: scan any <ProjectPath>/<Path> ending with User Library
    for tag in ("ProjectPath", "Path"):
        for elem in root.iter(tag):
            val = elem.attrib.get("Value", "").strip()
            if val and "user library" in val.lower():
                return Path(val)

    return None


def resolve_ableton_environment(
    *,
    explicit_user_library: Path | None = None,
    appdata_dir: Path | None = None,
) -> AbletonEnvironment:
    """Resolve Live 12 preferences, real User Library, Remote Scripts dir, and Log.txt."""
    prefs_dirs = discover_live12_prefs_dirs(appdata_dir=appdata_dir)
    latest_version = prefs_dirs[0].name if prefs_dirs else None
    library_cfg: Path | None = None
    log_txt: Path | None = None

    for pdir in prefs_dirs:
        cfg = pdir / "Preferences" / "Library.cfg"
        if cfg.is_file() and library_cfg is None:
            library_cfg = cfg
        log_candidate = pdir / "Preferences" / "Log.txt"
        if log_candidate.is_file() and log_txt is None:
            log_txt = log_candidate

    if explicit_user_library is not None:
        user_lib = Path(explicit_user_library).expanduser().resolve()
        source = "explicit"
    else:
        parsed = parse_user_library_from_cfg(library_cfg) if library_cfg else None
        if parsed is not None:
            user_lib = parsed
            source = "library_cfg"
        else:
            user_lib = Path.home() / "Documents" / "Ableton" / "User Library"
            source = "default_fallback"

    return AbletonEnvironment(
        live_prefs_dirs=prefs_dirs,
        latest_live_version=latest_version,
        library_cfg_path=library_cfg,
        user_library_dir=user_lib,
        remote_scripts_dir=user_lib / "Remote Scripts",
        log_txt_path=log_txt,
        source=source,
    )
