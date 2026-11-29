"""Self-contained 4-byte BE length-prefixed UTF-8 JSON framing for Live 12 Remote Script."""

import json
import struct

HEADER_STRUCT = struct.Struct(">I")
MAX_FRAME_BYTES = 16 * 1024 * 1024


class FramingError(Exception):
    """Raised when an incoming or outgoing TCP frame is malformed."""


def encode_frame(payload):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME_BYTES:
        raise FramingError("Outgoing frame exceeds 16 MiB limit: %d" % len(body))
    return HEADER_STRUCT.pack(len(body)) + body


def recv_exact(sock, n, allow_idle_timeout=False):
    chunks = []
    remaining = n
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except TimeoutError as exc:
            if allow_idle_timeout and remaining == n:
                raise
            raise FramingError(
                "Timed out mid-frame after reading %d/%d bytes" % (n - remaining, n)
            ) from exc
        if not chunk:
            raise EOFError("Peer closed TCP connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_frame(sock):
    header = recv_exact(sock, HEADER_STRUCT.size, allow_idle_timeout=True)
    (length,) = HEADER_STRUCT.unpack(header)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise FramingError("Invalid incoming frame length: %d" % length)
    body = recv_exact(sock, length, allow_idle_timeout=False)
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FramingError("Malformed JSON frame payload: %s" % exc) from exc
    if not isinstance(data, dict):
        raise FramingError("Expected JSON object in frame")
    return data


def send_frame(sock, payload):
    sock.sendall(encode_frame(payload))
