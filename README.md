# Ableton Live 12 AI Producer Agent (`ableton-agent`)

A clean, telemetry-free **Ableton Live 12.1+ Suite** AI music production suite built for **Antigravity** (native Plugin) and cross-host MCP clients (**Codex**, **Claude Desktop**, **Claude Code**).

## Architecture

1. **Antigravity Plugin (`plugins/ableton-producer/`)**: Bundles `plugin.json`, `mcp_config.json`, `rules/AGENTS.md`, progressive-disclosure `skills/ableton-producer/` (6-Step Producer SOP + Lo-fi Hip-Hop playbook), and `hooks.json` destructive-write guards.
2. **FastMCP Server (`src/ableton_agent/mcp_server/`)**: 24 high-cohesion DAW tools using human units (`bar`, `dB`, `Hz`, note names), deterministic MIDI `scale_lock` + `humanize` (including `lofi_dilla` pocket), SQLite FTS5 local sound search, **dual-track zero-friction semantic mixing** (`.adg` Macro priority with automatic Live 12 Suite native device-chain fallback), and 6 cross-host MCP Prompts.
3. **Windows WASAPI Self-Listening (`src/ableton_agent/audio/`)**: Zero-virtual-cable loopback recording via `PyAudioWPatch` + fast `numpy`/`scipy`/`pyloudnorm` acoustic mix diagnosis (Integrated LUFS, 4x True Peak, 5-band energy balance, Crest Factor, Stereo Correlation).
4. **Modular Live 12 Remote Script (`remote_script/AbletonAgent/`)**: Pure Python 3.11 stdlib, 4-byte length-prefixed framed TCP (`127.0.0.1:9877`), 100% Live main-thread 8ms time-sliced priority scheduler, atomic `begin_undo_step`/`end_undo_step` transactions, exact `str_for_value()` binary-search dB mapping, and lightweight `state_revision` listeners.

## Quick Start (Windows + Ableton Live 12.1+ Suite)

```powershell
# 1. Install dependencies
uv sync

# 2. Deploy Live 12 Remote Script + Antigravity global plugin
uv run ableton-agent install --all

# 3. Enable once in Ableton Live 12:
#    Settings -> Link, Tempo & MIDI -> Control Surface -> AbletonAgent (Input/Output: None)

# 4. Verify end-to-end health (Live TCP handshake, Remote Script sync, WASAPI loopback, Plugin)
uv run ableton-agent doctor
```

## Multi-Host Setup (Codex / Claude Desktop / Claude Code)

Print ready-to-paste MCP server configurations for other desktop agent hosts:

```powershell
uv run ableton-agent hosts-config
```

See [docs/MULTI_HOST_SETUP.md](docs/MULTI_HOST_SETUP.md) for host-specific details and [presets/README.md](presets/README.md) for optional `.adg` Macro Rack specs.

## Development & Testing

```powershell
uv run pytest tests/unit tests/integration -v
uv run ruff check src remote_script tests
```
