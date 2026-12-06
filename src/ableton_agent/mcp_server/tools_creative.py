"""Creative workflow tools: A/B/C sketch variations and creative constraint cards."""

from __future__ import annotations

import random
from typing import Any

from ableton_agent.genres.registry import get_genre_registry
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.harmony import _normalize_genre_key, generate_chord_progression
from ableton_agent.music.humanize import apply_humanize
from ableton_agent.music.patterns import generate_pattern
from ableton_agent.music.scales import (
    apply_scale_lock,
    canonical_scale_name,
    scale_pitch_classes,
    to_live12_scale_settings,
)
from ableton_agent.music.units import bars_to_beats, beats_per_bar, parse_root_note

# Curated creative constraint cards to prevent formulaic templates (migrated to constraints.yaml in P3)
CREATIVE_CONSTRAINT_CARDS: tuple[dict[str, Any], ...] = (
    {
        "id": "three_note_hook",
        "title": "3-Note Motif Limit",
        "description": "Restrict the top motif to only 3 pitch classes for a hypnotic, instantly singable hook.",
        "motif_overrides": {"max_unique_pcs": 3, "density": 0.42},
    },
    {
        "id": "borrowed_modal_color",
        "title": "Modal Interchange Surprise",
        "description": "Introduce tasteful borrowed chords (color=0.55) for unexpected emotional lift on turnarounds.",
        "harmony_overrides": {"color": 0.55},
    },
    {
        "id": "offbeat_bass_pocket",
        "title": "Offbeat Bass Pocket",
        "description": "Keep bass out of the kick's way (avoid_kick pocket) for elastic, club-ready bounce.",
        "bass_overrides": {"pocket": "avoid_kick", "style": "funk_walk"},
    },
    {
        "id": "velvet_drop2",
        "title": "Velvet Drop-2 Voicings",
        "description": "Use compact Drop-2 chord voicings and sparse call-and-response melody for extra mix headroom.",
        "harmony_overrides": {"voicing_style": "drop2"},
        "motif_overrides": {"contour": "call_response", "density": 0.35},
    },
    {
        "id": "beat4_breath",
        "title": "Beat-4 Phrase Dropout",
        "description": "Drop drums cleanly on the final beat of every phrase with a sharp rimshot pickup.",
        "drum_overrides": {"fill_style": "beat4_dropout"},
    },
)

