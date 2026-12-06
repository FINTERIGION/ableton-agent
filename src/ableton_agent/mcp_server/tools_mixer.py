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
          - sends: dict mapping return index/letter/name to normalized 0..1, negative dB float, dB string (e.g. '0 dB', '-12 dB'), or {'db': float}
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
        """Apply or update a semantic mixing/mastering chain (.adg Rack priority, native Live 12 Suite fallback).
        chain_type & controls:
        - 'channel_strip': {low_cut_hz, warmth, presence, punch, stereo_width, gain_db}
        - 'sidechain_duck': {source_track (e.g. 'Drums'), tap_point ('Post FX'|'Pre FX'), duck_amount (0..100), release_rate ('1/16'|'1/8'|'1/4')} (true LOM Compressor sidechain; auto-falls back to pump_duck if unsupported)
        - 'pump_duck': {duck_amount (0..100), rate ('1/2'|'1/4'|'1/8'|'1/16'), shape ('smooth'|'sharp'), active_slots?, bypass_slots?}
        - 'ott_polish': {amount (0..100), time ('fast'|'medium'|'slow'|10..1000), low_cut_hz, high_tame_db, output_db}
        - 'space_send': {space_type ('reverb'|'delay'), low_cut_hz, high_cut_hz, decay_sec, predelay_sync ('1/64'|'1/32'|'1/16'), wet, source_sends?: {track: db}}
        - 'bus_glue': {glue (0..100), low_cut_hz?, air_db?, warmth?, source_tracks?: [track_ref]}
        - 'master_chain': {glue (0..100), air (-3..+3), loudness (0..100), ceiling_db (<=-1.0)}
        """

        def _op():
            def _get_detail(tref: int | str) -> dict[str, Any]:
                return ctx.client.send_command("get_track_detail", {"track_ref": tref}, timeout_sec=10.0)

            def _search_uri(query: str, cat: str | None) -> str | None:
                uri = ctx.store.find_exact_device_uri(query, category=cat)
                if uri:
                    return uri
                hits = ctx.store.search(query, category=cat, limit=3)
                q_low = query.strip().lower()
                for hit in hits:
                    if q_low in str(hit.get("name", "")).lower():
                        return str(hit["uri"])
                return None

            def _load_dev(tref: int | str, uri: str, rename_to: str | None) -> dict[str, Any]:
                payload: dict[str, Any] = {"track_ref": tref, "uri": uri, "position": "end"}
                item = ctx.store.get_item_by_uri(uri)
                if item and item.get("category"):
                    payload["category_hint"] = str(item["category"])
                if rename_to:
                    payload["rename_to"] = rename_to
                return ctx.load_device_with_warmup(payload, timeout_sec=20.0)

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

            def _write_clip_auto(
                tref: int | str,
                slot_idx: int,
                dref: int | str,
                pname: str,
                steps: list[dict[str, float]],
            ) -> dict[str, Any]:
                return ctx.client.send_command(
                    "write_clip_automation",
                    {
                        "track_ref": tref,
                        "clip_target": {"view": "session", "slot_index": slot_idx},
                        "device_ref": dref,
                        "param_name": pname,
                        "steps": steps,
                        "normalized": True,
                        "clear_existing": True,
                    },
                    timeout_sec=10.0,
                )

            def _set_device_routing(
                tref: int | str,
                dref: int | str,
                source_track: str,
                tap_point: str,
            ) -> dict[str, Any]:
                return ctx.client.send_command(
                    "set_device_routing",
                    {
                        "track_ref": tref,
                        "device_ref": dref,
                        "source_track": source_track,
                        "tap_point": tap_point,
                        "enable_sidechain": True,
                    },
                    timeout_sec=10.0,
                )

            def _set_mixer(updates_list: list[dict[str, Any]]) -> dict[str, Any]:
                return ctx.client.send_command(
                    "set_mixer", {"updates": updates_list}, timeout_sec=15.0
                )

            def _set_track_routing(
                tref: int | str,
                output_routing: str | None,
                monitor_state: str | None,
            ) -> dict[str, Any]:
                payload: dict[str, Any] = {"track_ref": tref}
                if output_routing is not None:
                    payload["output_routing"] = output_routing
                if monitor_state is not None:
                    payload["monitor_state"] = monitor_state
                return ctx.client.send_command("set_track_routing", payload, timeout_sec=10.0)

            def _delete_dev(tref: int | str, dref: int | str) -> dict[str, Any]:
                return ctx.client.send_command(
                    "delete_device",
                    {"track_ref": tref, "device_ref": dref},
                    timeout_sec=10.0,
                )

            song_info = ctx.ensure_song_cache()
            return run_semantic_chain(
                track_ref=track_ref,
                chain_type=chain_type,
                controls=controls,
                get_track_detail_fn=_get_detail,
                search_uri_fn=_search_uri,
                load_device_fn=_load_dev,
                set_params_fn=_set_params,
                write_clip_auto_fn=_write_clip_auto,
                set_device_routing_fn=_set_device_routing,
                set_mixer_fn=_set_mixer,
                set_track_routing_fn=_set_track_routing,
                delete_device_fn=_delete_dev,
                bpm=song_info.tempo,
            )

        return run_tool(_op)
