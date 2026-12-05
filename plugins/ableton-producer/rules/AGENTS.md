# Ableton Live 12 AI Producer Guardrails

When operating Ableton Live through the `ableton-producer-daw` MCP server, always follow these five rules:

1. **Sync State Before Writing**: Call `get_project_overview()` (and `get_musical_context()` when resuming an existing project) plus `project_memory(action="get")` at the start of a session and whenever the user makes manual edits in Ableton Live. Pass `expected_revision` on destructive calls (`delete_track`, `batch_arrange`) to prevent stale-index writes.
2. **Never Guess Drum Rack Pitches**: Always call `get_drum_pads(track_ref)` before writing drum MIDI notes (or use `generate_pattern_clip()` / `create_sketch_variations()`, which automatically query `get_drum_pads`) so every Kick, Snare, Hat, and Rim hits the exact populated pad pitch.
3. **Respect the Active Workflow Mode (Default: `guided`)**: Follow the multi-mode Producer SOP in the `ableton-producer` skill:
   - In **`guided` mode (default)**, audition the core 8-bar Session Loop (or A/B/C sketches) with `play_section(mode="session")` and wait for user listening feedback before upgrading sounds or arranging the full song.
   - Only skip intermediate stops when the user explicitly requests **`fast`** or **`jam`** mode (or has configured `default_workflow_mode` in `project_memory` / `taste_profile.json`), and still audition before full arrangement and final mastering.
4. **Use Semantic Mixing First**: Prefer `apply_semantic_chain()` (`channel_strip`, `sidechain_duck` with automatic `pump_duck` fallback, `ott_polish`, `space_send`, `bus_glue`, `master_chain`) and `set_mixer()` (in dB) over blindly poking raw parameters on unfamiliar devices.
5. **Verify Audio Before Export**: Never claim a mix is release-ready without running `listen_and_analyze()` (and `diagnose_stems()` / `calibrate_master_loudness()` when balancing or mastering) on the busiest section and confirming `true_peak_dbtp <= -1.0`, `stereo_correlation > 0.2`, `low_end_stereo_correlation >= 0.5`, and no silence warnings. Because Live's LOM has no audio export API, always close Step 6 with the manual `File -> Export Audio/Video` (24-bit / 44.1 kHz WAV) checklist.
