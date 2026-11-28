# Multi-Host Setup Guide

`ableton-agent` follows a **one-core, multi-host** design: the exact same FastMCP stdio server powers Antigravity, Codex, Claude Desktop, and Claude Code.

## 1. Antigravity (Recommended — Native Plugin)

Two ways to load the `ableton-producer` plugin:
- **Global install (works in every workspace)**:
  ```powershell
  uv run ableton-agent install --all
  ```
  Installs to `~/.gemini/config/plugins/ableton-producer/` (automatically discovered by Antigravity with zero restart).
- **Workspace development mode**: Opening `d:\Projects\ableton-agent` automatically discovers `plugins/ableton-producer/` via `.agents/plugins.json`.

## 2. Claude Desktop, Claude Code, and Codex

Run:
```powershell
uv run ableton-agent hosts-config
```
and paste the generated block into:
- **Claude Desktop**: `%APPDATA%\Claude\claude_desktop_config.json` (also receives the 6 built-in `@mcp.prompt()` producer workflow prompts!)
- **Claude Code**: Run the printed `claude mcp add ...` command.
- **Codex**: Add the printed `[mcp_servers.ableton-producer-daw]` section to `~/.codex/config.toml`.

## 3. Windows Audio Output Modes for `listen_and_analyze`

- **MME / DirectX / WASAPI (Default — Zero Virtual Cable)**: Works automatically out of the box by capturing the Windows default output's WASAPI loopback stream via `PyAudioWPatch`.
- **ASIO Exclusive Driver (Optional future switch)**: Route your interface's hardware Loopback channel (or VB-Cable / VoiceMeeter) and pass `audio_device="<device name>"` to `listen_and_analyze()`.
