"""Pydantic v2 genre schema and 3-tier YAML loader (built-in < user dir < workspace dir)."""

from __future__ import annotations

import copy
import logging
import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from ableton_agent.config import resolve_shared_data_dir

logger = logging.getLogger(__name__)
BUILTIN_GENRES_DIR = Path(__file__).resolve().parent / "data"


class AcousticTargetsSpec(BaseModel):
    lufs_min: float = -15.0
    lufs_max: float = -9.0
    true_peak_max: float = -1.0
    crest_min: float = 6.0
    sub_max_pct: float = 28.0
    bass_min_pct: float = 16.0
    bass_max_pct: float = 48.0
    low_mid_max_pct: float = 34.0
    high_min_pct: float = 3.0
    high_max_pct: float = 25.0
    spectral_tilt_target: float = -3.5


class ProgressionSpec(BaseModel):
    name: str
    degrees: list[int]
    weight: float = 1.0
    extensions: str = "9th"
    pedal_bass: bool = False


class SketchDefaultsSpec(BaseModel):
    bpm: float = 118.0
    root: str = "F"
    scale: str = "Minor"
    drum_pattern: str = "four_on_floor_drums"
    drum_params: dict[str, Any] = Field(default_factory=dict)
    chord_rhythm: str = "sustain"
    voicing_styles: list[str] = Field(default_factory=lambda: ["lush", "drop2", "wide"])
    bass_pockets: list[str] = Field(default_factory=lambda: ["lock_kick", "avoid_kick", "syncopated"])
    bass_style: str = "sub_808"
    humanize_drums: str = "subtle"
    humanize_keys: str = "subtle"


class GenreSpec(BaseModel):
    key: str
    name: str
    slug: str | None = None  # Filename stem for generated markdown playbook (e.g. 'lofi-hiphop')
    category: str = "General"
    aliases: list[str] = Field(default_factory=list)
    bpm_range: list[float] = Field(default_factory=lambda: [90.0, 130.0])
    bpm_sweet_spot: float = 118.0
    bpm_note: str = "4/4 time"
    recommended_keys: list[str] = Field(default_factory=lambda: ["F Minor", "A Minor"])
    typical_structure: list[str] = Field(default_factory=list)
    production_tips: list[str] = Field(default_factory=list)
    progressions: list[ProgressionSpec] = Field(default_factory=list)
    sketch: SketchDefaultsSpec = Field(default_factory=SketchDefaultsSpec)
    sound_keywords: dict[str, list[str]] = Field(default_factory=dict)
    headroom_guide: str = ""
    mixing_defaults: list[str] = Field(default_factory=list)
    acoustic_targets: AcousticTargetsSpec = Field(default_factory=AcousticTargetsSpec)
    source_layer: str = "builtin"
    source_path: str | None = None

    @property
    def doc_slug(self) -> str:
        return self.slug or self.key.replace("_", "-")


class ConstraintCardSpec(BaseModel):
    id: str
    title: str
    description: str
    harmony_overrides: dict[str, Any] = Field(default_factory=dict)
    motif_overrides: dict[str, Any] = Field(default_factory=dict)
    bass_overrides: dict[str, Any] = Field(default_factory=dict)
    drum_overrides: dict[str, Any] = Field(default_factory=dict)


