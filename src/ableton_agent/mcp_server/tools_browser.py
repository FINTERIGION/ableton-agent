"""Module 3 MCP tools: local FTS5 sound index, device loading, drum pad inspection, and device parameters."""

from __future__ import annotations

from ableton_agent.browser_index.scanner import sync_browser_index as run_sync
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool


def register_browser_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def sync_browser_index(
        categories: list[str] | None = None,
        quick: bool = True,
        max_depth: int | None = None,
        clear_first: bool = True,
    ) -> str:
        """Index Ableton Live 12 instruments, drums, sounds, effects, user library, and packs into a fast
        local SQLite FTS5 cache using 8ms time-sliced main-thread scans (never freezes Live).
        quick=True (default) completes in a few seconds for core sounds & devices; set quick=False for full Packs scan.
        """

        def _op():
            return run_sync(
                ctx.client,
                ctx.store,
                categories=categories,
                quick=quick,
                max_depth=max_depth,
                clear_first=clear_first,
            )

        return run_tool(_op)

    @mcp.tool()
    def search_browser(
        query: str,
        category: str | None = None,
        limit: int = 12,
    ) -> str:
        """Search the local Ableton sound & device index in milliseconds (supports English & Chinese terms
        like 'rhodes', '电钢', 'lofi drum', 'EQ Eight'). Returns loadable URIs and paths.
        """

        def _op():
            stats = ctx.store.stats()
            if stats["total_items"] == 0:
                return {
                    "results": [],
                    "total_indexed": 0,
                    "hint": "Browser index is empty. Call sync_browser_index() once to build it.",
                }
            results = ctx.store.search(query, category=category, limit=limit)
            return {
                "query": query,
                "category": category,
                "count": len(results),
                "results": results,
            }

        return run_tool(_op)

    @mcp.tool()
    def load_device(
        track_ref: int | str,
        uri_or_query: str,
        category: str | None = None,
        position: str = "end",
        rename_to: str | None = None,
    ) -> str:
        """Load an instrument, drum kit, audio/MIDI effect, or .adg Rack onto a regular, return, or master track.
        Returns the actual added device names, indices, and key parameters.
        """

        def _op():
            uri, cat_hint = ctx.resolve_uri_from_query(uri_or_query, category=category)
            payload: dict = {
                "track_ref": track_ref,
                "uri": uri,
                "position": position,
            }
            if cat_hint:
                payload["category_hint"] = cat_hint
            if rename_to:
                payload["rename_to"] = rename_to
            return ctx.client.send_command("load_device", payload, timeout_sec=20.0)

        return run_tool(_op)

    @mcp.tool()
    def get_drum_pads(
        track_ref: int | str,
        device_ref: int | str | None = None,
    ) -> str:
        """Inspect populated pads in a Drum Rack and return exact MIDI pitch numbers and pad names.
        ALWAYS call this before writing drum MIDI patterns so you never guess pad pitches.
        """

        def _op():
            payload: dict = {"track_ref": track_ref}
            if device_ref is not None:
                payload["device_ref"] = device_ref
            return ctx.client.send_command("get_drum_pads", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def set_device_params(
        track_ref: int | str,
        device_ref: int | str,
        params: dict[str, float | str],
        normalized: bool = False,
    ) -> str:
        """Batch-update device parameters by parameter name or index.
        Values may be raw floats, 0..1 floats (when normalized=True), OR human physical display strings
        such as '-1.2 dB', '160 Hz', '35 %', 'True Peak', or 'On' (resolved via Live's native str_for_value).
        """

        def _op():
            return ctx.client.send_command(
                "set_device_params",
                {
                    "track_ref": track_ref,
                    "device_ref": device_ref,
                    "params": params,
                    "normalized": normalized,
                },
                timeout_sec=10.0,
            )

        return run_tool(_op)
