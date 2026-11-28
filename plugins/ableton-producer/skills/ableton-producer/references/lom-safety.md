# Ableton Live 12 LOM Safety & Dual-Track Semantic Chains

## Dual-Track Semantic Mixing (`apply_semantic_chain`)
`apply_semantic_chain(track_ref, chain_type, controls)` works **out of the box with zero manual `.adg` setup**:
- **Track A (Priority)**: If `AI_ChannelStrip.adg`, `AI_PumpDuck.adg`, or `AI_MasterChain.adg` exists on the track or in User Library, it loads and maps directly to the Rack's named Macros.
- **Track B (Automatic Native Fallback)**: If no `.adg` exists, it automatically assembles and controls Live 12 Suite native devices idempotently:
  - `channel_strip` → `EQ Eight` + `Compressor` + `Saturator` + `Utility`
  - `pump_duck` → `Auto Pan` (mono amplitude ducking with inverted sawtooth synced to `1/4` or `1/8`, cleanly replacing restricted LOM sidechain routing)
  - `master_chain` → `Glue Compressor` + `EQ Eight` + `Limiter` (enforces `ceiling_db <= -1.0`)

## Known Live 12 LOM Guardrails
1. **Session vs Arrangement Playback**:
   - Always pass `mode="session"` when auditioning Session Slots (Step 2–3), and `mode="arrangement"` when auditioning the timeline (Step 4–6). `play_section(mode="arrangement")` automatically stops Session clips and clears `back_to_arranger` so Arrangement is audible.
2. **Clip Automation**:
   - Write filter sweeps / fades onto **Session clips** via `write_clip_automation()` *before* calling `batch_arrange()` so the envelopes duplicate cleanly into Arrangement clips.
3. **Atomic Undo & Revision Safety**:
   - Every write tool is wrapped in `song.begin_undo_step()` / `song.end_undo_step()`, so `undo(steps=1)` reverts an entire composite tool call cleanly.
   - If a tool returns `ERR_REVISION_MISMATCH`, call `get_project_overview()` to resync with any manual edits the user made in Live.
4. **No Programmatic Audio Export API**:
   - Live's LOM cannot render final WAV files. In Step 6, present this exact manual export checklist:
     1. Select the full arrangement range (from `Intro` bar 1 through `Outro` tail + 2 bars reverb tail).
     2. Open `File → Export Audio/Video` (`Ctrl + Shift + R`).
     3. **Rendered Track**: `Master`
     4. **PCM / File Type**: `WAV`, **Sample Rate**: `44100 Hz`, **Bit Depth**: `24-bit`, **Dither**: `Triangular` (if exporting 16-bit) or `No Dither` (for 24-bit mastering handoff).
     5. **Normalize**: `Off` (we already verified True Peak ≤ -1.0 dBTP via `listen_and_analyze`).
     6. Click **Export** and verify the exported WAV plays cleanly from start to finish.
