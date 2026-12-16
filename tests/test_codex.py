"""The Codex client: WebSocket framing against a fake app-server, and the replies turned into rows."""

from __future__ import annotations

import json
import socket
import struct
import tempfile
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from agent_server import codex
from agent_server.ui.codex import limit_rows, reset_text, session_entry


def server_frame(payload: bytes, opcode: int = 0x1, fin: bool = True) -> bytes:
    """An unmasked server frame."""
    n = len(payload)
    head = bytes([(0x80 if fin else 0) | opcode])
    if n < 126:
        head += bytes([n])
    elif n < 1 << 16:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


def read_client_frame(conn: socket.socket, buf: bytearray) -> tuple[int, bytes]:
    def take(n: int) -> bytes:
        while len(buf) < n:
            chunk = conn.recv(65536)
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        out = bytes(buf[:n])
        del buf[:n]
        return out

    b0, b1 = take(2)
    assert b1 & 0x80, "client frames must be masked"
    n = b1 & 0x7F
    if n == 126:
        (n,) = struct.unpack(">H", take(2))
    elif n == 127:
        (n,) = struct.unpack(">Q", take(8))
    mask = take(4)
    return b0 & 0x0F, bytes(b ^ mask[i % 4] for i, b in enumerate(take(n)))


class FakeServer:
    """Answers `initialize`, then each request with `results[method]`, sending a ping, a notification
    and a fragmented reply along the way to exercise the client's reader."""

    def __init__(self, path: Path, results: dict[str, dict]) -> None:
        self.results = results
        self.seen: list[dict] = []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))
        self.sock.listen(1)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self) -> None:
        conn, _ = self.sock.accept()
        with conn:
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(4096)
            assert b"Upgrade: websocket" in head
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            buf = bytearray()
            while True:
                try:
                    op, data = read_client_frame(conn, buf)
                except EOFError:
                    return
                if op == 0x8:
                    return
                if op == 0xA:
                    continue  # our ping's pong
                msg = json.loads(data)
                self.seen.append(msg)
                if "id" not in msg:
                    continue
                result = {"userAgent": "fake"} if msg["method"] == "initialize" else self.results[msg["method"]]
                conn.sendall(server_frame(b"hi", 0x9))
                note = {"jsonrpc": "2.0", "method": "thread/status/changed", "params": {}}
                conn.sendall(server_frame(json.dumps(note).encode()))
                reply = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}).encode()
                mid = len(reply) // 2
                conn.sendall(server_frame(reply[:mid], 0x1, fin=False) + server_frame(reply[mid:], 0x0))


@pytest.fixture
def sock_path() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(dir="/tmp") as d:  # short: Unix socket paths are limited to ~104 bytes
        yield Path(d) / "s.sock"


def test_round_trip(sock_path: Path) -> None:
    big = "x" * 70000  # a 64-bit length
    fake = FakeServer(sock_path, {"thread/loaded/list": {"data": ["a", "b"]}, "thread/read": {"preview": big}})
    with codex.Connection(sock_path) as c:
        assert c.call("thread/loaded/list", {}) == {"data": ["a", "b"]}
        assert c.call("thread/read", {"threadId": "a", "pad": "y" * 300}) == {"preview": big}
    methods = [m["method"] for m in fake.seen]
    assert methods == ["initialize", "initialized", "thread/loaded/list", "thread/read"]
    init = fake.seen[0]["params"]
    assert init["clientInfo"]["name"] == "agent-server"
    assert init["capabilities"]["experimentalApi"] is True


def test_missing_socket(sock_path: Path) -> None:
    with pytest.raises(codex.CodexError):
        codex.call(sock_path, "thread/loaded/list")  # nothing listening


def test_masked_frame_lengths() -> None:
    mask = b"\x01\x02\x03\x04"
    for n, head_len in ((5, 2), (200, 4), (70000, 10)):
        f = codex.encode_frame(b"a" * n, mask=mask)
        assert f[0] == 0x81 and f[1] & 0x80
        assert len(f) == head_len + 4 + n


def test_limit_rows() -> None:
    now = datetime(2026, 12, 15, 22, 0)
    primary = datetime(2026, 12, 15, 23, 40).timestamp()
    secondary = datetime(2026, 12, 22, 11, 0).timestamp()
    result = {
        "rateLimits": {
            "primary": {"usedPercent": 4, "windowDurationMins": 300, "resetsAt": primary},
            "secondary": {"usedPercent": 3.4, "windowDurationMins": 10080, "resetsAt": secondary},
        }
    }
    assert limit_rows(result, now) == [
        {"label": "5h", "pct": 4, "resets": "11:40pm"},
        {"label": "week", "pct": 3, "resets": "Dec 22 at 11am"},
    ]
    assert limit_rows({"rateLimits": {"primary": None}}, now) == []
    assert reset_text(datetime(2026, 12, 16, 0, 5).timestamp(), now) == "Dec 16 at 12:05am"


def test_session_entry() -> None:
    base = {"id": "t", "cwd": "/r", "createdAt": 100, "status": {"type": "active", "activeFlags": []}}
    e = session_entry({**base, "name": None, "preview": "fix the\n  tests"}, phone=True)
    assert e is not None and e["name"] == "fix the tests" and e["state"] == "busy" and e["phone"]
    assert session_entry({**base, "name": "", "preview": ""}, phone=True) is None  # the phone's empty draft
    assert session_entry({**base, "name": "sub", "parentThreadId": "p"}, phone=False) is None
    err = session_entry({**base, "name": "x", "status": {"type": "systemError"}}, phone=False)
    assert err is not None and err["state"] == "error"
