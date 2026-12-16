"""A small client for Codex's app-server: JSON-RPC over a WebSocket on a Unix socket, and `codex-rc pair`.

Stdlib only: masked client frames, unmasked server frames, text messages, pings answered. Each use
opens a connection, sends its requests, reads replies by id, skips notifications, and closes.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import sys
from datetime import datetime
from pathlib import Path

from agent_server import client

TIMEOUT = 5.0
CLIENT_NAME = "agent-server"


class CodexError(Exception):
    pass


def own_socket() -> Path:
    """Codex's own app-server, the one terminal `codex` sessions run in."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return home / "app-server-control" / "app-server-control.sock"


# ---- WebSocket framing


def encode_frame(payload: bytes, opcode: int = 0x1, mask: bytes | None = None) -> bytes:
    """One final client frame: always masked, as RFC 6455 requires of a client."""
    mask = mask if mask is not None else os.urandom(4)
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 1 << 16:
        head += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


class Frames:
    """Reads server frames from a socket, joining fragments into whole messages."""

    def __init__(self, sock: socket.socket, buf: bytes = b"") -> None:
        self.sock = sock
        self.buf = buf

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise CodexError("connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def frame(self) -> tuple[bool, int, bytes]:
        b0, b1 = self._take(2)
        n = b1 & 0x7F
        if n == 126:
            (n,) = struct.unpack(">H", self._take(2))
        elif n == 127:
            (n,) = struct.unpack(">Q", self._take(8))
        mask = self._take(4) if b1 & 0x80 else None
        data = self._take(n)
        if mask:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return bool(b0 & 0x80), b0 & 0x0F, data

    def message(self) -> str:
        parts: list[bytes] = []
        while True:
            fin, op, data = self.frame()
            if op == 0x8:
                raise CodexError("connection closed")
            if op == 0x9:  # ping
                self.sock.sendall(encode_frame(data, 0xA))
                continue
            if op == 0xA:  # pong
                continue
            parts.append(data)
            if fin:
                return b"".join(parts).decode()


# ---- JSON-RPC


class Connection:
    """One initialized app-server connection."""

    def __init__(self, path: str | Path, timeout: float = TIMEOUT) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.next_id = 0
        try:
            self.sock.connect(str(path))
            self.frames = self._upgrade()
            self.call(
                "initialize",
                {
                    "clientInfo": {"name": CLIENT_NAME, "title": None, "version": "0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            self.notify("initialized")
        except (OSError, CodexError, ValueError) as e:
            self.sock.close()
            raise CodexError(str(e) or type(e).__name__) from e

    def _upgrade(self) -> Frames:
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                "GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CodexError("connection closed during the upgrade")
            buf += chunk
        head, rest = buf.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 101 " not in status + " ":
            raise CodexError(f"upgrade refused: {status}")
        return Frames(self.sock, rest)

    def _send(self, msg: dict) -> None:
        self.sock.sendall(encode_frame(json.dumps(msg).encode()))

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def call(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        rid = self.next_id
        msg: dict = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._send(msg)
            while True:
                reply = json.loads(self.frames.message())
                if reply.get("id") != rid or "method" in reply:
                    continue  # a notification, or a request from the server
                if "error" in reply:
                    raise CodexError(reply["error"].get("message") or str(reply["error"]))
                return reply.get("result") or {}
        except (OSError, ValueError) as e:  # a timeout, a reset, or a message that is not JSON
            raise CodexError(str(e) or type(e).__name__) from e

    def close(self) -> None:
        try:
            self.sock.sendall(encode_frame(b"\x03\xe8", 0x8))
        except OSError:
            pass
        self.sock.close()

    def __enter__(self) -> Connection:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def call(path: str | Path, method: str, params: dict | None = None) -> dict:
    with Connection(path) as c:
        return c.call(method, params)


# ---- codex-rc pair


def pair() -> int:
    reply = client.request({"op": "status"})
    if reply is None or not reply.get("ok"):
        return client.print_reply(reply) or 1
    x = reply["state"]["codex_rc"]
    if not x["running"]:
        print("codex-rc is not running; turn it on with: agent-server codex-rc on", file=sys.stderr)
        return 1
    if not x["socket"]:
        print("codex-rc is running, but its socket was not found; see codex-rc.log", file=sys.stderr)
        return 1
    try:
        result = call(x["socket"], "remoteControl/pairing/start", {"manualCode": True})
    except CodexError as e:
        print(f"pairing failed: {e}", file=sys.stderr)
        return 1
    code = result.get("manualPairingCode")
    if not code:
        print(f"pairing gave no code: {json.dumps(result)}", file=sys.stderr)
        return 1
    expires = result.get("expiresAt")  # seconds
    when = f"   (expires {datetime.fromtimestamp(expires):%H:%M})" if isinstance(expires, int | float) else ""
    print(f"Pairing code: {code}{when}")
    print("On the phone: ChatGPT app → Codex → Connect computer → Enter code manually.")
    return 0
