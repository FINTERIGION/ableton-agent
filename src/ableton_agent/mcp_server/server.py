"""FastMCP server assembly and stdio entrypoint (`ableton-agent-mcp`)."""

from __future__ import annotations

import logging
import sys

from ableton_agent import MCP_SERVER_NAME
from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient
from ableton_agent.config import RuntimeConfig
from ableton_agent.mcp_server.context import MCPServer, ServiceContext
from ableton_agent.mcp_server.prompts import register_producer_prompts
from ableton_agent.mcp_server.tools_arrange import register_arrange_tools
from ableton_agent.mcp_server.tools_audio import register_audio_tools
from ableton_agent.mcp_server.tools_browser import register_browser_tools
from ableton_agent.mcp_server.tools_clips import register_clip_tools
from ableton_agent.mcp_server.tools_creative import register_creative_tools
from ableton_agent.mcp_server.tools_memory import register_memory_tools
from ableton_agent.mcp_server.tools_mixer import register_mixer_tools
from ableton_agent.mcp_server.tools_state import register_state_tools
from ableton_agent.mcp_server.tools_tracks import register_track_tools


def create_mcp_server(
    *,
    config: RuntimeConfig | None = None,
    client: AbletonClient | None = None,
    store: BrowserIndexStore | None = None,
) -> tuple[MCPServer, ServiceContext]:
    """Build and wire the MCPServer with all 39 DAW tools and 6 Producer prompts."""
    ctx = ServiceContext.create(config=config, client=client, store=store)
    mcp = MCPServer(
        name=MCP_SERVER_NAME,
        instructions=(
            "Ableton Live 12.1+ AI Music Producer MCP Server (v0.3, 39 tools, user-editable YAML genres). "
            "Start with get_project_overview() + project_memory(action='get') (and get_musical_context() for existing sets). "
            "Use create_sketch_variations() for A/B/C exploration or generate_pattern_clip() (chords, motif, bassline, phrased drums); "
            "sculpt instruments via sculpt_sound(); mix with diagnose_stems(), compare_to_reference(), apply_semantic_chain() "
            "(channel_strip, sidechain_duck with pump_duck fallback, ott_polish, space_send, bus_glue, master_chain), "
            "and verify masters via calibrate_master_loudness() / listen_and_analyze() / analyze_arrangement_energy()."
        ),
    )

    register_state_tools(mcp, ctx)
    register_track_tools(mcp, ctx)
    register_browser_tools(mcp, ctx)
    register_clip_tools(mcp, ctx)
    register_creative_tools(mcp, ctx)
    register_arrange_tools(mcp, ctx)
    register_mixer_tools(mcp, ctx)
    register_audio_tools(mcp, ctx)
    register_memory_tools(mcp, ctx)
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
