"""Cross-host MCP Prompts mirroring the multi-mode Ableton Producer SOP (for Claude Desktop / Codex)."""

from __future__ import annotations

from ableton_agent.mcp_server.context import MCPServer


def register_producer_prompts(mcp: MCPServer) -> None:
    @mcp.prompt()
    def producer_step1_brief(
        genre: str = "Lo-fi Hip-Hop",
        mood: str = "warm, nostalgic, late-night",
        workflow_mode: str = "guided",
    ) -> str:
        """Step 1: Sync project/memory, pick workflow mode (guided|fast|jam), align brief & signature sound."""
        return (
            f"You are my Ableton Live 12 AI Producer. Starting a {genre} track (mood: {mood}, mode: {workflow_mode}):\n"
            "1. Call `get_project_overview()` and `project_memory(action='get')` (plus `get_musical_context()` if clips exist).\n"
            "2. Check the browser index via `search_browser('EQ Eight')`; run `sync_browser_index()` if empty.\n"
            "3. Propose BPM, key/scale, section map, one signature sound, and save to `project_memory(action='init_project')`.\n"
            "4. Apply `set_song_settings()` once confirmed (or proceed straight into Step 2 in `fast` mode)."
        )

    @mcp.prompt()
    def producer_step2_core_loop(genre: str = "lofi_hiphop", bars: int = 8, sketches: int = 3) -> str:
        """Step 2: Generate A/B/C sketches or a tight 4-pillar core loop and audition for feedback."""
        return (
            f"Proceed to Step 2 ({genre}, {bars} bars):\n"
            f"- For fresh creative exploration, call `create_sketch_variations(genre='{genre}', bars={bars}, count={sketches})` "
            "to populate Session Scenes 0..2 with distinct seeds, chord progressions, voice-leading, drum fills, and bass pockets.\n"
            "- Or build a focused 4-track Slot 0 loop using `generate_pattern_clip` (`boombap_drums`/`halftime_drums`/`four_on_floor_drums`, "
            "voice-led `chords`, kick-locked `bassline` with `drum_track_ref`, and chord-locked `motif`).\n"
            "Audition with `play_section(mode='session', scene_index=0)` and ask which direction or hybrid I prefer."
        )

    @mcp.prompt()
    def producer_step3_upgrade_sounds() -> str:
        """Step 3: Upgrade stock placeholders, dial space sends, and add expressive automation."""
        return (
            "Proceed to Step 3: Sound Design & Texture Upgrade.\n"
            "1. Use `search_browser` and `load_device(..., position=...)` to swap placeholders for rich Live 12 Suite sounds.\n"
            "2. Re-check `get_drum_pads` if Drum Racks change; inspect deep synth params with `get_device_params(query=...)`.\n"
            "3. Add `space_send` Return FX (`apply_semantic_chain('return:0', 'space_send', ...)`), `ear_candy` accents, and `wobble`/`filter_sweep` automation.\n"
            "4. Audition with `play_section(mode='session')` and wait for tone feedback (in `guided` mode)."
        )

    @mcp.prompt()
    def producer_step4_arrange_song() -> str:
        """Step 4: Create Session variation clips, build transitions, and stamp full Arrangement."""
        return (
            "Proceed to Step 4: Full Song Arrangement & Transitions.\n"
            "1. Build Intro/Verse/Build-Up variation clips (`duplicate_clip`, `edit_clip_notes`, `buildup_snare_roll`, `riser`, `riser_sweep`).\n"
            "2. Stamp the full timeline & locators atomically via `batch_arrange(..., expected_revision=...)`.\n"
            "3. Audition key transitions with `play_section(mode='arrangement', start_bar=1)` and wait for structural feedback."
        )

    @mcp.prompt()
    def producer_step5_mix_and_listen(genre: str = "lofi_hiphop") -> str:
        """Step 5: Diagnose stem masking, apply true sidechain & semantic chains, and iterate via WASAPI."""
        return (
            f"Proceed to Step 5: Pro Mixing & Self-Listening (genre='{genre}').\n"
            "1. Run `diagnose_stems(mode='arrangement', genre=...)` to find 1/3-octave frequency clashes.\n"
            "2. Apply `channel_strip`, `sidechain_duck` (true kick-triggered Compressor with `pump_duck` fallback), `ott_polish`, `space_send`, and `bus_glue`.\n"
            "3. Refine balances via `set_mixer`, optionally run `compare_to_reference`, then verify with `listen_and_analyze` until all warnings clear."
        )

    @mcp.prompt()
    def producer_step6_master_export(genre: str = "lofi_hiphop") -> str:
        """Step 6: Closed-loop master loudness calibration and release WAV export checklist."""
        return (
            f"Proceed to Step 6: Mastering & Export (genre='{genre}').\n"
            "1. Apply `master_chain` (`ceiling_db=-1.0`) and run `calibrate_master_loudness(genre=..., ceiling_db=-1.0)`.\n"
            "2. Verify `true_peak_dbtp <= -1.0`, target LUFS, `stereo_correlation > 0.2`, `low_end_stereo_correlation >= 0.5`, and zero warnings.\n"
            "3. Present the acoustic report and manual Live 12 `File -> Export Audio/Video` (24-bit / 44.1 kHz WAV, Normalize Off) checklist."
        )
