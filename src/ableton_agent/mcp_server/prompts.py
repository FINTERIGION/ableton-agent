"""Cross-host MCP Prompts mirroring the 6-step Ableton Producer SOP (for Claude Desktop / Codex)."""

from __future__ import annotations

from ableton_agent.mcp_server.context import MCPServer


def register_producer_prompts(mcp: MCPServer) -> None:
    @mcp.prompt()
    def producer_step1_brief(genre: str = "Lo-fi Hip-Hop", mood: str = "warm, nostalgic, late-night") -> str:
        """Step 1: Align musical direction, BPM, key/scale, structure, and sync Ableton state."""
        return (
            f"You are my Ableton Live 12 AI Producer. We are starting a new {genre} track "
            f"(mood: {mood}). Follow Step 1 of the 6-Step Producer SOP:\n"
            "1. Call `get_project_overview()` to inspect the current Live set.\n"
            "2. Check if the browser index is populated via `search_browser('EQ Eight')`; if empty, run `sync_browser_index()`.\n"
            "3. Propose BPM, key/scale, target duration, and a clear section map (Intro/Verse/Hook/Outro) for my approval.\n"
            "4. Once I agree (or immediately if I gave concrete specs), apply `set_song_settings()` and wait for my go-ahead before Step 2."
        )

    @mcp.prompt()
    def producer_step2_core_loop(bars: int = 8) -> str:
        """Step 2: Build the core 8-bar Session Loop (Drums, Bass, Chords, Motif) and play for feedback."""
        return (
            f"Proceed to Step 2: build a tight {bars}-bar core Session Loop (Slot 0) with ONLY 4 foundational tracks:\n"
            "- Drums (load a Drum Rack, ALWAYS call `get_drum_pads` before writing drum MIDI, apply appropriate humanize preset such as `lofi_dilla`)\n"
            "- Bass (warm sub/bass following chord roots with rhythmic pocket)\n"
            "- Chords (lush extended voicings locked to song scale with `scale_lock='snap'` and strum/humanize)\n"
            "- Motif / Top Melody (memorable sparse hook with breathing room)\n"
            "When finished, call `play_section(mode='session')` and STOP to ask how the groove and vibe feel."
        )

    @mcp.prompt()
    def producer_step3_upgrade_sounds() -> str:
        """Step 3: Upgrade stock placeholders using local sound search and verify drum pad pitches."""
        return (
            "Proceed to Step 3: Texture & Sound Design Upgrade.\n"
            "1. Use `search_browser` to find high-character Live 12 Suite instruments/presets/packs fitting our genre.\n"
            "2. Replace or layer placeholders via `load_device`, re-verify Drum Rack pads with `get_drum_pads` if kits change, and dial key synth/effect parameters with `set_device_params`.\n"
            "3. Call `play_section(mode='session')` and ask for my listening feedback before full arrangement."
        )

    @mcp.prompt()
    def producer_step4_arrange_song() -> str:
        """Step 4: Create variation clips, transition automation, and stamp the full Arrangement."""
        return (
            "Proceed to Step 4: Full Song Arrangement & Transitions.\n"
            "1. Create Session clip variations (Slot 1/2: stripped intro, verse groove, full hook, breakdown) plus transition sweeps via `write_clip_automation`.\n"
            "2. Call `batch_arrange` to stamp the full timeline and create section locators in one atomic Undo step.\n"
            "3. Call `play_section(mode='arrangement', start_bar=1)` (or audition key transition bars) and wait for my structural feedback."
        )

    @mcp.prompt()
    def producer_step5_mix_and_listen(genre: str = "lofi_hiphop") -> str:
        """Step 5: Apply dual-track semantic mixing chains, balance mixer dB/pan, and run WASAPI self-listening."""
        return (
            f"Proceed to Step 5: Mixing & Acoustic Self-Check (genre='{genre}').\n"
            "1. Apply `apply_semantic_chain(..., chain_type='channel_strip', ...)` to clean low-mids (`low_cut_hz` on non-bass tracks), add warmth/punch, and manage stereo width.\n"
            "2. Apply `pump_duck` on pads/chords if rhythmic breathing is needed, and balance track volumes/pans via `set_mixer`.\n"
            "3. Run `listen_and_analyze(mode='arrangement', ...)` on the busiest Hook section.\n"
            "4. Inspect LUFS, True Peak, 5-band energy, and phase warnings; iterate fixes and re-run `listen_and_analyze` until clean, then play for my ears."
        )

    @mcp.prompt()
    def producer_step6_master_export(genre: str = "lofi_hiphop") -> str:
        """Step 6: Finalize Master Chain, verify True Peak <= -1.0 dBTP, and print manual WAV export checklist."""
        return (
            f"Proceed to Step 6: Mastering & Release Export Checklist (genre='{genre}').\n"
            "1. Apply `apply_semantic_chain('master', 'master_chain', {'glue': ..., 'air': ..., 'loudness': ..., 'ceiling_db': -1.0})`.\n"
            "2. Run `listen_and_analyze` on the loudest section to verify `true_peak_dbtp <= -1.0`, target LUFS, healthy crest factor, and zero phase/silence warnings.\n"
            "3. Present the final acoustic report and give me a clear step-by-step Ableton Live `File -> Export Audio/Video` (24-bit / 44.1 kHz WAV, Rendered Track = Master, Dither = Triangular) checklist."
        )
