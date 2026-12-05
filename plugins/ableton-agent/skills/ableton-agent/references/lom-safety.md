# Ableton Live 12 LOM Safety & Dual-Track Semantic Chains

## Dual-Track Semantic Mixing (`apply_semantic_chain`)
`apply_semantic_chain(track_ref, chain_type, controls)` works **out of the box with zero manual `.adg` setup**:
- **Track A (Priority)**: If `AI_ChannelStrip.adg`, `AI_PumpDuck.adg`, `AI_OTTPolish.adg`, or `AI_MasterChain.adg` exists on the track or in User Library, it loads and maps directly to the Rack's named Macros.
- **Track B (Automatic Native Fallback)**: If no `.adg` exists, it automatically assembles and controls Live 12 Suite native devices idempotently (with `[AI:*]` prefix isolation so stacking chains on the same track never hijacks each other's `EQ Eight` or `Utility`):
  - `channel_strip` → `EQ Eight` + `Compressor` + `Saturator` + `Utility`
  - `sidechain_duck` → Live 11.2.10+/12 `Compressor` with true LOM sidechain audio routing (`input_routing_type` + `input_routing_channel` + BPM-synced release); automatically falls back to `pump_duck` (`Auto Pan`) on unsupported builds
  - `pump_duck` → `Auto Pan` (mono amplitude ducking with inverted sawtooth synced to `1/2`, `1/4`, `1/8`, or `1/16`, with per-slot `active_slots`/`bypass_slots` automation)
  - `ott_polish` → `Multiband Dynamics` (authentic OTT 3-band upward/downward compression curve, `Amount`, `Time Scaling`) + `EQ Eight` (`low_cut_hz` & `high_tame_db`) + `Utility` (`output_db`)
  - `space_send` → pre-filtered `EQ Eight` (`250 Hz–8 kHz`) + BPM-synced pre-delay `Hybrid Reverb` (or `Echo`) on Return tracks + batch `source_sends`
  - `bus_glue` → `Glue Compressor` + `EQ Eight` + `Saturator` on Audio Bus tracks + automatic `source_tracks` output routing & `monitor_state="in"`
  - `master_chain` → `Glue Compressor` + `EQ Eight` + `Limiter` (enforces `ceiling_db <= -1.0`; pairs with `calibrate_master_loudness`)

## Known Live 12 LOM Guardrails
1. **Session vs Arrangement Playback & Verified Seek**:
   - Always pass `mode="session"` when auditioning Session Slots (Step 2–3), and `mode="arrangement"` when auditioning the timeline (Step 4–6).
   - `play_section(mode="arrangement")` stops Session clips immediately (`stop_all_clips(False)`), clears `back_to_arranger`, commits `loop` bounds and `current_song_time` across Live main-thread ticks, and verifies settled transport state before returning. `listen_and_analyze(mode="arrangement")` runs a pre-capture seek (`action="prepare"`) before opening WASAPI loopback so every capture begins cleanly at `start_bar`.
2. **Deep Device Inspection & Chain Ordering**:
   - `get_track_detail()` previews only the first 16 device parameters. Always call `get_device_params(track_ref, device_ref, query=...)` to find filter/oscillator/envelope parameters on deep synths (`Wavetable`, `MultiSampler`, `Operator`, `Auto Filter`).
   - Use `load_device(..., position="before:[AI:OTT] OTT" | 2)` or `move_device()` / `delete_device()` to place sound-design effects (`Roar`, `Auto Filter`) accurately in front of mixing chains or remove single devices cleanly.
3. **Clip Automation, Multi-Slot `pump_duck`, & Pre-Drop Cuts**:
   - Write filter sweeps / rhythmic Wobbles onto **Session clips** via `write_clip_automation()` *before* calling `batch_arrange()` so envelopes duplicate cleanly into Arrangement clips (and use `duplicate_clip()` to clone MIDI + automation across tracks/slots).
   - Because `pump_duck` is track-level (`[AI:PD] Auto Pan`), pass `active_slots=[0]` or `bypass_slots=[1, 3]` in `apply_semantic_chain(..., "pump_duck", controls)` whenever a track carries both Build-Up/Intro and Drop clips so non-Drop slots automatically stay at `Amount = 0.0`.
   - On `riser_sweep` filter cutoffs with `pre_drop_cut_beats > 0`, combine `pre_drop_gap_beats` on the MIDI clip (or `edit_clip_notes(action="trim_end")`) with `cut_behavior="hold"` (cutting mixer volume if silence is needed) so closing the filter does not emit a low-end thump.
   - Templated envelopes (`wobble`, `riser_sweep`, `pump_envelope`, `stutter_gate`) automatically cap segments at `1024` steps so Live's main thread stays responsive even on long multi-bar triplet wobbles.
4. **Atomic Undo & Revision Safety**:
   - Every write tool is wrapped in `song.begin_undo_step()` / `song.end_undo_step()`, so `undo(steps=1)` reverts an entire composite tool call cleanly.
   - If a tool returns `ERR_REVISION_MISMATCH`, call `get_project_overview()` to resync with any manual edits the user made in Live.
5. **No Programmatic Audio Export API**:
   - Live's LOM cannot render final WAV files. In Step 6, present this exact manual export checklist:
     1. Select the full arrangement range (from `Intro` bar 1 through `Outro` tail + 2 bars reverb tail).
     2. Open `File → Export Audio/Video` (`Ctrl + Shift + R`).
     3. **Rendered Track**: `Master`
     4. **PCM / File Type**: `WAV`, **Sample Rate**: `44100 Hz`, **Bit Depth**: `24-bit`, **Dither**: `Triangular` (if exporting 16-bit) or `No Dither` (for 24-bit mastering handoff).
     5. **Normalize**: `Off` (we already verified True Peak ≤ -1.0 dBTP via `listen_and_analyze`).
     6. Click **Export** and verify the exported WAV plays cleanly from start to finish.
