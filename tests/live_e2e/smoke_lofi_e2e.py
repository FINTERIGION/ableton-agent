"""Live end-to-end verification script against a running local Ableton Live 12 Suite instance.

Run manually after `ableton-agent install --all` and enabling AbletonAgent in Live 12 Control Surfaces:
    uv run python tests/live_e2e/smoke_lofi_e2e.py
"""

from __future__ import annotations

import asyncio
import json
import sys

from ableton_agent.mcp_server.server import create_mcp_server


async def main() -> int:
    mcp, ctx = create_mcp_server()
    try:
        info = ctx.client.handshake()
        print("[1/7] Handshake OK:", json.dumps(info, ensure_ascii=False))

        async def call(name: str, args: dict | None = None) -> dict:
            res = await mcp.call_tool(name, args or {})
            if hasattr(res, "content"):
                blocks = res.content
            else:
                blocks = res[0] if isinstance(res, tuple) else res
            data = json.loads(blocks[0].text)
            if not data.get("ok"):
                raise RuntimeError(f"Tool {name} failed: {data}")
            return data

        ov = await call("get_project_overview")
        print(f"[2/7] Project overview OK: BPM={ov['tempo']}, tracks={len(ov['tracks'])}, rev={ov['state_revision']}")

        sync = await call("sync_browser_index", {"categories": ["audio_effects", "instruments"], "max_depth": 3})
        print(f"[3/7] Browser index OK: {sync['synced_items']} items in {sync['elapsed_sec']}s ({sync['chunks']} chunks)")

        await call("set_song_settings", {"bpm": 82.0, "root_note": "F", "scale_name": "Minor", "scale_mode": True})
        tr = await call("create_track", {"track_type": "midi", "name": "AI_Test_Keys", "device_uri_or_query": "Electric"})
        print(f"[4/7] Created track '{tr['name']}' (idx={tr['index']}), devices={len(tr.get('loaded_devices', []))}")

        await call(
            "write_midi_clip",
            {
                "track_ref": "AI_Test_Keys",
                "length_bars": 4.0,
                "name": "Fm9 Lo-fi Test",
                "scale_lock": "snap",
                "humanize": "lofi_dilla",
                "notes": [
                    {"pitch": "F3", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 82},
                    {"pitch": "Ab3", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 78},
                    {"pitch": "C4", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 76},
                    {"pitch": "Eb4", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 72},
                    {"pitch": "G4", "bar": 1, "beat": 1, "duration_beats": 4.0, "velocity": 70},
                ],
            },
        )
        cs = await call(
            "apply_semantic_chain",
            {
                "track_ref": "AI_Test_Keys",
                "chain_type": "channel_strip",
                "controls": {"low_cut_hz": 160, "warmth": 40, "stereo_width": 115},
            },
        )
        print(f"[5/7] Semantic chain OK: mode={cs['mode']}, loaded={cs.get('loaded_devices')}")

        await call("set_mixer", {"updates": [{"track_ref": "AI_Test_Keys", "volume_db": -8.0}]})
        listen = await call("listen_and_analyze", {"mode": "session", "bars": 2.0, "genre": "lofi_hiphop"})
        a = listen["analysis"]
        print(
            f"[6/7] WASAPI Listen & Analyze OK: device='{listen['capture']['device_name']}', "
            f"LUFS={a['integrated_lufs']}, TruePeak={a['true_peak_dbtp']} dBTP, "
            f"silence={a['silence_detected']}, bands={a['band_energy_pct']}"
        )

        # Clean up test track via delete_track so user's Live set stays tidy
        await call("delete_track", {"track_ref": "AI_Test_Keys"})
        print("[7/7] Cleanup OK! All live end-to-end checks passed.")
        return 0
    finally:
        ctx.client.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
