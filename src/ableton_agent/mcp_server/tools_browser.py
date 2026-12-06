"""Module 3 MCP tools: local FTS5 sound index, device loading, drum pad inspection, and device parameters."""

from __future__ import annotations

from typing import Any

from ableton_agent.browser_index.scanner import sync_browser_index as run_sync
from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.sound_sculpt import build_sound_sculpt_plan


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
        position: int | str = "end",
        rename_to: str | None = None,
    ) -> str:
        """Load an instrument, drum kit, audio/MIDI effect, or .adg Rack onto a regular, return, or master track.
        position supports 'end' (default), 'start', an integer chain index (e.g. 2 or '2'),
        'before:<device_ref>' (e.g. 'before:[AI:OTT] OTT'), or 'after:<device_ref>'.
        Returns added device info, updated device chain, and hints if preset defaults are unusual (e.g. quiet volume or built-in arp).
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
            return ctx.load_device_with_warmup(payload, timeout_sec=20.0)

        return run_tool(_op)

    @mcp.tool()
    def get_device_params(
        track_ref: int | str,
        device_ref: int | str,
        query: str | None = None,
        offset: int = 0,
        limit: int = 32,
        only_enabled: bool = False,
    ) -> str:
        """Inspect parameters of a device (beyond compact load_device/get_track_detail previews), with keyword filtering and pagination.
        Prefer passing a targeted `query` (e.g. 'flt freq', 'osc 1', 'attack') and `only_enabled=True` to keep responses compact.
        Returns exact index, raw value/min/max, normalized_value (0..1), physical display string, is_enabled, automation_state,
        and discrete value_items for quantized parameters.
        """

        def _op():
            payload: dict = {
                "track_ref": track_ref,
                "device_ref": device_ref,
                "offset": offset,
                "limit": limit,
                "only_enabled": only_enabled,
            }
            if query:
                payload["query"] = query
            return ctx.client.send_command("get_device_params", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def delete_device(
        track_ref: int | str,
        device_ref: int | str,
        expected_revision: int | None = None,
    ) -> str:
        """Remove a single device by index or name from a regular, return, or master track in one atomic Undo step.
        Returns the remaining device chain with updated indices.
        """

        def _op():
            payload: dict = {"track_ref": track_ref, "device_ref": device_ref}
            if expected_revision is not None:
                payload["expected_revision"] = expected_revision
            return ctx.client.send_command("delete_device", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def move_device(
        track_ref: int | str,
        device_ref: int | str,
        target_position: int | str,
        target_track_ref: int | str | None = None,
        expected_revision: int | None = None,
    ) -> str:
        """Reorder a device within a track or move it to another track (Live 12+).
        target_position accepts 'start', 'end', an integer index, 'before:<device_ref>', or 'after:<device_ref>'.
        """

        def _op():
            payload: dict = {
                "track_ref": track_ref,
                "device_ref": device_ref,
                "target_position": target_position,
            }
            if target_track_ref is not None:
                payload["target_track_ref"] = target_track_ref
            if expected_revision is not None:
                payload["expected_revision"] = expected_revision
            return ctx.client.send_command("move_device", payload, timeout_sec=10.0)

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
        """Batch-update multiple parameters of a device in ONE call by parameter name or index.
        Always combine all parameter edits for the same device into a single `params` dict instead of consecutive calls.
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

    @mcp.tool()
    def sculpt_sound(
        track_ref: int | str,
        controls: dict[str, Any],
        device_ref: int | str | None = None,
        mode: str = "absolute",
    ) -> str:
        """Shape instrument/synth timbre using human semantic knobs instead of hunting raw parameter names.
        Supports Live 12 Suite synths (Wavetable, Drift, Operator, Meld, Simpler, Sampler, Analog, Electric)
        plus automatic fuzzy parameter matching on Racks/VSTs.
        controls (0..100 in mode='absolute', or -100..+100 delta in mode='relative'):
          brightness, resonance, attack, release, grit, width, movement, output_db (-24..+6 dB).
        When device_ref is omitted, automatically targets the first instrument/device on the track.
        """

        def _op():
            target_dev: int | str = 0 if device_ref is None else device_ref
            detail = ctx.client.send_command(
                "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
            )
            devs = list(detail.get("devices") or [])
            if not devs:
                raise ValueError(f"Track {track_ref!r} has no loaded devices to sculpt.")

            matched_dev = None
            if device_ref is None:
                matched_dev = devs[0]
            elif isinstance(device_ref, int) or str(device_ref).strip().isdigit():
                idx_val = int(device_ref)
                matched_dev = next((d for d in devs if int(d["index"]) == idx_val), None)
            else:
                q_low = str(device_ref).strip().lower()
                # Match Remote Script resolve_device precedence: exact name -> class_name -> substring
                matched_dev = next(
                    (d for d in devs if str(d.get("name", "")).strip().lower() == q_low),
                    None,
                )
                if matched_dev is None:
                    matched_dev = next(
                        (
                            d
                            for d in devs
                            if str(d.get("class_name", "")).strip().lower() == q_low
                            or q_low in str(d.get("name", "")).lower()
                        ),
                        None,
                    )
            if matched_dev is None:
                raise ValueError(f"Device {device_ref!r} not found on track {track_ref!r}.")
            target_dev = int(matched_dev["index"])

            # Paginate full enabled parameter list so deep synths (Operator 195, Analog 172, Meld 129) never truncate
            dev_params: list[dict[str, Any]] = []
            offset = 0
            for _ in range(4):
                p_res = ctx.client.send_command(
                    "get_device_params",
                    {
                        "track_ref": track_ref,
                        "device_ref": target_dev,
                        "offset": offset,
                        "limit": 256,
                        "only_enabled": True,
                    },
                    timeout_sec=10.0,
                )
                batch = list(p_res.get("parameters") or [])
                dev_params.extend(batch)
                if not p_res.get("has_more", False) or not batch:
                    break
                offset += len(batch)
            cls_name = str(matched_dev.get("class_name", ""))

            plan = build_sound_sculpt_plan(
                class_name=cls_name,
                dev_params=dev_params,
                controls=controls,
                mode=mode,
            )
            applied: list[dict[str, Any]] = []
            warnings: list[str] = []

            if plan["raw_updates"]:
                res_raw = ctx.client.send_command(
                    "set_device_params",
                    {
                        "track_ref": track_ref,
                        "device_ref": target_dev,
                        "params": plan["raw_updates"],
                        "normalized": False,
                    },
                    timeout_sec=10.0,
                )
                applied.extend(res_raw.get("applied", []))
                warnings.extend(res_raw.get("warnings", []))

            if plan["normalized_updates"]:
                res_norm = ctx.client.send_command(
                    "set_device_params",
                    {
                        "track_ref": track_ref,
                        "device_ref": target_dev,
                        "params": plan["normalized_updates"],
                        "normalized": True,
                    },
                    timeout_sec=10.0,
                )
                applied.extend(res_norm.get("applied", []))
                warnings.extend(res_norm.get("warnings", []))

            return {
                "track_ref": track_ref,
                "device_name": matched_dev.get("name"),
                "class_name": cls_name,
                "mode": mode,
                "matched": plan["matched"],
                "unmatched_controls": plan["unmatched_controls"],
                "applied": applied,
                "warnings": warnings,
            }

        return run_tool(_op)