# Genre defaults for A/B/C sketch generation (migrated to genres/*.yaml in P3)
_GENRE_SKETCH_DEFAULTS: dict[str, dict[str, Any]] = {
    "lofi_hiphop": {
        "bpm": 82.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "boombap_drums",
        "drum_params": {"hat_rate": "1/8"},
        "chord_rhythm": "lofi_keys",
        "voicing_styles": ("lush", "drop2", "shell"),
        "bass_pockets": ("lock_kick", "syncopated", "avoid_kick"),
        "bass_style": "sub_808",
        "humanize_drums": "lofi_dilla",
        "humanize_keys": "jazzy_keys",
    },
    "chillstep": {
        "bpm": 140.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "halftime_drums",
        "drum_params": {"style": "chillstep", "hat_rate": "1/8"},
        "chord_rhythm": "chillstep_pad",
        "voicing_styles": ("wide", "lush", "drop2"),
        "bass_pockets": ("reese_sustain", "lock_kick", "syncopated"),
        "bass_style": "reese",
        "humanize_drums": "chillstep_lush",
        "humanize_keys": "chillstep_lush",
    },
    "future_bass": {
        "bpm": 148.0,
        "root": "F",
        "scale": "Major",
        "drum_pattern": "halftime_drums",
        "drum_params": {"style": "future_bass", "hat_rate": "1/8"},
        "chord_rhythm": "future_bass_stabs",
        "voicing_styles": ("wide", "lush", "wide"),
        "bass_pockets": ("lock_kick", "syncopated", "reese_sustain"),
        "bass_style": "sub_808",
        "humanize_drums": "halftime_heavy",
        "humanize_keys": "halftime_heavy",
    },
    "dubstep": {
        "bpm": 145.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "halftime_drums",
        "drum_params": {"style": "dubstep", "hat_rate": "1/8"},
        "chord_rhythm": "melodic_dubstep_swell",
        "voicing_styles": ("wide", "lush", "drop2"),
        "bass_pockets": ("reese_sustain", "lock_kick", "syncopated"),
        "bass_style": "reese",
        "humanize_drums": "halftime_heavy",
        "humanize_keys": "tight_electronic",
    },
    "deep_house": {
        "bpm": 122.0,
        "root": "A",
        "scale": "Minor",
        "drum_pattern": "four_on_floor_drums",
        "drum_params": {"style": "deep_house"},
        "chord_rhythm": "house_stabs",
        "voicing_styles": ("drop2", "shell", "lush"),
        "bass_pockets": ("avoid_kick", "syncopated", "rolling_16th"),
        "bass_style": "funk_walk",
        "humanize_drums": "subtle",
        "humanize_keys": "jazzy_keys",
    },
    "synthwave": {
        "bpm": 108.0,
        "root": "A",
        "scale": "Minor",
        "drum_pattern": "four_on_floor_drums",
        "drum_params": {"style": "synthwave"},
        "chord_rhythm": "sustain",
        "voicing_styles": ("wide", "lush", "drop2"),
        "bass_pockets": ("rolling_16th", "lock_kick", "syncopated"),
        "bass_style": "octave_drive",
        "humanize_drums": "tight_electronic",
        "humanize_keys": "subtle",
    },
    "melodic_techno": {
        "bpm": 128.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "four_on_floor_drums",
        "drum_params": {"style": "melodic_techno"},
        "chord_rhythm": "sustain",
        "voicing_styles": ("shell", "lush", "wide"),
        "bass_pockets": ("rolling_16th", "avoid_kick", "syncopated"),
        "bass_style": "octave_drive",
        "humanize_drums": "tight_electronic",
        "humanize_keys": "tight_electronic",
    },
    "uk_garage": {
        "bpm": 132.0,
        "root": "C",
        "scale": "Minor",
        "drum_pattern": "ukg_2step_drums",
        "drum_params": {},
        "chord_rhythm": "house_stabs",
        "voicing_styles": ("drop2", "lush", "shell"),
        "bass_pockets": ("avoid_kick", "syncopated", "lock_kick"),
        "bass_style": "funk_walk",
        "humanize_drums": "ukg_2step",
        "humanize_keys": "ukg_2step",
    },
    "liquid_dnb": {
        "bpm": 172.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "dnb_break_drums",
        "drum_params": {"include_ride": True},
        "chord_rhythm": "chillstep_pad",
        "voicing_styles": ("wide", "lush", "drop2"),
        "bass_pockets": ("reese_sustain", "lock_kick", "syncopated"),
        "bass_style": "reese",
        "humanize_drums": "liquid_dnb",
        "humanize_keys": "subtle",
    },
    "ambient": {
        "bpm": 80.0,
        "root": "D",
        "scale": "Lydian",
        "drum_pattern": "boombap_drums",
        "drum_params": {"hat_rate": "1/8", "ghost_notes": False},
        "chord_rhythm": "sustain",
        "voicing_styles": ("wide", "lush", "drop2"),
        "bass_pockets": ("reese_sustain", "reese_sustain", "lock_kick"),
        "bass_style": "reese",
        "humanize_drums": "chillstep_lush",
        "humanize_keys": "chillstep_lush",
    },
    "general": {
        "bpm": 118.0,
        "root": "F",
        "scale": "Minor",
        "drum_pattern": "four_on_floor_drums",
        "drum_params": {"style": "deep_house"},
        "chord_rhythm": "sustain",
        "voicing_styles": ("lush", "drop2", "wide"),
        "bass_pockets": ("lock_kick", "avoid_kick", "syncopated"),
        "bass_style": "sub_808",
        "humanize_drums": "subtle",
        "humanize_keys": "subtle",
    },
}

_SKETCH_LABELS = ("A", "B", "C", "D")
_SKETCH_CONTOURS = ("arch", "call_response", "wave", "ascend")
_SKETCH_FILLS = ("snare_triplet", "hat_choke", "beat4_dropout", "kick_stutter")


