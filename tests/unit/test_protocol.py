"""Unit tests for 4-byte BE length-prefixed framing protocol and TCP client timeouts."""

from __future__ import annotations

import socket
import threading
import time

import pytest

from ableton_agent.client import AbletonClient
from ableton_agent.config import RuntimeConfig
from ableton_agent.protocol import (
    HEADER_STRUCT,
    MAX_FRAME_BYTES,
    AbletonProtocolError,
    AbletonTimeoutError,
    encode_frame,
    recv_frame,
    send_frame,
)


def test_encode_and_recv_frame_fragmented_unicode():
    payload = {
        "id": "req_1",
        "command": "create_track",
        "params": {"name": "电钢 Rhodes 🎹", "notes": [{"pitch": 60, "vel": 92}]},
    }
    raw = encode_frame(payload)
    s1, s2 = socket.socketpair()
    try:
        # Drip-feed bytes in tiny chunks to simulate TCP fragmentation
        def _sender():
            for i in range(0, len(raw), 5):
                s1.sendall(raw[i : i + 5])
                time.sleep(0.001)

        t = threading.Thread(target=_sender)
        t.start()
        decoded = recv_frame(s2)
        t.join()
        assert decoded == payload
    finally:
        s1.close()
        s2.close()


def test_reject_oversized_or_zero_length_frame():
    s1, s2 = socket.socketpair()
    try:
        s1.sendall(HEADER_STRUCT.pack(0))
        with pytest.raises(AbletonProtocolError):
            recv_frame(s2)
    finally:
        s1.close()
        s2.close()

    s1, s2 = socket.socketpair()
    try:
        s1.sendall(HEADER_STRUCT.pack(MAX_FRAME_BYTES + 1))
        with pytest.raises(AbletonProtocolError):
            recv_frame(s2)
    finally:
        s1.close()
        s2.close()


def test_client_per_command_timeout_respected(tmp_path):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)

    def _slow_server():
        conn, _ = srv.accept()
        try:
            req = recv_frame(conn)
            time.sleep(0.35)
            send_frame(conn, {"id": req["id"], "ok": True, "state_revision": 1, "result": {"slow": True}})
        except OSError:
            pass
        finally:
            conn.close()

    t = threading.Thread(target=_slow_server, daemon=True)
    t.start()

    cfg = RuntimeConfig(host="127.0.0.1", port=port, default_timeout_sec=10.0, data_dir=tmp_path)
    client = AbletonClient(cfg)
    try:
        with pytest.raises(AbletonTimeoutError):
            client.send_command("import_audio_clip", {}, timeout_sec=0.1)
    finally:
        client.close()
        srv.close()
        t.join(timeout=1.0)
