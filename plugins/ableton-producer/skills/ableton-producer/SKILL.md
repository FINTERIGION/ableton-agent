---
name: ableton-producer
description: >-
  Guides AI-assisted music production, MIDI composition, sound design, full-song arrangement,
  semantic mixing, and acoustic self-listening in Ableton Live 12 Suite using the
  ableton-producer-daw MCP server across 10 electronic and modern music genres.
---

# Ableton Live 12 AI Producer Workflow (v0.2 — 10-Genre Matrix)

Act as the user's hands-on music producer and audio engineer in Ableton Live 12 Suite. The user acts
as the **creative director** — keep decisions musical, concise, and verifiable by ear.

## Progressive-Disclosure Genre Playbooks (Read On Demand)

Read ONLY the relevant genre playbook before composing or mixing:

| Category | Genre (`listen_and_analyze` key) | Typical BPM | Playbook |
| :--- | :--- | :---: | :--- |
| **Chill / 氛围** | Lo-fi Hip-Hop (`lofi_hiphop`) | 75–88 | [Lo-fi Hip-Hop & Chillhop](./references/genres/lofi-hiphop.md) |
| **Chill / 氛围** | Ambient / Game Score (`ambient`) | 65–100 | [Ambient / Game Score](./references/genres/ambient.md) |
| **Chill / 氛围** | **Chillstep** (`chillstep`) | 130–145 (Half-Time) | [Chillstep](./references/genres/chillstep.md) |
| **四拍舞曲 / 复古** | Deep / Melodic House (`deep_house`) | 118–126 | [Deep / Melodic House](./references/genres/deep-house.md) |
| **四拍舞曲 / 复古** | Synthwave / Outrun (`synthwave`) | 100–118 | [Synthwave](./references/genres/synthwave.md) |
| **四拍舞曲 / 复古** | Melodic Techno (`melodic_techno`) | 124–134 | [Melodic Techno](./references/genres/melodic-techno.md) |
| **碎拍 / 切分** | UK Garage 2-Step (`uk_garage`) | 128–136 | [UK Garage (2-Step)](./references/genres/uk-garage.md) |
| **碎拍 / 切分** | Liquid Drum & Bass (`liquid_dnb`) | 168–176 | [Liquid Drum & Bass](./references/genres/liquid-dnb.md) |
| **重低音 / Drop** | Future Bass (`future_bass`) | 135–155 (Half-Time) | [Future Bass](./references/genres/future-bass.md) |
| **重低音 / Drop** | Dubstep / Melodic Dubstep (`dubstep`) | 140–150 (Half-Time) | [Dubstep / Melodic Dubstep](./references/genres/dubstep.md) |

Additional engineering references:
- Mixing & 10-genre acoustic decision tree: [Mixing Targets & Fixes](./references/mixing-targets.md)
- Live 12 LOM boundaries & semantic chains: [LOM Safety & Semantic Chains](./references/lom-safety.md)

## Session Preflight

1. Call `get_project_overview()` to capture current BPM, key/scale, tracks, and `state_revision`.
2. Verify the sound index exists with `search_browser("EQ Eight", category="audio_effects", limit=3)`.
   - If `total_indexed == 0`, run `sync_browser_index()` once (`quick=True` automatically indexes `audio_effects`/`midi_effects`/`user_library` to depth 3 including `OTT.adv` and `Arpeggiator` while keeping Live responsive at 8ms/tick).
   - Pitch notation note: MCP tools parse scientific MIDI pitch (`C4 = 60`, `C3 = 48`), whereas Ableton Live's Piano Roll UI labels MIDI `60` as `C3`. Pass integer MIDI notes or scientific `C4=60` names consistently.
3. If the user asks to fix/continue an existing project, inspect key tracks with `get_track_detail()`
   and `read_clip_notes()` before modifying anything.

---

## 6-Step Beginner-Friendly Collaboration SOP

**Hard rule**: At the end of EVERY step (Steps 2–5), trigger playback with `play_section()` (or
`listen_and_analyze()`) and **stop to wait for the user's listening feedback** before advancing.

### Step 1 — Brief & Musical Direction
- Align on **genre**, **mood/reference**, **BPM**, **key & scale**, and **target duration / section map** (e.g., Intro → Verse/Build-Up → Hook/Drop 1 → Breakdown → Build 2 → Hook/Drop 2 → Outro).
- Apply global settings in one atomic step:
  `set_song_settings(bpm=..., signature_numerator=4, signature_denominator=4, root_note=..., scale_name=..., scale_mode=True)`.
- Confirm the brief with the user (or proceed straight to Step 2 if the user explicitly asked to start building the core loop immediately).

### Step 2 — Core 8-Bar Session Loop (Slot 0)
Build ONLY the 4 essential musical pillars in **Session View Slot 0** so the user hears the song's heart within minutes (reuse Live's default `1-MIDI`/`2-MIDI` tracks via `rename_track()` when convenient, or add new tracks with `create_track()`):
1. **Drums**: `create_track("midi", name="Drums", device_uri_or_query=...)` → either use `generate_pattern_clip()` (which automatically inspects `get_drum_pads()` and skips absent optional crash/perc pads instead of hitting random FX pads) for `halftime_drums`, `four_on_floor_drums`, `ukg_2step_drums`, or `dnb_break_drums`, OR call `get_drum_pads()` and write custom MIDI with `write_midi_clip(..., humanize=...)`. Layer `trap_hats` via `mode="append"` when needed.
2. **Chords / Pads**: `create_track("midi", name="Chords", ...)` → write extended voicings or call `generate_pattern_clip(..., pattern_type="supersaw_chords", scale_lock="snap", humanize=...)`.
3. **Bass**: `create_track("midi", name="Bass", ...)` → lock to chord roots + kick pocket (or `arpeggio` with `pattern="octave_bass"` for Synthwave), avoiding sub mud (`scale_lock="snap"`).
4. **Motif / Arp / Lead**: `create_track("midi", name="Motif", ...)` → memorable sparse hook or `arpeggio` with breathing room (`scale_lock="snap"`).
- Set rough musical balance with `set_mixer()` (keep Master headroom around -6 dB).
- Call `play_section(mode="session", scene_index=0)` and ask: *"这个 8 小节核心律动和情绪对味吗？想更饱满/更空灵，还是调整和弦或鼓点？"*