def _apply_chord_aware_scale_lock(
    notes: list[dict[str, Any]],
    *,
    root_note: int,
    scale_name: str,
    chords: list[dict[str, Any]],
    bpb: float,
) -> list[dict[str, Any]]:
    """Snap notes to the key scale while permitting borrowed-chord tones on `is_borrowed` bars."""
    if not notes:
        return []
    if not chords or bpb <= 0.0 or not any(bool(ch.get("is_borrowed")) for ch in chords):
        locked, _ = apply_scale_lock(notes, root_note=root_note, scale_name=scale_name, mode="snap")
        return locked

    base_allowed = scale_pitch_classes(root_note, scale_name)
    out: list[dict[str, Any]] = []
    for n in notes:
        t = float(n.get("start_time", 0.0))
        bar_idx = max(0, int(t // bpb)) % len(chords)
        ch = chords[bar_idx]
        if ch.get("is_borrowed"):
            bar_allowed = set(base_allowed)
            bar_allowed.add(int(ch["root_pc"]) % 12)
            for p in ch.get("pitches") or []:
                bar_allowed.add(int(p) % 12)
            pitch = int(n["pitch"])
            if (pitch % 12) in bar_allowed:
                out.append(dict(n))
            else:
                best_p = min(
                    (
                        cand
                        for cand in range(max(0, pitch - 6), min(127, pitch + 6) + 1)
                        if (cand % 12) in bar_allowed
                    ),
                    key=lambda c: (abs(c - pitch), c),
                    default=pitch,
                )
                item = dict(n)
                item["pitch"] = best_p
                out.append(item)
        else:
            snapped, _ = apply_scale_lock([n], root_note=root_note, scale_name=scale_name, mode="snap")
            out.extend(snapped)
    return out


def register_creative_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def create_sketch_variations(
        genre: str,
        bars: float = 8.0,
        count: int = 3,
        root_note: int | str | None = None,
        scale_name: str | None = None,
        bpm: float | None = None,
        tracks: dict[str, int | str] | None = None,
        start_slot: int = 0,
        auto_create_tracks: bool = True,
        apply_song_settings: bool = True,
        use_constraint_card: bool = True,
    ) -> str:
        """Create 2-4 genuinely distinct Session View sketch scenes (Sketch A/B/C) across Drums, Chords, Bass,
        and Motif using different seeds, chord progressions, voicings, fills, bass pockets, and an optional
        Creative Constraint Card so the user can audition scenes and pick or mix-and-match favorites.
        """

        def _op():
            n_sketches = max(1, min(4, int(count)))
            reg = get_genre_registry()
            genre_key = _normalize_genre_key(genre)
            genre_spec = reg.get(genre_key)
            defaults = genre_spec.sketch.model_dump()
            cards_pool = (
                [c.model_dump() for c in reg.constraints]
                if reg.constraints
                else list(CREATIVE_CONSTRAINT_CARDS)
            )

            overview = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            ctx.refresh_song_cache_from_overview(overview)
            song_info = ctx.song_cache

            if apply_song_settings:
                eff_bpm = float(bpm) if bpm is not None else float(defaults["bpm"])
                eff_root = parse_root_note(root_note if root_note is not None else defaults["root"])
                eff_scale = canonical_scale_name(scale_name if scale_name is not None else defaults["scale"])
                live_scale_name, live_scale_mode, _ = to_live12_scale_settings(eff_scale)
                ctx.client.send_command(
                    "set_song_settings",
                    {
                        "bpm": eff_bpm,
                        "root_note": eff_root,
                        "scale_name": live_scale_name,
                        "scale_mode": live_scale_mode,
                    },
                    timeout_sec=10.0,
                )
                song_info.tempo = eff_bpm
                song_info.root_note = eff_root
                song_info.scale_name = eff_scale
            else:
                eff_bpm = float(bpm) if bpm is not None else float(song_info.tempo or defaults["bpm"])
                eff_root = parse_root_note(
                    root_note if root_note is not None else song_info.root_note
                )
                if scale_name is not None:
                    eff_scale = canonical_scale_name(scale_name)
                else:
                    try:
                        eff_scale = canonical_scale_name(song_info.scale_name)
                    except ValueError:
                        eff_scale = canonical_scale_name(defaults["scale"])

            # Resolve or create the 4 foundational tracks
            existing_names = {
                str(t.get("name", "")).strip().lower(): t.get("name")
                for t in (overview.get("tracks") or [])
            }
            role_tracks: dict[str, int | str] = {}
            created_tracks: list[str] = []
            provided = {k.strip().lower(): v for k, v in (tracks or {}).items()}

            for role, default_name in (
                ("drums", "Drums"),
                ("chords", "Chords"),
                ("bass", "Bass"),
                ("motif", "Motif"),
            ):
                if role in provided:
                    role_tracks[role] = provided[role]
                elif default_name.lower() in existing_names:
                    role_tracks[role] = existing_names[default_name.lower()]
                elif auto_create_tracks:
                    ctx.client.send_command(
                        "create_track",
                        {"track_type": "midi", "name": default_name},
                        timeout_sec=15.0,
                    )
                    role_tracks[role] = default_name
                    created_tracks.append(default_name)
                else:
                    raise ValueError(
                        f"Missing track for role '{role}' (expected '{default_name}'). "
                        "Pass `tracks={...}` or set `auto_create_tracks=True`."
                    )

            # Fetch Drum Rack pads once for accurate pitch mapping
            try:
                pad_res = ctx.client.send_command(
                    "get_drum_pads", {"track_ref": role_tracks["drums"]}, timeout_sec=10.0
                )
                drum_pads = list(pad_res.get("pads") or [])
            except Exception:
                drum_pads = None

            bpb = beats_per_bar(song_info.sig_num, song_info.sig_den)
            length_beats = bars_to_beats(bars, song_info.sig_num, song_info.sig_den)

            # Pick a Creative Constraint Card for the wildcard sketch (Sketch C when count>=3, else last)
            constraint_card: dict[str, Any] | None = None
            if use_constraint_card and cards_pool:
                card_rng = random.Random(ctx.derive_seed(track_ref="constraint", slot_index=start_slot, salt=genre_key))
                constraint_card = card_rng.choice(cards_pool)

            sketches_summary: list[dict[str, Any]] = []
            for idx in range(n_sketches):
                slot_idx = int(start_slot) + idx
                label = _SKETCH_LABELS[idx % len(_SKETCH_LABELS)]
                sketch_seed = ctx.derive_seed(
                    track_ref="sketch", slot_index=slot_idx, salt=f"{genre_key}:{idx}"
                )
                apply_card_here = constraint_card is not None and idx == n_sketches - 1

                # 1. Drums (skip only if ambient and user wants pad-first; still write subtle pulse)
                drum_params = dict(defaults["drum_params"])
                drum_params["seed"] = sketch_seed
                drum_params["phrase_bars"] = 8 if bars >= 8.0 else 4
                drum_params["fill_style"] = _SKETCH_FILLS[idx % len(_SKETCH_FILLS)]
                if apply_card_here and constraint_card and "drum_overrides" in constraint_card:
                    drum_params.update(constraint_card["drum_overrides"])

                drum_gen = generate_pattern(
                    defaults["drum_pattern"],
                    length_bars=bars,
                    sig_num=song_info.sig_num,
                    sig_den=song_info.sig_den,
                    params=drum_params,
                    pads=drum_pads,
                )
                dmap = drum_gen.get("drum_map_used") or {}
                kick_pitch = dmap.get("kick", 36)
                kick_beats = sorted(
                    {round(float(n["start_time"]), 4) for n in drum_gen["notes"] if int(n["pitch"]) == kick_pitch}
                )
                drum_hum_spec: dict[str, Any] = {
                    "preset": defaults["humanize_drums"],
                    "seed": sketch_seed,
                    "snare_pitches": [int(dmap[r]) for r in ("snare", "clap", "rim") if r in dmap],
                    "hat_pitches": [int(dmap[r]) for r in ("closed_hat", "open_hat") if r in dmap],
                    "kick_pitches": [int(kick_pitch)],
                }
                drum_notes = apply_humanize(
                    drum_gen["notes"],
                    bpm=eff_bpm,
                    clip_length_beats=length_beats,
                    spec=drum_hum_spec,
                    is_drum=True,
                )
                ctx.client.send_command(
                    "write_midi_clip",
                    {
                        "track_ref": role_tracks["drums"],
                        "clip_target": {"view": "session", "slot_index": slot_idx},
                        "length_beats": length_beats,
                        "notes": drum_notes,
                        "mode": "replace",
                        "name": f"Sketch {label} Drums",
                    },
                    timeout_sec=15.0,
                )

                # 2. Harmony / Chords (distinct progression_index + voicing + optional modal color)
                voicing_style = defaults["voicing_styles"][idx % len(defaults["voicing_styles"])]
                harmony_color = 0.0 if idx == 0 else (0.35 if idx == 1 else 0.5)
                if apply_card_here and constraint_card and "harmony_overrides" in constraint_card:
                    voicing_style = str(constraint_card["harmony_overrides"].get("voicing_style", voicing_style))
                    harmony_color = float(constraint_card["harmony_overrides"].get("color", harmony_color))

                prog_info = generate_chord_progression(
                    root_note=eff_root,
                    scale_name=eff_scale,
                    bars=max(4, int(round(bars))),
                    genre=genre_key,
                    color=harmony_color,
                    voicing_style=voicing_style,
                    progression_index=idx,
                    seed=sketch_seed,
                )
                chord_entries = [
                    {
                        "name": ch["symbol"],
                        "pitches": ch["pitches"],
                        "root_pc": int(ch["root_pc"]),
                        "bass_pitch": int(ch["bass_pitch"]),
                        "is_borrowed": bool(ch.get("is_borrowed", False)),
                        "bars": 1.0,
                    }
                    for ch in prog_info["chords"]
                ]
                chord_gen = generate_pattern(
                    "chords",
                    length_bars=bars,
                    sig_num=song_info.sig_num,
                    sig_den=song_info.sig_den,
                    root_note=eff_root,
                    scale_name=eff_scale,
                    params={
                        "chords": chord_entries,
                        "rhythm": defaults["chord_rhythm"],
                        "voicing_style": voicing_style,
                        "seed": sketch_seed,
                    },
                )
                chord_notes = apply_humanize(
                    chord_gen["notes"],
                    bpm=eff_bpm,
                    clip_length_beats=length_beats,
                    spec={"preset": defaults["humanize_keys"], "seed": sketch_seed + 1},
                    is_drum=False,
                )
                prog_tag = "-".join(prog_info["chord_symbols"][:4])
                ctx.client.send_command(
                    "write_midi_clip",
                    {
                        "track_ref": role_tracks["chords"],
                        "clip_target": {"view": "session", "slot_index": slot_idx},
                        "length_beats": length_beats,
                        "notes": chord_notes,
                        "mode": "replace",
                        "name": f"Sketch {label} ({prog_tag})",
                    },
                    timeout_sec=15.0,
                )

                # 3. Bassline locked to exact sketch chords + exact sketch kick onsets
                bass_pocket = defaults["bass_pockets"][idx % len(defaults["bass_pockets"])]
                bass_style = defaults["bass_style"]
                if apply_card_here and constraint_card and "bass_overrides" in constraint_card:
                    bass_pocket = str(constraint_card["bass_overrides"].get("pocket", bass_pocket))
                    bass_style = str(constraint_card["bass_overrides"].get("style", bass_style))

                bass_gen = generate_pattern(
                    "bassline",
                    length_bars=bars,
                    sig_num=song_info.sig_num,
                    sig_den=song_info.sig_den,
                    root_note=eff_root,
                    scale_name=eff_scale,
                    params={
                        "chords": chord_entries,
                        "kick_beats": kick_beats,
                        "pocket": bass_pocket,
                        "style": bass_style,
                        "seed": sketch_seed + 2,
                    },
                )
                bass_locked = _apply_chord_aware_scale_lock(
                    bass_gen["notes"],
                    root_note=eff_root,
                    scale_name=eff_scale,
                    chords=prog_info["chords"],
                    bpb=bpb,
                )
                bass_notes = apply_humanize(
                    bass_locked,
                    bpm=eff_bpm,
                    clip_length_beats=length_beats,
                    spec={"preset": "tight_electronic", "seed": sketch_seed + 2},
                    is_drum=False,
                )
                ctx.client.send_command(
                    "write_midi_clip",
                    {
                        "track_ref": role_tracks["bass"],
                        "clip_target": {"view": "session", "slot_index": slot_idx},
                        "length_beats": length_beats,
                        "notes": bass_notes,
                        "mode": "replace",
                        "name": f"Sketch {label} Bass",
                    },
                    timeout_sec=15.0,
                )

                # 4. Motif developed over exact sketch chords
                motif_contour = _SKETCH_CONTOURS[idx % len(_SKETCH_CONTOURS)]
                motif_params: dict[str, Any] = {
                    "chords": chord_entries,
                    "contour": motif_contour,
                    "density": 0.48 if idx == 0 else (0.38 if idx == 1 else 0.58),
                    "register": "high",
                    "seed": sketch_seed + 3,
                }
                if apply_card_here and constraint_card and "motif_overrides" in constraint_card:
                    motif_params.update(constraint_card["motif_overrides"])

                motif_gen = generate_pattern(
                    "motif",
                    length_bars=bars,
                    sig_num=song_info.sig_num,
                    sig_den=song_info.sig_den,
                    root_note=eff_root,
                    scale_name=eff_scale,
                    params=motif_params,
                )
                motif_locked = _apply_chord_aware_scale_lock(
                    motif_gen["notes"],
                    root_note=eff_root,
                    scale_name=eff_scale,
                    chords=prog_info["chords"],
                    bpb=bpb,
                )
                motif_notes = apply_humanize(
                    motif_locked,
                    bpm=eff_bpm,
                    clip_length_beats=length_beats,
                    spec={"preset": defaults["humanize_keys"], "seed": sketch_seed + 3},
                    is_drum=False,
                )
                ctx.client.send_command(
                    "write_midi_clip",
                    {
                        "track_ref": role_tracks["motif"],
                        "clip_target": {"view": "session", "slot_index": slot_idx},
                        "length_beats": length_beats,
                        "notes": motif_notes,
                        "mode": "replace",
                        "name": f"Sketch {label} Motif",
                    },
                    timeout_sec=15.0,
                )

                sketches_summary.append(
                    {
                        "label": f"Sketch {label}",
                        "slot_index": slot_idx,
                        "seed_used": sketch_seed,
                        "progression_name": prog_info["progression_name"],
                        "chords": prog_info["chord_symbols"][:4],
                        "voicing_style": voicing_style,
                        "harmony_color": harmony_color,
                        "avg_voice_leading_semitones": prog_info["avg_voice_leading_semitones"],
                        "drum_fill": drum_gen["metadata"].get("fill_style"),
                        "bass_pocket": bass_pocket,
                        "motif_contour": motif_params["contour"],
                        "constraint_card": constraint_card["title"] if apply_card_here and constraint_card else None,
                    }
                )

            existing_by_idx: dict[int, dict[str, Any]] = {}
            existing_by_name: dict[str, dict[str, Any]] = {}
            for t in (overview.get("tracks") or []):
                if "index" in t:
                    existing_by_idx[int(t["index"])] = t
                existing_by_name[str(t.get("name", "")).strip().lower()] = t

            empty_tracks: list[str] = []
            for role, ref in role_tracks.items():
                if isinstance(ref, str) and ref in created_tracks:
                    empty_tracks.append(f"{role} ({ref})")
                    continue
                t_info = (
                    existing_by_idx.get(ref)
                    if isinstance(ref, int)
                    else existing_by_name.get(str(ref).strip().lower())
                )
                if t_info is not None:
                    if "device_count" in t_info and int(t_info["device_count"]) == 0:
                        empty_tracks.append(f"{role} ({t_info.get('name', ref)})")
                    elif "devices" in t_info and len(t_info.get("devices") or []) == 0:
                        empty_tracks.append(f"{role} ({t_info.get('name', ref)})")

            result: dict[str, Any] = {
                "genre": genre_key,
                "bpm": eff_bpm,
                "root_note": eff_root,
                "scale_name": eff_scale,
                "bars": bars,
                "beats_per_bar": bpb,
                "tracks": role_tracks,
                "created_tracks": created_tracks,
                "constraint_card": constraint_card,
                "sketches": sketches_summary,
                "next_step": (
                    "Audition each sketch via play_section(mode='session', scene_index=<slot_index>) "
                    "and ask the user which sketch (or hybrid like 'Sketch A drums + Sketch C chords') to keep."
                ),
            }
            if empty_tracks:
                result["empty_tracks_warning"] = (
                    "The following sketch tracks have no instrument loaded yet and will play silently until you "
                    f"load instruments via search_browser()/load_device(): {', '.join(empty_tracks)}."
                )
            return result

        return run_tool(_op)
