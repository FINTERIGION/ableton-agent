"""Shared runtime context and uniform JSON serialization for MCP tool handlers."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # pragma: no cover - compatibility with mcp 1.x
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from ableton_agent.audio.capture import AudioCaptureError
from ableton_agent.browser_index.store import BrowserIndexStore
from ableton_agent.client import AbletonClient
from ableton_agent.config import RuntimeConfig, load_config
from ableton_agent.protocol import AbletonError

MCPServer = _MCPServer


@dataclass
class SongCache:
    tempo: float = 120.0
    sig_num: int = 4
    sig_den: int = 4
    root_note: int | None = None
    scale_name: str | None = None


@dataclass
class ServiceContext:
    config: RuntimeConfig
    client: AbletonClient
    store: BrowserIndexStore
    song_cache: SongCache = field(default_factory=SongCache)

    @classmethod
    def create(
        cls,
        *,
        config: RuntimeConfig | None = None,
        client: AbletonClient | None = None,
        store: BrowserIndexStore | None = None,
    ) -> ServiceContext:
        cfg = config or load_config()
        cli = client or AbletonClient(cfg)
        idx_store = store or BrowserIndexStore(cfg.browser_index_path)
        return cls(config=cfg, client=cli, store=idx_store)

    def refresh_song_cache_from_overview(self, overview: dict[str, Any]) -> None:
        if "tempo" in overview and overview["tempo"] is not None:
            self.song_cache.tempo = float(overview["tempo"])
        if "signature_numerator" in overview and overview["signature_numerator"] is not None:
            self.song_cache.sig_num = int(overview["signature_numerator"])
        if "signature_denominator" in overview and overview["signature_denominator"] is not None:
            self.song_cache.sig_den = int(overview["signature_denominator"])
        if "root_note" in overview:
            self.song_cache.root_note = overview["root_note"]
        if "scale_name" in overview:
            self.song_cache.scale_name = overview["scale_name"]

    def ensure_song_cache(self) -> SongCache:
        """Fetch live song signature/tempo/scale if not yet synced."""
        try:
            overview = self.client.send_command("get_project_overview", {}, timeout_sec=5.0)
            self.refresh_song_cache_from_overview(overview)
        except Exception:
            pass
        return self.song_cache

    def resolve_uri_from_query(self, uri_or_query: str, category: str | None = None) -> tuple[str, str | None]:
        """Accept either a Live browser URI or a human query resolved via local SQLite index."""
        text = uri_or_query.strip()
        if text.startswith("query:") or "://" in text or text.startswith("userlibrary:") or text.startswith("pack:"):
            return text, category

        exact = self.store.find_exact_device_uri(text, category=category)
        if exact:
            return exact, category

        hits = self.store.search(text, category=category, limit=1)
        if hits:
            return str(hits[0]["uri"]), str(hits[0]["category"])

        # Retry without category constraint if a category filter missed
        if category:
            exact_any = self.store.find_exact_device_uri(text, category=None)
            if exact_any:
                return exact_any, None
            hits_any = self.store.search(text, category=None, limit=1)
            if hits_any:
                return str(hits_any[0]["uri"]), str(hits_any[0]["category"])

        stats = self.store.stats()
        if stats["total_items"] == 0:
            raise ValueError(
                f"Browser index is empty; cannot resolve '{text}'. Call sync_browser_index() first."
            )
        raise ValueError(
            f"No browser item matched '{text}' (category={category}). "
            "Use search_browser() to explore available presets/devices."
        )


def dump_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def run_tool(fn: Callable[[], dict[str, Any]]) -> str:
    """Execute a tool callback and serialize either a compact success or structured error JSON."""
    try:
        data = fn()
        return dump_json({"ok": True, **data})
    except AbletonError as exc:
        return dump_json({"ok": False, "error": exc.to_dict()})
    except (ValueError, AudioCaptureError) as exc:
        return dump_json({"ok": False, "error": {"code": "ERR_INVALID_PARAM", "message": str(exc)}})
    except Exception as exc:
        return dump_json(
            {
                "ok": False,
                "error": {
                    "code": "ERR_INTERNAL",
                    "message": str(exc),
                    "type": type(exc).__name__,
                },
            }
        )
