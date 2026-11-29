"""FastMCP server assembly and stdio entrypoint (`ableton-agent-mcp`)."""

from __future__ import annotations

import logging
import sys

from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient
from ableton_agent.config import RuntimeConfig
from ableton_agent.mcp_server.context import MCPServer, ServiceContext
from ableton_agent.mcp_server.prompts import register_producer_prompts
from ableton_agent.mcp_server.tools_arrange import register_arrange_tools
from ableton_agent.mcp_server.tools_audio import register_audio_tools
from ableton_agent.mcp_server.tools_browser import register_browser_tools
from ableton_agent.mcp_server.tools_clips import register_clip_tools
from ableton_agent.mcp_server.tools_mixer import register_mixer_tools
from ableton_agent.mcp_server.tools_state import register_state_tools
from ableton_agent.mcp_server.tools_tracks import register_track_tools


def create_mcp_server(
    *,
    config: RuntimeConfig | None = None,
    client: AbletonClient | None = None,
    store: BrowserIndexStore | None = None,
) -> tuple[MCPServer, ServiceContext]:
    """Build and wire the MCPServer with all 31 DAW tools and 6 Producer prompts."""
    ctx = ServiceContext.create(config=config, client=client, store=store)
    mcp = MCPServer(
        name="ableton-producer-daw",
        instructions=(
            "Ableton Live 12.1+ AI Music Producer MCP Server (v0.2, 10 electronic/modern genres, 31 tools). "
            "Always call get_project_overview() first, use get_device_params() to inspect synth/FX parameters "
            "beyond the 16-param preview, call get_drum_pads() (or use generate_pattern_clip) before writing "
            "drum MIDI, prefer apply_semantic_chain() ('channel_strip', 'pump_duck' with active_slots/bypass_slots, "
            "'ott_polish', 'master_chain') for mixing/mastering, and audition each stage with "
            "play_section() or listen_and_analyze()."
        ),
    )

    register_state_tools(mcp, ctx)
    register_track_tools(mcp, ctx)
    register_browser_tools(mcp, ctx)
    register_clip_tools(mcp, ctx)
    register_arrange_tools(mcp, ctx)
    register_mixer_tools(mcp, ctx)
    register_audio_tools(mcp, ctx)
    register_producer_prompts(mcp)

    return mcp, ctx


def main() -> None:
    # MCP stdio owns stdout; route all diagnostics strictly to stderr.
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    mcp, _ = create_mcp_server()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
