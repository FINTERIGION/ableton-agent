"""Shared runtime context and uniform JSON serialization for MCP tool handlers."""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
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
from ableton_agent.config import RuntimeConfig, load_config, resolve_shared_data_dir
from ableton_agent.memory.store import ProjectMemoryStore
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
    memory: ProjectMemoryStore = field(init=False)
    song_cache: SongCache = field(default_factory=SongCache)
    project_seed: int = field(default_factory=lambda: random.SystemRandom().randint(1, 2**31 - 1))

    def __post_init__(self) -> None:
        self.memory = ProjectMemoryStore(self.config.data_dir)

    def update_guard_state(self, *, arrangement_clip_count: int) -> None:
        """Persist lightweight Arrangement presence flag so PreToolUse guard.py stays zero-network."""
        payload = {"arrangement_clip_count": max(0, int(arrangement_clip_count))}
        raw = json.dumps(payload)
        targets = {self.config.data_dir / "guard_state.json", resolve_shared_data_dir() / "guard_state.json"}
        for path in targets:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(raw, encoding="utf-8")
            except OSError:
                pass

    def derive_seed(self, *, track_ref: int | str, slot_index: int = 0, salt: str = "") -> int:
        """Derive a reproducible project+slot-scoped seed so distinct projects and slots vary musically."""
        raw = f"{self.project_seed}:{str(track_ref).strip().lower()}:{int(slot_index)}:{salt}".encode()
        digest = hashlib.blake2b(raw, digest_size=4).digest()
        return int.from_bytes(digest, "big") & 0x7FFFFFFF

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
        tracks = overview.get("tracks")
        if isinstance(tracks, list):
            arr_total = sum(int(t.get("arrangement_clip_count", 0)) for t in tracks if isinstance(t, dict))
            self.update_guard_state(arrangement_clip_count=arr_total)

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
            if category:
                return text, category
            item = self.store.get_item_by_uri(text)
            return text, (str(item["category"]) if item and item.get("category") else None)

        exact = self.store.find_exact_device_uri(text, category=category)
        if exact:
            if not category:
                item = self.store.get_item_by_uri(exact)
                return exact, str(item["category"]) if item else None
            return exact, category

        hits = self.store.search(text, category=category, limit=1)
        if hits:
            return str(hits[0]["uri"]), str(hits[0]["category"])

        # Retry without category constraint if a category filter missed
        if category:
            exact_any = self.store.find_exact_device_uri(text, category=None)
            if exact_any:
                item = self.store.get_item_by_uri(exact_any)
                return exact_any, str(item["category"]) if item else None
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

    def warm_uri_in_live(self, uri: str, category_hint: str | None = None) -> bool:
        """Populate Live Remote Script's in-memory browser_uri_cache for a known URI without mutating SQLite."""
        item = self.store.get_item_by_uri(uri)
        cat = category_hint or (str(item["category"]) if item else None)
        if not cat:
            return False
        depth = max(2, min(8, int(item["depth"]))) if item and item.get("depth") else 4
        scan_id: str | None = None
        done = False
        try:
            for _ in range(200):
                payload: dict[str, Any] = {
                    "categories": [cat],
                    "max_depth": depth,
                    "time_budget_ms": 10.0,
                    "max_items": 500,
                }
                if scan_id is not None:
                    payload["scan_id"] = scan_id
                res = self.client.send_command(
                    "scan_browser_chunk", payload, timeout_sec=15.0, priority="background"
                )
                scan_id = res.get("scan_id")
                done = bool(res.get("done"))
                if any(str(it.get("uri", "")) == uri for it in (res.get("items") or [])):
                    return True
                if done:
                    break
            return False
        finally:
            if scan_id and not done:
                try:
                    self.client.send_command(
                        "close_browser_scan",
                        {"scan_id": scan_id},
                        timeout_sec=3.0,
                        priority="background",
                    )
                except Exception:
                    pass

    def load_device_with_warmup(
        self, payload: dict[str, Any], *, timeout_sec: float = 20.0
    ) -> dict[str, Any]:
        try:
            return self.client.send_command("load_device", payload, timeout_sec=timeout_sec)
        except AbletonError as exc:
            if exc.code == "ERR_DEVICE_NOT_FOUND" and payload.get("uri"):
                if self.warm_uri_in_live(str(payload["uri"]), payload.get("category_hint")):
                    return self.client.send_command("load_device", payload, timeout_sec=timeout_sec)
            raise

    def create_track_with_warmup(
        self, payload: dict[str, Any], *, timeout_sec: float = 20.0
    ) -> dict[str, Any]:
        try:
            return self.client.send_command("create_track", payload, timeout_sec=timeout_sec)
        except AbletonError as exc:
            if exc.code == "ERR_DEVICE_NOT_FOUND" and payload.get("device_uri"):
                if self.warm_uri_in_live(str(payload["device_uri"]), payload.get("category_hint")):
                    # Guard against an older un-restarted Remote Script that created the empty track before failing load_device
                    t_name = payload.get("name")
                    if t_name:
                        ov = self.client.send_command("get_project_overview", {}, timeout_sec=5.0)
                        for tr in reversed(ov.get("tracks") or []):
                            if tr.get("name") == t_name and not tr.get("devices"):
                                load_p: dict[str, Any] = {
                                    "track_ref": tr["index"],
                                    "uri": payload["device_uri"],
                                    "position": "end",
                                }
                                if payload.get("category_hint"):
                                    load_p["category_hint"] = payload["category_hint"]
                                ld = self.client.send_command("load_device", load_p, timeout_sec=timeout_sec)
                                return {
                                    "index": tr["index"],
                                    "kind": "track",
                                    "type": payload.get("track_type", "midi"),
                                    "name": tr["name"],
                                    "loaded_devices": ld.get("added_devices", []),
                                }
                    return self.client.send_command("create_track", payload, timeout_sec=timeout_sec)
            raise


_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")


def _sanitize_str(text: str) -> str:
    if _CONTROL_CHAR_RE.search(text):
        text = _CONTROL_CHAR_RE.sub("", text)
    if _SURROGATE_RE.search(text):
        text = _SURROGATE_RE.sub("", text)
    return text


def sanitize_json_value(value: Any) -> Any:
    """Recursively replace non-finite floats with None and strip invalid control/surrogate chars."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return _sanitize_str(value)
    if isinstance(value, dict):
        return {
            (_sanitize_str(k) if isinstance(k, str) else k): sanitize_json_value(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_json_value(v) for v in value]
    if hasattr(value, "item") and callable(value.item):
        try:
            return sanitize_json_value(value.item())
        except Exception:
            pass
    return value


def dump_json(payload: dict[str, Any]) -> str:
    return json.dumps(
        sanitize_json_value(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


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
