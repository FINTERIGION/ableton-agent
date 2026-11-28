"""Length-prefixed UTF-8 JSON framing protocol between MCP server and Live Remote Script."""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

HEADER_STRUCT = struct.Struct(">I")
MAX_FRAME_BYTES = 16 * 1024 * 1024  # 16 MiB hard safety cap

# Structured error codes shared between Remote Script and MCP server
ERR_CONNECTION = "ERR_CONNECTION"
ERR_TIMEOUT = "ERR_TIMEOUT"
ERR_PROTOCOL = "ERR_PROTOCOL"
ERR_REVISION_MISMATCH = "ERR_REVISION_MISMATCH"
ERR_TRACK_NOT_FOUND = "ERR_TRACK_NOT_FOUND"
ERR_DEVICE_NOT_FOUND = "ERR_DEVICE_NOT_FOUND"
ERR_CLIP_NOT_FOUND = "ERR_CLIP_NOT_FOUND"
ERR_INVALID_PARAM = "ERR_INVALID_PARAM"
ERR_LOM_UNSUPPORTED = "ERR_LOM_UNSUPPORTED"
ERR_UNKNOWN_COMMAND = "ERR_UNKNOWN_COMMAND"
ERR_BUSY = "ERR_BUSY"
ERR_INTERNAL = "ERR_INTERNAL"


class AbletonError(Exception):
    """Base error for Ableton Live bridge failures."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class AbletonConnectionError(AbletonError):
    """Raised when the local TCP connection to Ableton Live cannot be established or drops."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(ERR_CONNECTION, message, details)


class AbletonTimeoutError(AbletonError):
    """Raised when a Live command exceeds its per-command timeout."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(ERR_TIMEOUT, message, details)


class AbletonProtocolError(AbletonError):
    """Raised on malformed or oversized frames."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(ERR_PROTOCOL, message, details)


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode a JSON-serializable dict into a 4-byte BE length-prefixed UTF-8 frame."""
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise AbletonProtocolError(
            f"Frame size {len(body)} exceeds max {MAX_FRAME_BYTES} bytes."
        )
    return HEADER_STRUCT.pack(len(body)) + body


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes from a blocking socket, raising on EOF or timeout."""
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except TimeoutError as exc:
            raise AbletonTimeoutError("Timed out waiting for response from Ableton Live.") from exc
        except OSError as exc:
            raise AbletonConnectionError(f"Socket read error: {exc}") from exc
        if not chunk:
            raise AbletonConnectionError("Ableton Live closed the TCP connection unexpectedly.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_frame(sock: socket.socket) -> dict[str, Any]:
    """Read and decode a single 4-byte BE length-prefixed JSON frame."""
    header = recv_exact(sock, HEADER_STRUCT.size)
    (length,) = HEADER_STRUCT.unpack(header)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise AbletonProtocolError(f"Invalid incoming frame length: {length}")
    body = recv_exact(sock, length)
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AbletonProtocolError(f"Malformed JSON payload: {exc}") from exc
    if not isinstance(data, dict):
        raise AbletonProtocolError("Expected JSON object frame.")
    return data


def send_frame(sock: socket.socket, payload: dict[str, Any]) -> None:
    """Send a framed JSON payload completely."""
    frame = encode_frame(payload)
    try:
        sock.sendall(frame)
    except TimeoutError as exc:
        raise AbletonTimeoutError("Timed out sending request to Ableton Live.") from exc
    except OSError as exc:
        raise AbletonConnectionError(f"Socket write error: {exc}") from exc
