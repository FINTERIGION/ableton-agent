"""Single-source-of-truth genre registry with layered user-editable YAML discovery."""

from __future__ import annotations

from ableton_agent.genres.registry import (
    AcousticTargetsSpec,
    ConstraintCardSpec,
    GenreRegistry,
    GenreSpec,
    ProgressionSpec,
    SketchDefaultsSpec,
    get_genre_registry,
    reload_genre_registry,
    resolve_user_genres_dir,
)

__all__ = [
    "AcousticTargetsSpec",
    "ConstraintCardSpec",
    "GenreRegistry",
    "GenreSpec",
    "ProgressionSpec",
    "SketchDefaultsSpec",
    "get_genre_registry",
    "reload_genre_registry",
    "resolve_user_genres_dir",
]
