"""Deterministic Markdown generator for genre playbooks and mixing targets from built-in YAML."""

from __future__ import annotations

from pathlib import Path

from ableton_agent import PLUGIN_NAME
from ableton_agent.genres.registry import GenreSpec, load_genre_registry

_PLAYBOOK_ORDER: tuple[str, ...] = (
    "lofi_hiphop",
    "ambient",
    "chillstep",
    "deep_house",
    "synthwave",
    "melodic_techno",
    "uk_garage",
    "liquid_dnb",
    "future_bass",
    "dubstep",
)

_DECISION_TREE_MD = """---

## Acoustic Warning Fix Decision Tree

When `listen_and_analyze()` returns warnings, translate them systematically into concrete DAW actions and re-test:

| Diagnostic Warning | Root Cause | Recommended Fix Sequence |
| :--- | :--- | :--- |
| `SILENCE_DETECTED` | Muted tracks, Session/Arrangement mismatch, or Live output routed away from Windows default device | 1. Call `get_project_overview()` to verify `mute=False` and clips exist in `start_bar..end_bar`.<br>2. Confirm `mode="arrangement"` vs `mode="session"`.<br>3. Verify Live `Audio Output Device` uses Windows default output (or pass `audio_device`). |
| `CLIPPING_RISK` (`true_peak_dbtp > -1.0`) | Master bus pushing past ceiling or missing Limiter | 1. Apply `master_chain` with `ceiling_db=-1.0` or run `calibrate_master_loudness()`.<br>2. Trim loudest track faders by `-2.0` to `-3.0 dB` via `set_mixer()`. |
| `MUDDY_LOW_MIDS` (`250–800 Hz` too high) | Chords, pads, reverb returns, and bass fighting in the 300 Hz region | 1. Run `diagnose_stems()` to pinpoint colliding pairs.<br>2. Raise `low_cut_hz` to `150–220 Hz` on Chords/Pads/Motif/Return via `apply_semantic_chain`.<br>3. Add `sidechain_duck` (`source_track="Drums"`) or `pump_duck`. |
| `EXCESS_SUB` (`20–60 Hz` too high) | Unfiltered low-end rumble on non-bass instruments or loud sub | 1. High-pass non-bass tracks (`low_cut_hz >= 110`, including `ott_polish` `low_cut_hz`).<br>2. Trim Sub/Bass track by `-1.5` to `-3.0 dB` via `set_mixer()`. |
| `BOOMY_BASS` (`60–250 Hz` too high) | Over-boosted mid-bass / kick body masking clarity | 1. Lower Bass/Kick fader by `1.5–2.5 dB` via `set_mixer()`.<br>2. Add `sidechain_duck` on Bass triggered by Kick/Drums. |
| `THIN_BASS` (`60–250 Hz` too low) | Sub/bass tucked too far back or over-high-passed | 1. Add `warmth` (`30–45`) on Bass/Kick `channel_strip`.<br>2. Boost Bass/Kick track by `+1.5` to `+3.0 dB` via `set_mixer()`. |
| `HARSH_HIGHS` (`4–20 kHz` too high) | Bright hi-hats, aggressive OTT/saturation, or sharp synth filter | 1. Lower `presence` (`-2` to `-3 dB`), set `ott_polish` `high_tame_db=-2.0`, or lower `air` on Master.<br>2. Trim Hi-Hat / Drums level or darken synth cutoff. |
| `DULL_MIX` (`4–20 kHz` too low) | Over-filtered chords/drums or lack of modern upper-mid sheen | 1. On Future Bass / Dubstep / DnB, apply `ott_polish` (`amount=30..55`, `low_cut_hz=160`) on Supersaws/Leads.<br>2. Add `+1.0` to `+2.0 dB` `air` on `master_chain` or lift `presence` on Motif/Drums. |
| `LOW_DYNAMICS` (`crest_factor_db` too low) | Over-compression or excessive Limiter drive | 1. Reduce `master_chain` `loudness` and `glue` by `15–25`.<br>2. Lower `ott_polish` `amount` or back off `punch` on Drum/Instrument strips. |
| `PHASE_ISSUE` / `LOW_END_PHASE_ISSUE` | Excessive stereo widening or wide sub/bass (<120 Hz correlation < 0.5) | 1. Set `stereo_width=0` on Sub/Bass and `<= 100` on Drums.<br>2. Reduce `stereo_width` to `<= 125` on Supersaws/Pads/Chords. |
| `TOO_QUIET` (`integrated_lufs` below target) | Conservative gain staging prior to mastering | 1. Verify tracks sit cleanly around `-6 dB` peak into Master.<br>2. Run `calibrate_master_loudness(genre=...)` to converge safely to target LUFS with `true_peak_dbtp <= -1.0`. |
"""


