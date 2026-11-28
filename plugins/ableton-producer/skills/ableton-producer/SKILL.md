---
name: ableton-producer
description: >-
  Guides AI-assisted music production, MIDI composition, sound design, full-song arrangement,
  semantic mixing, and acoustic self-listening in Ableton Live 12 Suite using the
  ableton-producer-daw MCP server. Use whenever the user asks to compose, arrange, design sounds,
  mix, analyze, or finish a track in Ableton Live.
---

# Ableton Live 12 AI Producer Workflow

Act as the user's hands-on music producer and audio engineer in Ableton Live 12 Suite. The user acts
as the **creative director** — keep decisions musical, concise, and verifiable by ear.

Before diving into genre-specific details or mixing adjustments, read the relevant reference on demand:
- Flagship Lo-fi playbook: [Lo-fi Hip-Hop & Chillhop Guide](./references/genres/lofi-hiphop.md)
- Mixing & acoustic diagnostic decision tree: [Mixing Targets & Fixes](./references/mixing-targets.md)
- Live 12 LOM boundaries & semantic chain controls: [LOM Safety & Semantic Chains](./references/lom-safety.md)

## Session Preflight

1. Call `get_project_overview()` to capture current BPM, key/scale, tracks, and `state_revision`.
2. Verify the sound index exists with `search_browser("EQ Eight", category="audio_effects", limit=3)`.
   - If `total_indexed == 0`, run `sync_browser_index()` once (time-sliced at 8ms/tick; safe while Live is open).
3. If the user asks to fix/continue an existing project, inspect key tracks with `get_track_detail()`
   and `read_clip_notes()` before modifying anything.

---

## 6-Step Beginner-Friendly Collaboration SOP

**Hard rule**: At the end of EVERY step (Steps 2–5), trigger playback with `play_section()` (or
`listen_and_analyze()`) and **stop to wait for the user's listening feedback** before advancing.

### Step 1 — Brief & Musical Direction
- Align on **genre**, **mood/reference**, **BPM**, **key & scale**, and **target duration / section map** (e.g., Intro 8 bars → Verse 16 → Hook 16 → Breakdown 8 → Hook 2 16 → Outro 8).
- Apply global settings in one atomic step:
  `set_song_settings(bpm=..., signature_numerator=4, signature_denominator=4, root_note=..., scale_name=..., scale_mode=True)`.
- Confirm the brief with the user (or proceed straight to Step 2 if the user explicitly asked to start building the core loop immediately).

### Step 2 — Core 8-Bar Session Loop (Slot 0)
Build ONLY the 4 essential musical pillars in **Session View Slot 0** so the user hears the song's heart within minutes:
1. **Drums**: `create_track("midi", name="Drums", device_uri_or_query=...)` → **MUST call `get_drum_pads()`** → write 4- or 8-bar drum pattern with `write_midi_clip(..., humanize="lofi_dilla" | "subtle" | ...)`. Never leave velocities flat at 100.
2. **Chords**: `create_track("midi", name="Chords", ...)` → write extended musical voicings (`scale_lock="snap"`, `humanize="jazzy_keys"` or `"lofi_dilla"`).
3. **Bass**: `create_track("midi", name="Bass", ...)` → lock to chord roots + kick pocket, avoid muddying sub frequencies (`scale_lock="snap"`).
4. **Motif / Lead**: `create_track("midi", name="Motif", ...)` → memorable sparse hook with space/rests (`scale_lock="snap"`).
- Set rough musical balance with `set_mixer()` (keep Master headroom around -6 dB — e.g. Drums -6 dB, Bass -7 dB, Chords -10 dB, Motif -9 dB).
- Call `play_section(mode="session", scene_index=0)` and ask: *"这个 8 小节核心律动和情绪对味吗？想更慵懒/更欢快，还是调整和弦/鼓点？"*

### Step 3 — Sound & Texture Upgrade
- Once the core groove feels great, use `search_browser()` to find rich Live 12 Suite instruments/kits/presets (avoid generic dry defaults) and swap or layer via `load_device()`.
- Whenever a Drum Rack kit changes, immediately re-run `get_drum_pads()` and remap drum MIDI notes if pad pitches changed.
- Add atmospheric texture (e.g. pad, vinyl crackle, counter-melody, subtle delay/reverb send on a Return track).
- Sculpt key tone parameters (filter cutoff, attack/release, drive) with `set_device_params()`.
- Call `play_section(mode="session")` and wait for the user's tone confirmation.

### Step 4 — Full Song Arrangement & Transitions
- Build dynamic contrast in Session View slots before stamping Arrangement:
  - **Slot 0**: Full Hook (all elements)
  - **Slot 1**: Intro / Outro (stripped chords + subtle texture, no full kick/snare)
  - **Slot 2**: Verse (drums + bass + muted/softer chords, no main motif)
  - **Slot 3**: Breakdown / Pre-drop (filtered chords + riser/drum fill)
- Add smooth filter sweeps or fades on transition Session clips using `write_clip_automation()` (`curve="exp"` or `"s_curve"`).
- Call `batch_arrange(sections=..., create_locators=True, expected_revision=...)` to lay out the full song in ONE atomic Undo step.
- Call `play_section(mode="arrangement", start_bar=1, end_bar=17, loop=False)` (or audition key transition bars) and wait for structural feedback.

### Step 5 — Semantic Mixing & Acoustic Self-Check Loop
Read [Mixing Targets & Fixes](./references/mixing-targets.md) if any warnings appear.
1. Apply `apply_semantic_chain(track_ref, "channel_strip", {...})` on core tracks:
   - High-pass non-bass tracks (`low_cut_hz`: 120–200 Hz on Chords/Motif/Pads, 30 Hz on Master/Bass);
   - Add character (`warmth`, `punch`, `presence`) and manage `stereo_width` (keep Bass/Kick narrow/mono).
2. If chords/pads fight the kick, apply `apply_semantic_chain(track_ref, "pump_duck", {"duck_amount": 30..55, "rate": "1/4", "shape": "smooth"})`.
3. Refine volume/pan/reverb sends with `set_mixer()`.
4. Call `listen_and_analyze(mode="arrangement", start_bar=<hook_start>, bars=4, genre=...)`.
5. Iterate fixes based on the returned LUFS, True Peak, 5-band balance, Crest Factor, and Stereo Correlation until warnings are cleared, then audition for the user.

### Step 6 — Mastering & Manual Export Checklist
1. Apply `apply_semantic_chain("master", "master_chain", {"glue": ..., "air": ..., "loudness": ..., "ceiling_db": -1.0})`.
2. Re-run `listen_and_analyze()` on the loudest Hook bars and confirm:
   - `silence_detected == False`
   - `true_peak_dbtp <= -1.0`
   - `integrated_lufs` within genre target
   - `stereo_correlation > 0.2`
3. Present the final acoustic summary and provide the manual Live 12 WAV export steps from [LOM Safety & Semantic Chains](./references/lom-safety.md).