def _normalize_key(text: str) -> str:
    norm = text.strip().lower().replace("-", "_").replace(" ", "_").replace("/", "_")
    while "__" in norm:
        norm = norm.replace("__", "_")
    return norm


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def resolve_user_genres_dir() -> Path:
    """Resolve user-editable custom genres directory (respects ABLETON_GENRES_DIR)."""
    env_dir = os.environ.get("ABLETON_GENRES_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    return resolve_shared_data_dir() / "genres"


def resolve_workspace_genres_dir(cwd: Path | None = None) -> Path:
    base = cwd or Path.cwd()
    return base / ".ableton-agent" / "genres"


def _iter_layer_dirs(
    *,
    extra_dirs: list[Path] | None = None,
    include_user_dirs: bool = True,
) -> list[tuple[str, Path]]:
    layers: list[tuple[str, Path]] = [("builtin", BUILTIN_GENRES_DIR)]
    if include_user_dirs:
        layers.append(("user", resolve_user_genres_dir()))
        layers.append(("workspace", resolve_workspace_genres_dir()))
    if extra_dirs:
        for i, d in enumerate(extra_dirs):
            layers.append((f"custom_{i}", Path(d)))
    return layers


def _dir_signature(layers: list[tuple[str, Path]]) -> tuple[tuple[str, int, int], ...]:
    sig: list[tuple[str, int, int]] = []
    for _, directory in layers:
        if not directory.is_dir():
            continue
        for p in sorted(directory.glob("*.y*ml")):
            if p.suffix.lower() not in (".yaml", ".yml"):
                continue
            try:
                st = p.stat()
                sig.append((str(p), st.st_mtime_ns, st.st_size))
            except OSError:
                continue
    return tuple(sig)


class GenreRegistry:
    """Loaded registry of all built-in + user-customized genres and creative constraint cards."""

    def __init__(
        self,
        genres: dict[str, GenreSpec],
        constraints: list[ConstraintCardSpec],
        layer_paths: dict[str, str],
        load_warnings: list[str] | None = None,
    ) -> None:
        self.genres = genres
        self.constraints = constraints
        self.layer_paths = layer_paths
        self.load_warnings = list(load_warnings or [])
        self.aliases: dict[str, str] = {}
        for gkey, spec in genres.items():
            self.aliases[_normalize_key(gkey)] = gkey
            self.aliases[_normalize_key(spec.name)] = gkey
            for al in spec.aliases:
                self.aliases[_normalize_key(al)] = gkey

    def resolve_key(self, genre: str | None) -> str:
        if not genre:
            return "general" if "general" in self.genres else next(iter(self.genres))
        norm = _normalize_key(genre)
        if norm in self.genres:
            return norm
        if norm in self.aliases:
            return self.aliases[norm]
        return "general" if "general" in self.genres else next(iter(self.genres))

    def get(self, genre: str | None) -> GenreSpec:
        return self.genres[self.resolve_key(genre)]

    def list_keys(self, *, include_general: bool = False) -> list[str]:
        return [k for k in sorted(self.genres) if include_general or k != "general"]


def load_genre_registry(
    *,
    extra_dirs: list[Path] | None = None,
    include_user_dirs: bool = True,
) -> GenreRegistry:
    """Load & merge built-in, user, and workspace genre YAML files with partial override support."""
    layers = _iter_layer_dirs(extra_dirs=extra_dirs, include_user_dirs=include_user_dirs)
    raw_genres: dict[str, dict[str, Any]] = {}
    raw_constraints: dict[str, dict[str, Any]] = {}
    layer_paths: dict[str, str] = {name: str(path) for name, path in layers}
    load_warnings: list[str] = []

    for layer_name, directory in layers:
        if not directory.is_dir():
            continue
        is_builtin = layer_name == "builtin"
        for p in sorted(directory.glob("*.y*ml")):
            if p.suffix.lower() not in (".yaml", ".yml"):
                continue
            try:
                loaded = yaml.safe_load(p.read_text(encoding="utf-8"))
            except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
                if is_builtin:
                    raise
                msg = f"Skipped malformed YAML in {layer_name} layer ({p}): {exc}"
                logger.warning(msg)
                load_warnings.append(msg)
                continue
            if not isinstance(loaded, dict):
                continue

            if p.stem.lower() == "constraints" or "cards" in loaded:
                for card in loaded.get("cards") or []:
                    if isinstance(card, dict) and card.get("id"):
                        cid = str(card["id"])
                        candidate_card = (
                            _deep_merge(raw_constraints[cid], card)
                            if cid in raw_constraints
                            else dict(card)
                        )
                        try:
                            ConstraintCardSpec.model_validate(candidate_card)
                        except ValidationError as exc:
                            if is_builtin:
                                raise
                            msg = f"Skipped invalid constraint card {cid!r} in {p}: {exc}"
                            logger.warning(msg)
                            load_warnings.append(msg)
                            continue
                        raw_constraints[cid] = candidate_card
                continue

            gkey = _normalize_key(str(loaded.get("key") or p.stem))
            payload = dict(loaded)
            payload.setdefault("key", gkey)
            payload.setdefault("name", gkey.replace("_", " ").title())
            if gkey in raw_genres:
                candidate = _deep_merge(raw_genres[gkey], payload)
            else:
                candidate = payload
            candidate["source_layer"] = layer_name
            candidate["source_path"] = str(p)
            try:
                GenreSpec.model_validate(candidate)
            except ValidationError as exc:
                if is_builtin:
                    raise
                msg = f"Skipped invalid genre YAML {gkey!r} in {layer_name} layer ({p}): {exc}"
                logger.warning(msg)
                load_warnings.append(msg)
                continue
            raw_genres[gkey] = candidate

    genres: dict[str, GenreSpec] = {
        gkey: GenreSpec.model_validate(data) for gkey, data in raw_genres.items()
    }
    constraints: list[ConstraintCardSpec] = [
        ConstraintCardSpec.model_validate(c) for c in raw_constraints.values()
    ]
    return GenreRegistry(
        genres=genres,
        constraints=constraints,
        layer_paths=layer_paths,
        load_warnings=load_warnings,
    )


_CACHE: dict[str, Any] = {"sig": None, "registry": None}


def get_genre_registry() -> GenreRegistry:
    """Return cached GenreRegistry, automatically reloading whenever a user/workspace YAML changes on disk."""
    layers = _iter_layer_dirs(include_user_dirs=True)
    sig = _dir_signature(layers)
    if _CACHE["registry"] is None or _CACHE["sig"] != sig:
        _CACHE["registry"] = load_genre_registry(include_user_dirs=True)
        _CACHE["sig"] = sig
    return _CACHE["registry"]


def reload_genre_registry() -> GenreRegistry:
    _CACHE["sig"] = None
    _CACHE["registry"] = None
    return get_genre_registry()


def render_custom_genre_template(key: str, *, display_name: str | None = None) -> str:
    """Render a clean, well-commented starter YAML template for users creating a brand-new genre."""
    norm_key = _normalize_key(key)
    name = display_name or norm_key.replace("_", " ").title()
    return f"""# Custom ableton-agent genre profile — edit freely!
# Drop this file in: {resolve_user_genres_dir()}
# (or .ableton-agent/genres/ inside any workspace)
# Partial overrides are also supported: to tweak a built-in genre (e.g. lofi_hiphop.yaml),
# include only the fields you want to change!

key: {norm_key}
name: {name}
category: Custom
aliases:
  - {norm_key}
bpm_range: [115, 132]
bpm_sweet_spot: 124
bpm_note: "4/4 time"
recommended_keys: ["F Minor", "A Minor", "D Minor"]
typical_structure:
  - "Intro (Bars 1-9, 8 bars): Filtered chords + sparse percussion"
  - "Verse (Bars 9-25, 16 bars): Core groove + warm bass"
  - "Drop / Hook (Bars 25-41, 16 bars): Full energy + lead motif"
  - "Outro (Bars 41-49, 8 bars): Strip elements down smoothly"
progressions:
  - name: "Signature i-VI-III-VII"
    degrees: [0, 5, 2, 6]
    weight: 1.4
    extensions: "9th"
  - name: "Lift iv-VII-i-v"
    degrees: [3, 6, 0, 4]
    weight: 1.0
    extensions: "7th"
sketch:
  bpm: 124
  root: "F"
  scale: "Minor"
  drum_pattern: "four_on_floor_drums"
  drum_params: {{style: "deep_house"}}
  chord_rhythm: "house_stabs"
  voicing_styles: ["lush", "drop2", "wide"]
  bass_pockets: ["avoid_kick", "lock_kick", "syncopated"]
  bass_style: "sub_808"
  humanize_drums: "subtle"
  humanize_keys: "subtle"
sound_keywords:
  Drums: ["Electronic", "House", "909"]
  Chords: ["Warm Pad", "Electric", "Wavetable"]
  Bass: ["Sub Bass", "Analog Bass"]
  Motif: ["Pluck", "Bell", "Lead"]
acoustic_targets:
  lufs_min: -12.5
  lufs_max: -8.0
  true_peak_max: -1.0
  crest_min: 6.0
  sub_max_pct: 30.0
  bass_min_pct: 20.0
  bass_max_pct: 48.0
  low_mid_max_pct: 30.0
  high_min_pct: 5.0
  high_max_pct: 26.0
  spectral_tilt_target: -3.2
"""