def render_mixing_targets_md() -> str:
    reg = load_genre_registry(include_user_dirs=False)
    lines = [
        "<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->",
        "# Mixing Targets & 10-Genre Acoustic Diagnostic Decision Tree",
        "",
        "## 10-Genre Acoustic Targets (`listen_and_analyze`)",
        "",
        "| Genre (`genre` key) | Integrated LUFS | True Peak | Crest Min | Sub Max | Bass Range | Low-Mid Max | High Range |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for key in _PLAYBOOK_ORDER:
        g = reg.genres[key]
        t = g.acoustic_targets
        lines.append(
            f"| `{g.key}` | `{t.lufs_min:.1f} .. {t.lufs_max:.1f}` | `<= {t.true_peak_max:.1f}` | "
            f"`{t.crest_min:.1f} dB` | `{t.sub_max_pct:g}%` | `{t.bass_min_pct:g}–{t.bass_max_pct:g}%` | "
            f"`{t.low_mid_max_pct:g}%` | `{t.high_min_pct:g}–{t.high_max_pct:g}%` |"
        )
    lines.append("")
    lines.append(_DECISION_TREE_MD.strip())
    lines.append("")
    return "\n".join(lines)


def render_genre_playbook_md(g: GenreSpec) -> str:
    t = g.acoustic_targets
    bpm_lo, bpm_hi = int(g.bpm_range[0]), int(g.bpm_range[1])
    keys_str = ", ".join(f"`{k}`" for k in g.recommended_keys)
    lines = [
        "<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->",
        f"# Genre Playbook: {g.name}",
        "",
        "## Musical DNA",
        f"- **BPM**: `{bpm_lo} – {bpm_hi} BPM` (sweet spot: `{int(g.bpm_sweet_spot)} BPM`, {g.bpm_note}).",
        f"- **Recommended Keys & Scales**: {keys_str} (`scale_mode=True`).",
    ]
    if g.typical_structure:
        lines.append("- **Typical Structure**:")
        for item in g.typical_structure:
            lines.append(f"  - {item}")
    lines.append("")

    if g.production_tips:
        lines.append("## Composition & Groove Playbook")
        for tip in g.production_tips:
            lines.append(f"- {tip}")
        lines.append("")

    if g.sound_keywords:
        lines.append("## Live 12 Suite Native Sound Search Keywords")
        lines.append("Use `search_browser()` with these high-hit keywords:")
        for group, kws in g.sound_keywords.items():
            kw_list = ", ".join(f'"{k}"' for k in kws)
            lines.append(f"- **{group}**: {kw_list}")
        lines.append("")

    lines.append(f"## Starting Mix & Acoustic Targets (`genre=\"{g.key}\"`)")
    if g.headroom_guide:
        lines.append(f"- **Headroom before Master**: {g.headroom_guide}.")
    if g.mixing_defaults:
        lines.append("- **Semantic Mixing Defaults**:")
        for m in g.mixing_defaults:
            lines.append(f"  - {m}")
    lines.extend(
        [
            "- **Target `listen_and_analyze` Metrics**:",
            f"  - `integrated_lufs`: `{t.lufs_min:.1f}` to `{t.lufs_max:.1f} LUFS`",
            f"  - `true_peak_dbtp`: `<= {t.true_peak_max:.1f} dBTP`",
            f"  - `crest_factor_db`: `>= {t.crest_min:.1f} dB`",
            f"  - `band_energy_pct`: Sub `<= {t.sub_max_pct:g}%`, Bass `{t.bass_min_pct:g}–{t.bass_max_pct:g}%`, "
            f"Low-Mid `<= {t.low_mid_max_pct:g}%`, High `{t.high_min_pct:g}–{t.high_max_pct:g}%`.",
            "",
        ]
    )
    return "\n".join(lines)


def sync_genre_docs(repo_root: Path, *, check_only: bool = False) -> tuple[bool, list[str]]:
    """Generate or verify all genre playbooks and mixing-targets.md against built-in YAML."""
    reg = load_genre_registry(include_user_dirs=False)
    refs_dir = repo_root / "plugins" / PLUGIN_NAME / "skills" / PLUGIN_NAME / "references"
    genres_dir = refs_dir / "genres"

    targets: dict[Path, str] = {
        refs_dir / "mixing-targets.md": render_mixing_targets_md(),
    }
    for key in _PLAYBOOK_ORDER:
        g = reg.genres[key]
        targets[genres_dir / f"{g.doc_slug}.md"] = render_genre_playbook_md(g)

    drifted: list[str] = []
    for path, expected in targets.items():
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
        if current != expected:
            drifted.append(str(path.relative_to(repo_root).as_posix()))
            if not check_only:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(expected, encoding="utf-8")

    return (len(drifted) == 0), drifted
