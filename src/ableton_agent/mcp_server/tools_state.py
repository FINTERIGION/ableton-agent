"""Module 1 MCP tools: project perception & undo/redo guardrails."""

from __future__ import annotations

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool


def register_state_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def get_project_overview() -> str:
        """Return a compact (~300-500 token) summary of the Ableton Live 12 project:
        state_revision, BPM, time signature, Live 12 key/scale, locators, transport state,
        and a 1-line summary of every regular, return, and master track.
        Always call this first or after the user manually edits Ableton Live.
        """

        def _op():
            res = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            ctx.refresh_song_cache_from_overview(res)
            return res

        return run_tool(_op)

    @mcp.tool()
    def get_track_detail(track_ref: int | str) -> str:
        """Inspect full detail for a single track (regular index/name, 'return:0', 'return:A', or 'master'):
        mixer volume/pan/sends, routing, device chain with parameter previews, session clips, and arrangement clips.
        """

        def _op():
            return ctx.client.send_command(
                "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
            )

        return run_tool(_op)

    @mcp.tool()
    def undo(steps: int = 1) -> str:
        """Undo the last N atomic steps in Ableton Live (1 step rolls back an entire composite agent tool call)."""

        def _op():
            return ctx.client.send_command("undo", {"steps": steps}, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def redo(steps: int = 1) -> str:
        """Redo the last N undone steps in Ableton Live."""

        def _op():
            return ctx.client.send_command("redo", {"steps": steps}, timeout_sec=10.0)

        return run_tool(_op)
