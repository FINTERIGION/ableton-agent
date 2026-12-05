# Ableton Agent

An **Ableton Live** AI music producer & mixing suite built for **Antigravity** and MCP clients.

## Features

- **Real-Time AI Ears**. Zero-cable loopback analysis catches stem masking, phase issues, and energy dips, with built-in reference track matching.
- **Pro Mixing & Mastering**. True sidechain ducking, semantic FX chains, sound sculpting, and automated LUFS loudness calibration.
- **Custom Genres & Taste Memory**. Tweak or add genres via simple YAML files, with cross-session memory that adapts to your style.
- **Built-In Specialist Crew**. Produce in Guided, Fast, or Jam mode with dedicated Sound Designer, Mix Engineer, and A&R Critic subagents.

## Quick Start (Ableton Live 12.1+ Suite on Windows)

```powershell
# 1. Install dependencies
uv sync

# 2. Deploy Live 12 Remote Script + Antigravity global plugin
uv run ableton-agent install --all

# 3. Enable once in Ableton Live 12
#    Settings -> Link, Tempo & MIDI -> Control Surface -> AbletonAgent (Input/Output: None)

# 4. Verify end-to-end health (Live TCP handshake, Remote Script sync, WASAPI loopback, Plugin)
uv run ableton-agent doctor
```

## Multi-Host Setup (Codex / Claude Desktop / Claude Code)

```powershell
uv run ableton-agent hosts-config
```

See [docs/MULTI_HOST_SETUP.md](docs/MULTI_HOST_SETUP.md) for host-specific details and [presets/README.md](presets/README.md) for optional `.adg` Macro Rack specs.
