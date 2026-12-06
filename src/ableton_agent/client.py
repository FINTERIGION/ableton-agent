"""Thread-safe persistent framed TCP client for the Ableton Live 12 Remote Script."""

from __future__ import annotations

import itertools
import socket
import threading
from typing import Any

from ableton_agent import PROTOCOL_VERSION
from ableton_agent.config import RuntimeConfig, load_config
from ableton_agent.protocol import (
    ERR_INTERNAL,
    AbletonConnectionError,
    AbletonError,
    AbletonProtocolError,
    AbletonTimeoutError,
    recv_frame,
    send_frame,
)

# Commands that do not mutate Live state and are safe to retry once on a stale socket.
READ_ONLY_COMMANDS = frozenset(
    {
        "ping",
        "get_script_info",
        "get_project_overview",
        "get_musical_context",
        "get_track_detail",
        "get_drum_pads",
        "get_device_params",
        "inspect_device",
        "read_clip_notes",
        "scan_browser_chunk",
    }
)


class AbletonClient:
    """Persistent framed TCP client to 127.0.0.1:9877 with per-command timeouts."""

    def __init__(self, config: RuntimeConfig | None = None):
        self.config = config or load_config()
        self._lock = threading.RLock()
        self._sock: socket.socket | None = None
        self._id_counter = itertools.count(1)
        self._script_info: dict[str, Any] | None = None
        self._last_revision: int | None = None

    @property
    def last_revision(self) -> int | None:
        return self._last_revision

    @property
    def script_info(self) -> dict[str, Any] | None:
        return self._script_info

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None

    def _connect_locked(self, timeout_sec: float) -> socket.socket:
        if self._sock is not None:
            return self._sock
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(min(timeout_sec, 5.0))
        try:
            sock.connect((self.config.host, self.config.port))
        except OSError as exc:
            sock.close()
            raise AbletonConnectionError(
                f"Cannot connect to Ableton Live Remote Script at "
                f"{self.config.host}:{self.config.port} ({exc}). "
                "Ensure Ableton Live 12 is running, AbletonAgent is selected under "
                "Settings -> Link, Tempo & MIDI -> Control Surface, or run `ableton-agent doctor`."
            ) from exc
        self._sock = sock
        return sock

    def _exchange_locked(
        self,
        command: str,
        params: dict[str, Any],
        timeout_sec: float,
        priority: str,
    ) -> dict[str, Any]:
        req_id = f"req_{next(self._id_counter)}"
        # Give Remote Script slightly shorter queue timeout so structured ERR_TIMEOUT returns before socket timeout
        server_timeout = max(0.1, timeout_sec - min(0.5, timeout_sec * 0.1))
        request: dict[str, Any] = {
            "id": req_id,
            "protocol_version": PROTOCOL_VERSION,
            "command": command,
            "params": params,
            "timeout_sec": server_timeout,
            "priority": priority,
        }
        if self.config.auth_token:
            request["token"] = self.config.auth_token
        sock = self._connect_locked(timeout_sec)
        sock.settimeout(timeout_sec)
        send_frame(sock, request)
        response = recv_frame(sock)
        if response.get("id") != req_id:
            self.close()
            raise AbletonProtocolError(
                f"Mismatched response id: expected {req_id}, got {response.get('id')}"
            )
        if isinstance(response.get("state_revision"), int):
            self._last_revision = response["state_revision"]
        if not response.get("ok", False):
            err = response.get("error") or {}
            raise AbletonError(
                code=str(err.get("code") or ERR_INTERNAL),
                message=str(err.get("message") or "Unknown Remote Script error."),
                details=err.get("details") if isinstance(err.get("details"), dict) else {},
            )
        result = response.get("result")
        if not isinstance(result, dict):
            return {"value": result, "state_revision": self._last_revision}
        if self._last_revision is not None and "state_revision" not in result:
            result = {**result, "state_revision": self._last_revision}
        return result

    def send_command(
        self,
        command: str,
        params: dict[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
        priority: str = "interactive",
    ) -> dict[str, Any]:
        """Send a command to Ableton Live and return its structured result dict."""
        effective_timeout = (
            timeout_sec if timeout_sec is not None else self.config.default_timeout_sec
        )
        payload = params or {}
        with self._lock:
            had_existing_socket = self._sock is not None
            try:
                return self._exchange_locked(command, payload, effective_timeout, priority)
            except AbletonProtocolError:
                self.close()
                raise
            except (AbletonConnectionError, AbletonTimeoutError) as exc:
                self.close()
                # Retry once ONLY if the previous pooled socket had gone stale and either
                # this is a read-only command or we failed before completing a handshake.
                if had_existing_socket and command in READ_ONLY_COMMANDS and isinstance(
                    exc, AbletonConnectionError
                ):
                    return self._exchange_locked(command, payload, effective_timeout, priority)
                raise

    def handshake(self) -> dict[str, Any]:
        """Fetch script info and verify protocol compatibility."""
        info = self.send_command("get_script_info", {}, timeout_sec=5.0)
        remote_proto = info.get("protocol_version")
        if remote_proto != PROTOCOL_VERSION:
            raise AbletonProtocolError(
                f"Protocol version mismatch: client={PROTOCOL_VERSION}, remote={remote_proto}. "
                "Re-run `ableton-agent install --live-only` and restart Ableton Live."
            )
        self._script_info = info
        return info
