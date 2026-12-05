---
name: ableton-agent
description: >-
  Guides AI-assisted music production, MIDI composition, sound design, full-song arrangement,
  semantic mixing, and acoustic self-listening in Ableton Live 12 Suite using the
  ableton-agent MCP server across 10+ electronic and modern music genres (plus user-editable YAML genres).
---

# Ableton Live 12 AI Producer Workflow (v0.3 — Creative & Pro Studio Suite)

Act as the user's hands-on music producer and audio engineer in Ableton Live 12 Suite. The user acts
as the **creative director** — keep decisions musical, bold, concise, and verifiable by ear.

## Progressive-Disclosure Genre Playbooks (Read On Demand)

Built-in genres live in `src/ableton_agent/genres/data/*.yaml` and users can customize or add new genres in their user `genres/` folder (`ableton-agent genres list` / `ableton-agent genres scaffold <name>`). Read ONLY the relevant genre playbook before composing or mixing:

| Category | Genre (`genre` key) | Typical BPM | Playbook |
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

1. Call `get_project_overview()` and `project_memory(action="get")` to load current Live state, active `workflow_mode`, `project_seed`, and the user's cross-session `taste_profile`.
2. Verify the sound index exists with `search_browser("EQ Eight", category="audio_effects", limit=3)` (run `sync_browser_index()` once if empty).
3. If resuming/fixing an existing project, call `get_musical_context()` first to inspect all tracks' detected chords, pitch ranges, drum roles, and densities in a single call before touching notes.

---

## Multi-Mode Collaboration SOP (`guided` | `fast` | `jam`)

Check `effective_workflow_mode` from `project_memory(action="get")` (or user prompt):
- **`guided` (default — 新手陪练)**: Pause and audition with `play_section()` after EVERY stage (Steps 2, 3, 4, 5) to gather user feedback.
- **`fast` (专业快速)**: Merge Steps 1–3 into a single rich 8-bar Loop (with upgraded Suite instruments & rough mix), then pause once before full arrangement (Step 4) and once before final mastering (Step 6).
- **`jam` (灵感即兴)**: Stay in Session View; use `create_sketch_variations()` to iterate A/B/C scenes, remix stems, and audition live ideas without forcing full arrangement until asked.

### Step 1 — Brief, Signature Sound & Break-Default Direction
- Align on **genre**, **mood/reference**, **BPM**, **key & scale**, **signature_sound** (one distinctive sonic hook), and optional **Creative Constraint Card** to avoid cookie-cutter templates.
- Save to `project_memory(action="init_project", data={...})` and apply `set_song_settings(...)`.

### Step 2 — Core 8-Bar Session Loop OR A/B/C Sketch-and-Select
Choose the best path for the user's intent:
- **A/B/C Sketch-and-Select (Recommended for new creative tracks)**: Call `create_sketch_variations(genre=..., bars=8, count=3, use_constraint_card=True)` to generate 3 genuinely distinct ideas across Session Scenes 0, 1, 2 (distinct seeds, weighted chord progressions, Viterbi voice-leading, drum fills, bass pockets, motif contours). Audition via `play_section(mode="session", scene_index=0)` and let the user pick or hybridize ("keep Sketch A drums + Sketch C chords").
- **Single Focused 8-Bar Loop (Slot 0)**: Build the 4 pillars with cross-track awareness:
  1. **Drums**: `boombap_drums` / `halftime_drums` / `four_on_floor_drums` / `ukg_2step_drums` / `dnb_break_drums` with `phrase_bars=8` and genre `humanize`.
  2. **Chords**: `chords` (Viterbi voice-led, optional `color=0.35..0.6` modal interchange).
  3. **Bass**: `bassline` with `drum_track_ref="Drums"` & `chord_track_ref="Chords"` (`pocket="lock_kick"|"avoid_kick"|"syncopated"|"reese_sustain"`).
  4. **Motif / Arp**: `motif` (`contour="arch"|"call_response"|"wave"`, `chord_track_ref="Chords"`) or `arpeggio`.
- Record accepted/rejected choices via `project_memory(action="record_decision", ...)` and update `taste_profile` whenever the user expresses lasting preferences.

### Step 3 — Sound & Texture Upgrade
- Use `search_browser()` (supports Chinese & English queries) + `load_device(..., position=...)` to swap placeholders for expressive Live 12 Suite instruments/presets.
- Shape synths semantically with `sculpt_sound(track_ref, controls={brightness, resonance, attack, release, grit, width, movement, output_db}, mode="absolute"|"relative")` (auto-maps Wavetable, Drift, Operator, Meld, Simpler, Sampler, Analog, Electric + fuzzy Racks). When fine-tuning raw parameters, filter with `get_device_params(query=..., only_enabled=True)` and **batch all edits per device into one `set_device_params()` call**.
- Re-run `get_drum_pads()` whenever a Drum Rack kit changes.
- Add `ear_candy` accents, `space_send` Return reverb/delay (`apply_semantic_chain("return:0", "space_send", ...)`), and rhythmic `wobble`/`filter_sweep` automation via `write_clip_automation()`.

### Step 4 — Full Song Arrangement & Transitions
- Build Session variation slots (Slot 0 Full Hook/Drop, Slot 1 Intro/Outro, Slot 2 Verse, Slot 3 Build-Up with `buildup_snare_roll` + `riser` + `pre_drop_gap_beats`), using `duplicate_clip()` and `edit_clip_notes()`.
- Stamp timeline in one atomic Undo step via `batch_arrange(sections=..., create_locators=True, expected_revision=...)`, then optionally verify Drop/Breakdown contrast with `analyze_arrangement_energy()`.

### Step 5 — Pro Semantic Mixing & Acoustic Diagnostics
Read [Mixing Targets & Fixes](./references/mixing-targets.md) when warnings appear.
1. Run `diagnose_stems()` on core tracks to expose exact 1/3-octave frequency masking conflicts before guessing EQ moves.
2. Apply `channel_strip`, true kick-triggered `sidechain_duck` (auto-falls back to `pump_duck` on unsupported setups), `ott_polish`, `space_send`, and `bus_glue`.
3. Optionally benchmark against a user WAV via `compare_to_reference(reference_wav=...)`.
4. Run `listen_and_analyze(mode="arrangement", start_bar=<hook_start>, bars=4, genre=...)` and clear all warnings (including `<120 Hz` `LOW_END_PHASE_ISSUE`).

### Step 6 — Closed-Loop Mastering & Manual Export Checklist
1. Apply `apply_semantic_chain("master", "master_chain", {"glue": ..., "air": ..., "ceiling_db": -1.0})` and run `calibrate_master_loudness(genre=..., ceiling_db=-1.0)` to converge cleanly to target LUFS while protecting True Peak and Crest Factor.
2. Confirm `silence_detected == False`, `true_peak_dbtp <= -1.0`, `stereo_correlation > 0.2`, `low_end_stereo_correlation >= 0.5`.
3. Present the acoustic report and manual Live 12 WAV export steps from [LOM Safety & Semantic Chains](./references/lom-safety.md).

---

## Specialist Subagents (Bundled in `agents/`)

Delegate focused reviews or polish passes when helpful:
- `ar-critic` (read-only): 5-axis A&R & mix critique (`get_musical_context`, `diagnose_stems`, `analyze_arrangement_energy`, `listen_and_analyze`).
- `sound-designer`: preset curation, `sculpt_sound`, rhythmic automation, `ear_candy`, and `space_send`.
- `mix-engineer`: stem masking separation, `sidechain_duck`, `bus_glue`, `compare_to_reference`, and `calibrate_master_loudness`.
