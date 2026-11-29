# Ableton Live 12 AI Producer Agent (`ableton-agent`)

A clean, telemetry-free **Ableton Live** AI music production suite built for **Antigravity** (native Plugin) and cross-host MCP clients (**Codex**, **Claude Desktop**, **Claude Code**).

## Features

- **An AI Producer With Real Ears**. Captures live Ableton playback via zero-cable Windows WASAPI Loopback to analyze LUFS, True Peak, 5-band tonal balance, and stereo phase against 10 genre targets.
- **Musical Patterns & Zero-Config Semantic Mixing**. Generates Drum-Rack-aware grooves, Supersaw chords, risers, and Wobble automation, then mixes in human units (`bar`, `dB`, `Hz`) with auto-assembled Live 12 Suite chains (`channel_strip`, `ott_polish`, `pump_duck`, `master_chain`).
- **Studio-Safe & Audition-First**. Powered by an 8ms time-sliced Live 12 Remote Script with atomic `Undo` and sound search, guiding you through a 6-step, 10-genre workflow that plays back every milestone before arranging.

## Quick Start (Ableton Live 12.1+ Suite on Windows)

```powershell
# 1. Install dependencies
uv sync

# 2. Deploy Live 12 Remote Script + Antigravity global plugin
uv run ableton-agent install --all

# 3. Enable once in Ableton Live 12
#    Settings -> Tempo & MIDI -> Control Surface -> AbletonAgent (Input/Output: None)

# 4. Verify end-to-end health (Live TCP handshake, Remote Script sync, WASAPI loopback, Plugin)
uv run ableton-agent doctor
```

## Multi-Host Setup (Codex / Claude Desktop / Claude Code)

Print ready-to-paste MCP server configurations for other desktop agent hosts.

```powershell
uv run ableton-agent hosts-config
```

See [docs/MULTI_HOST_SETUP.md](docs/MULTI_HOST_SETUP.md) for host-specific details and [presets/README.md](presets/README.md) for optional `.adg` Macro Rack specs.
