"""Module 2 MCP tools: song settings, track creation/deletion, and track routing."""

from __future__ import annotations

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.scales import to_live12_scale_settings
from ableton_agent.music.units import parse_root_note


def register_track_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def set_song_settings(
        bpm: float | None = None,
        signature_numerator: int | None = None,
        signature_denominator: int | None = None,
        root_note: int | str | None = None,
        scale_name: str | None = None,
        scale_mode: bool | None = None,
        groove_amount: float | None = None,
    ) -> str:
        """Configure global song settings in one atomic step: BPM, time signature, Live 12 key/scale
        (e.g. root_note='F', scale_name='Minor', scale_mode=True), and global groove amount (0..1.3125).
        """

        def _op():
            payload = {}
            notes: list[str] = []
            if bpm is not None:
                payload["bpm"] = bpm
            if signature_numerator is not None:
                payload["signature_numerator"] = signature_numerator
            if signature_denominator is not None:
                payload["signature_denominator"] = signature_denominator
            if root_note is not None:
                payload["root_note"] = parse_root_note(root_note)
            if scale_name is not None:
                live_scale, forced_mode, scale_note = to_live12_scale_settings(scale_name)
                if live_scale is not None:
                    payload["scale_name"] = live_scale
                if forced_mode is not None and scale_mode is None:
                    payload["scale_mode"] = forced_mode
                if scale_note:
                    notes.append(scale_note)
            if scale_mode is not None:
                payload["scale_mode"] = scale_mode
            if groove_amount is not None:
                payload["groove_amount"] = groove_amount

            res = ctx.client.send_command("set_song_settings", payload, timeout_sec=10.0)
            upd = res.get("updated") or {}
            if "bpm" in upd:
                ctx.song_cache.tempo = float(upd["bpm"])
            if "signature_numerator" in upd:
                ctx.song_cache.sig_num = int(upd["signature_numerator"])
            if "signature_denominator" in upd:
                ctx.song_cache.sig_den = int(upd["signature_denominator"])
            if "root_note" in upd:
                ctx.song_cache.root_note = int(upd["root_note"])
            if "scale_name" in upd:
                ctx.song_cache.scale_name = str(upd["scale_name"])
            if notes:
                res["notes"] = notes
            return res

        return run_tool(_op)

    @mcp.tool()
    def create_track(
        track_type: str = "midi",
        name: str | None = None,
        color_index: int | None = None,
        index: int = -1,
        device_uri_or_query: str | None = None,
        device_category: str | None = None,
    ) -> str:
        """Create a track ('midi', 'audio', or 'return'), name/color it, and optionally load an instrument/device
        in a single atomic Undo transaction. device_uri_or_query accepts either a browser URI or a search query.
        """

        def _op():
            payload: dict = {"track_type": track_type, "index": index}
            if name is not None:
                payload["name"] = name
            if color_index is not None:
                payload["color_index"] = color_index
            if device_uri_or_query:
                uri, cat_hint = ctx.resolve_uri_from_query(device_uri_or_query, category=device_category)
                payload["device_uri"] = uri
                if cat_hint:
                    payload["category_hint"] = cat_hint
            return ctx.create_track_with_warmup(payload, timeout_sec=20.0)

        return run_tool(_op)

    @mcp.tool()
    def delete_track(
        track_ref: int | str,
        expected_revision: int | None = None,
    ) -> str:
        """Delete a regular or return track by index or name. Pass expected_revision from get_project_overview
        to guard against deleting the wrong track if the user edited Ableton Live manually.
        """

        def _op():
            payload: dict = {"track_ref": track_ref}
            if expected_revision is not None:
                payload["expected_revision"] = expected_revision
            return ctx.client.send_command("delete_track", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def rename_track(
        track_ref: int | str,
        name: str,
        color_index: int | None = None,
    ) -> str:
        """Rename (and optionally recolor) an existing regular or return track in one atomic Undo step.
        Useful for reusing Live's default template tracks (e.g. '1-MIDI', '2-MIDI') instead of deleting them.
        """

        def _op():
            payload: dict = {"track_ref": track_ref, "name": name}
            if color_index is not None:
                payload["color_index"] = color_index
            return ctx.client.send_command("rename_track", payload, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def set_track_routing(
        track_ref: int | str,
        input_routing: str | None = None,
        output_routing: str | None = None,
        monitor_state: str | int | None = None,
        arm: bool | None = None,
    ) -> str:
        """Configure track input/output routing, monitoring ('in', 'auto', 'off'), and record arm safely."""

        def _op():
            payload: dict = {"track_ref": track_ref}
            if input_routing is not None:
                payload["input_routing"] = input_routing
            if output_routing is not None:
                payload["output_routing"] = output_routing
            if monitor_state is not None:
                payload["monitor_state"] = monitor_state
            if arm is not None:
                payload["arm"] = arm
            return ctx.client.send_command("set_track_routing", payload, timeout_sec=10.0)

        return run_tool(_op)
