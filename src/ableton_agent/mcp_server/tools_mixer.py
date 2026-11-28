"""Module 6 MCP tools: exact dB mixer control and dual-track zero-friction semantic mixing chains."""

from __future__ import annotations

from typing import Any

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.semantic_chains import apply_semantic_chain as run_semantic_chain


def register_mixer_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def set_mixer(updates: list[dict[str, Any]]) -> str:
        """Batch-update mixer controls across multiple tracks in one atomic Undo step.
        Each item supports:
          - track_ref: index, name, 'return:0', or 'master'
          - volume_db: exact dB (e.g. -6.0, 0.0, -inf via -70), mapped via Live's native curve
          - pan: -1.0 (full left) to +1.0 (full right)
          - mute: bool
          - solo: bool
          - sends: dict mapping return index/letter/name to 0..1 or negative dB (e.g. {'A': -12.0})
        """

        def _op():
            return ctx.client.send_command("set_mixer", {"updates": updates}, timeout_sec=15.0)

        return run_tool(_op)

    @mcp.tool()
    def apply_semantic_chain(
        track_ref: int | str,
        chain_type: str,
        controls: dict[str, Any],
    ) -> str:
        """Apply or update a semantic mixing/mastering chain using dual-track zero-friction resolution:
        1) Prefers user-installed .adg Macro Racks (AI_ChannelStrip / AI_PumpDuck / AI_MasterChain) if present;
        2) Automatically assembles & controls Live 12 Suite native devices if no .adg is installed.

        chain_type & controls:
        - 'channel_strip': {low_cut_hz (20..800), warmth (0..100), presence (-6..+6), punch (0..100), stereo_width (0..200), gain_db (-18..+12)}
        - 'pump_duck': {duck_amount (0..100), rate ('1/4'|'1/8'), shape ('smooth'|'sharp')}
        - 'master_chain': {glue (0..100), air (-3..+3), loudness (0..100), ceiling_db (<=-1.0)}
        """

        def _op():
            def _get_detail(tref: int | str) -> dict[str, Any]:
                return ctx.client.send_command("get_track_detail", {"track_ref": tref}, timeout_sec=10.0)

            def _search_uri(query: str, cat: str | None) -> str | None:
                uri = ctx.store.find_exact_device_uri(query, category=cat)
                if uri:
                    return uri
                hits = ctx.store.search(query, category=cat, limit=1)
                return str(hits[0]["uri"]) if hits else None

            def _load_dev(tref: int | str, uri: str, rename_to: str | None) -> dict[str, Any]:
                payload: dict[str, Any] = {"track_ref": tref, "uri": uri, "position": "end"}
                if rename_to:
                    payload["rename_to"] = rename_to
                return ctx.client.send_command("load_device", payload, timeout_sec=20.0)

            def _set_params(
                tref: int | str,
                dref: int | str,
                params: dict[str, float | str],
                normalized: bool,
            ) -> dict[str, Any]:
                return ctx.client.send_command(
                    "set_device_params",
                    {
                        "track_ref": tref,
                        "device_ref": dref,
                        "params": params,
                        "normalized": normalized,
                    },
                    timeout_sec=10.0,
                )

            return run_semantic_chain(
                track_ref=track_ref,
                chain_type=chain_type,
                controls=controls,
                get_track_detail_fn=_get_detail,
                search_uri_fn=_search_uri,
                load_device_fn=_load_dev,
                set_params_fn=_set_params,
            )

        return run_tool(_op)