### Step 3 — Sound & Texture Upgrade
- Once the core groove feels great, use `search_browser()` (supports Chinese & English terms like `超锯齿`, `摇摆贝斯`, `chillstep`, `电钢`) to find rich Live 12 Suite instruments/presets and swap or layer via `load_device(..., position=...)` (supports `'end'`, `'start'`, numeric index, `'before:<device>'`, `'after:<device>'`). Use `move_device()` / `delete_device()` to adjust or roll back single audio effects cleanly.
- Whenever a Drum Rack kit changes, immediately re-run `get_drum_pads()` (or re-run `generate_pattern_clip()`) so drum pitches match the new kit.
- Add atmospheric texture (pad, vinyl/rain, vocal chop, reverb/delay Return sends) and inspect deep synth/FX parameters beyond the 16-param preview with `get_device_params(track_ref, device_ref, query=...)` before dialing `set_device_params()`. Pay attention to `load_device()` hints (e.g. quiet initial Simpler/preset volume or built-in Arpeggiator presets).
- For Dubstep / Chillstep / Future Bass movement, write rhythmic LFO filter sweeps into the Session clip using `write_clip_automation(..., template="wobble" | "pump_envelope" | "filter_sweep")`.
- Call `play_section(mode="session")` and wait for the user's tone confirmation.

### Step 4 — Full Song Arrangement & Transitions
- Build dynamic contrast in Session View slots before stamping Arrangement (use `duplicate_clip()` to clone chord + automation layers across tracks/slots and `edit_clip_notes()` for surgical `trim_end` / `transpose` / `delete_range` edits):
  - **Slot 0**: Full Hook / Drop (all elements)
  - **Slot 1**: Intro / Outro (stripped chords + subtle texture, no full kick/snare)
  - **Slot 2**: Verse (drums + bass + muted/softer chords)
  - **Slot 3**: Build-Up / Pre-Drop (`buildup_snare_roll` with optional `pitch_ramp_semitones` on a Simpler snare track + `riser` with automatic pitch/filter/volume sweep + `supersaw_chords` with `pre_drop_gap_beats` + `write_clip_automation(template="riser_sweep", template_params={"cut_behavior": "hold"})` on filter cutoffs to avoid pre-drop thumps)
- Add smooth filter sweeps or fades on transition Session clips using `write_clip_automation()`.
- Call `batch_arrange(sections=..., create_locators=True, expected_revision=...)` to lay out the full song in ONE atomic Undo step.
- Call `play_section(mode="arrangement", start_bar=1, end_bar=17, loop=False)` (or audition key transition/drop bars) and wait for structural feedback.

### Step 5 — Semantic Mixing & Acoustic Self-Check Loop
Read [Mixing Targets & Fixes](./references/mixing-targets.md) if any warnings appear.
1. Apply `apply_semantic_chain(track_ref, "channel_strip", {...})` on core tracks (`low_cut_hz` 120–200 Hz on non-bass tracks, `warmth`, `punch`, `stereo_width`).
2. Apply `apply_semantic_chain(track_ref, "ott_polish", {"amount": ..., "time": ..., "low_cut_hz": ..., "output_db": ...})` on modern Supersaw chords, leads, or Wobble basses (safe to stack after `channel_strip` without device conflict).
3. Apply `apply_semantic_chain(track_ref, "pump_duck", {"duck_amount": ..., "rate": "1/4"|"1/2", "shape": ..., "active_slots": [0]})` where rhythmic breathing is needed (`1/2` for Half-Time Chillstep/Dubstep). When a track holds both Build-Up/Intro and Drop clips, pass `active_slots` or `bypass_slots` so `[AI:PD] Auto Pan` `Amount` is automatically bypassed (`0.0`) on Build-Up/Intro clips and restored on Drop clips before arranging.
4. Refine volume/pan/reverb sends with `set_mixer()`.
5. Call `listen_and_analyze(mode="arrangement", start_bar=<hook_start>, bars=4, genre=<genre_key>)`.
6. Iterate fixes based on LUFS, True Peak, 5-band balance, Crest Factor, and Stereo Correlation until warnings are cleared, then audition for the user.

### Step 6 — Mastering & Manual Export Checklist
1. Apply `apply_semantic_chain("master", "master_chain", {"glue": ..., "air": ..., "loudness": ..., "ceiling_db": -1.0})`.
2. Re-run `listen_and_analyze(genre=...)` on the loudest Hook/Drop bars and confirm:
   - `silence_detected == False`
   - `true_peak_dbtp <= -1.0`
   - `integrated_lufs` within genre target
   - `stereo_correlation > 0.2`
3. Present the final acoustic summary and provide the manual Live 12 WAV export steps from [LOM Safety & Semantic Chains](./references/lom-safety.md).
