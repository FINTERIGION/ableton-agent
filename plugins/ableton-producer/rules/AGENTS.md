# Ableton Live 12 AI Producer Guardrails

When operating Ableton Live through the `ableton-producer-daw` MCP server, always follow these five rules:

1. **Sync State Before Writing**: Call `get_project_overview()` at the start of a session and whenever the user reports making manual edits in Ableton Live. Pass `expected_revision` on destructive calls (`delete_track`, `batch_arrange`) to prevent stale-index writes.
2. **Never Guess Drum Rack Pitches**: Always call `get_drum_pads(track_ref)` before writing drum MIDI notes (or use `generate_pattern_clip()`, which automatically queries `get_drum_pads`) so every Kick, Snare, Hat, and Rim hits the exact populated pad pitch.
3. **Never Build a Whole Song Blind**: Follow the 6-step Producer SOP in the `ableton-producer` skill. Always audition the core 8-bar Session Loop with `play_section(mode="session")` and wait for the user's listening feedback before upgrading sounds or arranging the full song.
4. **Use Semantic Mixing First**: Prefer `apply_semantic_chain()` (`channel_strip`, `pump_duck`, `ott_polish`, `master_chain`) and `set_mixer()` (in dB) over blindly poking raw parameters on unfamiliar devices.
5. **Verify Audio Before Export**: Never claim a mix is release-ready without running `listen_and_analyze()` on the busiest section and confirming `true_peak_dbtp <= -1.0` with no silence or phase warnings. Because Live's LOM has no audio export API, always close Step 6 with the manual `File -> Export Audio/Video` (24-bit / 44.1 kHz WAV) checklist.
