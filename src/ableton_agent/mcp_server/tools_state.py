"""Module 1 MCP tools: project perception, musical context snapshot, and undo/redo guardrails."""

from __future__ import annotations

from typing import Any

from ableton_agent.mcp_server.context import MCPServer, ServiceContext, run_tool
from ableton_agent.music.harmony import detect_chords_from_notes
from ableton_agent.music.patterns import infer_drum_map_from_pads
from ableton_agent.music.scales import scale_pitch_classes
from ableton_agent.music.units import beats_per_bar, pitch_to_name


def _summarize_clip_musicality(
    clip: dict[str, Any],
    *,
    bpb: float,
    root_note: int | None,
    scale_name: str | None,
    drum_pads: dict[int, str],
) -> dict[str, Any]:
    length_beats = max(0.25, float(clip.get("length_beats", bpb)))
    bars = round(length_beats / max(0.5, bpb), 2)
    out: dict[str, Any] = {
        "name": clip.get("name", ""),
        "bars": bars,
        "is_midi_clip": bool(clip.get("is_midi_clip", False)),
    }
    if "slot_index" in clip:
        out["slot_index"] = int(clip["slot_index"])
    if "start_beat" in clip:
        out["start_bar"] = round(float(clip["start_beat"]) / max(0.5, bpb) + 1.0, 2)

    notes = list(clip.get("notes") or [])
    out["note_count"] = len(notes)
    if not notes:
        return out

    out["notes_per_bar"] = round(len(notes) / max(0.25, bars), 1)
    pitches = [int(n["pitch"]) for n in notes]

    if drum_pads:
        pad_list = [{"note": int(k), "name": str(v)} for k, v in drum_pads.items()]
        dmap, _ = infer_drum_map_from_pads(pad_list)
        pitch_to_role = {v: k for k, v in dmap.items()}
        active_roles = sorted({pitch_to_role.get(p, f"pad_{p}") for p in pitches})
        kick_p = dmap.get("kick")
        kick_hits = sum(1 for p in pitches if p == kick_p) if kick_p is not None else 0
        out["role"] = "drums"
        out["active_drum_roles"] = active_roles
        out["kick_count"] = kick_hits
        return out

    lo_p, hi_p = min(pitches), max(pitches)
    out["pitch_range"] = f"{pitch_to_name(lo_p)}-{pitch_to_name(hi_p)}"

    if root_note is not None and scale_name:
        try:
            allowed = scale_pitch_classes(root_note, scale_name)
            in_sc = sum(1 for p in pitches if (p % 12) in allowed)
            out["in_scale_pct"] = round(100.0 * in_sc / float(len(pitches)), 1)
        except Exception:
            pass

    # Detect simultaneous polyphony to distinguish chord clips from bass/lead lines
    buckets: dict[int, set[int]] = {}
    for n in notes:
        b = int(round(float(n["start_time"]) * 8.0))
        buckets.setdefault(b, set()).add(int(n["pitch"]))
    avg_poly = sum(len(v) for v in buckets.values()) / float(max(1, len(buckets)))

    if avg_poly >= 2.1:
        detected = detect_chords_from_notes(notes, bpb=bpb, length_bars=bars)
        out["role"] = "chords"
        out["detected_chords"] = [seg["chord"]["symbol"] for seg in detected[:8]]
    elif hi_p <= 56:
        out["role"] = "bass"
    else:
        out["role"] = "melody_or_arp"
    return out


def register_state_tools(mcp: MCPServer, ctx: ServiceContext) -> None:
    @mcp.tool()
    def get_project_overview() -> str:
        """Return compact Ableton project state: state_revision, BPM, time signature, key/scale, locators,
        transport, and 1-line summaries of all regular, return, and master tracks.
        """

        def _op():
            res = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
            ctx.refresh_song_cache_from_overview(res)
            return res

        return run_tool(_op)

    @mcp.tool()
    def get_musical_context(
        include_arrangement: bool = False,
        max_tracks: int = 16,
    ) -> str:
        """Return a compact musical score overview of the entire Live Set in one call: scenes, locators,
        each track's inferred musical role (drums/chords/bass/melody), detected chord progressions, pitch
        ranges, in-scale percentages, and rhythmic density—without dumping raw note arrays.
        """

        def _op():
            try:
                raw = ctx.client.send_command(
                    "get_musical_context",
                    {"include_arrangement": include_arrangement, "max_tracks": max_tracks},
                    timeout_sec=15.0,
                )
            except Exception:
                # Graceful fallback when connected to an older Remote Script without get_musical_context
                raw = ctx.client.send_command("get_project_overview", {}, timeout_sec=10.0)
                raw.setdefault("scenes", [])
                for tr in raw.get("tracks") or []:
                    tr.setdefault("drum_pads", {})
                    tr.setdefault("session_clips", [])

            ctx.refresh_song_cache_from_overview(raw)
            bpb = beats_per_bar(
                int(raw.get("signature_numerator", 4)),
                int(raw.get("signature_denominator", 4)),
            )
            root_n = raw.get("root_note")
            scale_n = raw.get("scale_name")

            tracks_out: list[dict[str, Any]] = []
            for tr in raw.get("tracks") or []:
                raw_pads = tr.get("drum_pads") or {}
                drum_pads = {int(k): str(v) for k, v in raw_pads.items()}
                s_summaries = [
                    _summarize_clip_musicality(
                        c, bpb=bpb, root_note=root_n, scale_name=scale_n, drum_pads=drum_pads
                    )
                    for c in (tr.get("session_clips") or [])
                ]
                item: dict[str, Any] = {
                    "index": tr.get("index"),
                    "name": tr.get("name"),
                    "type": tr.get("type"),
                    "volume_db": tr.get("volume_db"),
                    "mute": tr.get("mute", False),
                    "devices": tr.get("devices", []),
                    "session_clips": s_summaries,
                }
                if include_arrangement and "arrangement_clips" in tr:
                    item["arrangement_clips"] = [
                        _summarize_clip_musicality(
                            c, bpb=bpb, root_note=root_n, scale_name=scale_n, drum_pads=drum_pads
                        )
                        for c in (tr.get("arrangement_clips") or [])
                    ]
                tracks_out.append(item)

            return {
                "state_revision": raw.get("state_revision"),
                "tempo": raw.get("tempo"),
                "time_signature": f"{raw.get('signature_numerator', 4)}/{raw.get('signature_denominator', 4)}",
                "root_note": root_n,
                "scale_name": scale_n,
                "scale_mode": raw.get("scale_mode"),
                "scenes": raw.get("scenes", []),
                "locators": raw.get("locators", []),
                "tracks": tracks_out,
            }

        return run_tool(_op)

    @mcp.tool()
    def get_track_detail(track_ref: int | str) -> str:
        """Inspect a single track (index, name, 'return:0', 'return:A', or 'master'): volume/pan/sends,
        routing, device chain with 16-param previews, session clips, and arrangement clips.
        """

        def _op():
            return ctx.client.send_command(
                "get_track_detail", {"track_ref": track_ref}, timeout_sec=10.0
            )

        return run_tool(_op)

    @mcp.tool()
    def undo(steps: int = 1) -> str:
        """Undo the last N atomic steps in Ableton Live."""

        def _op():
            return ctx.client.send_command("undo", {"steps": steps}, timeout_sec=10.0)

        return run_tool(_op)

    @mcp.tool()
    def redo(steps: int = 1) -> str:
        """Redo the last N undone steps in Ableton Live."""

        def _op():
            return ctx.client.send_command("redo", {"steps": steps}, timeout_sec=10.0)

        return run_tool(_op)
