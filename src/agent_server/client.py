"""Requests to the daemon's socket, and the status lines."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from agent_server.paths import NOT_RUNNING, SOCK, SOCKET_SECONDS


def connect() -> socket.socket | None:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(str(SOCK))
    except (FileNotFoundError, ConnectionRefusedError):
        s.close()
        return None
    return s


def request(req: dict, timeout: float = 30) -> dict | None:
    s = connect()
    if s is None:
        return None
    with s:
        s.settimeout(timeout)
        s.sendall(json.dumps(req).encode() + b"\n")
        data = s.makefile().readline()
    return json.loads(data)


def on_off(v: bool) -> str:
    return "ON" if v else "OFF"


def home_short(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home) :] if path == home or path.startswith(home + "/") else path


def describe_server(r: dict, log: str, running: str | None) -> str:
    """A remote-control server's state after `wanted ...,`; `running` is the detail while it runs."""
    if r["running"]:
        since = datetime.fromtimestamp(r["since"]).strftime("%H:%M")
        return f"running since {since}, pid {r['pid']}" + (f", {running}" if running else "")
    if r["failed"]:
        if r["tries"] == 0:
            return f"failed: {r['error']}"
        out = f"failed after {r['max_tries']} tries, see {log}"
        return out + f" (last: {r['error']})" if r["error"] else out
    if r["retry_at"]:
        wait = max(0, round(r["retry_at"] - time.time()))
        return f"exited, try {r['tries']} of {r['max_tries']} in {wait} s, see {log}"
    return "stopped"


def codex_detail(x: dict) -> str:
    if x["socket"]:
        return "folder chosen on the phone"
    if x["since"] and time.time() - x["since"] < SOCKET_SECONDS + 1:
        return "looking for its socket"
    return "socket not found"


def agy_auth_warning(server: dict) -> str | None:
    auth = server["auth"]
    return f"signed out: {auth}" if auth and auth != "ok" else None


def describe(state: dict) -> list[str]:
    wanted, a = state["wanted"], state["awake"]
    if a["error"]:
        awake = f"error: {a['error']}"
    elif wanted["awake"] and a["power"] == "battery":
        awake = f"paused (on battery, {a['charge']}%)" if a["charge"] is not None else "paused (on battery)"
    elif a["on"]:
        awake = f"on (AC, lid {'closed' if a['lid_closed'] else 'open'})"
    else:
        awake = "off"
    claude = describe_server(state["claude_rc"], "claude-rc.log", f"sessions start in {home_short(state['repo'])}")
    codex = describe_server(state["codex_rc"], "codex-rc.log", codex_detail(state["codex_rc"]))
    lines = [
        f"awake      wanted {on_off(wanted['awake'])}, {awake}",
        f"claude-rc  wanted {on_off(wanted['claude_rc'])}, {claude}",
        f"codex-rc   wanted {on_off(wanted['codex_rc'])}, {codex}",
    ]
    if g := state.get("agy_rc"):
        detail = agy_auth_warning(g) or (f"as {g['name']}" if g["name"] else None)
        agy = describe_server(g, "agy-rc.log", detail)
        lines.append(f"agy-rc     wanted {on_off(wanted['agy_rc'])}, {agy}")
    return lines


def print_reply(reply: dict | None) -> int:
    if reply is None:
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    if not reply["ok"]:
        print(f"error: {reply['error']}", file=sys.stderr)
        return 1
    print("\n".join(describe(reply["state"])))
    return 0


def ancestors() -> set[int]:
    """This process and its ancestors, from `ps`."""
    out, p = set(), os.getpid()
    while p > 1 and p not in out:
        out.add(p)
        r = subprocess.run(["ps", "-o", "ppid=", "-p", str(p)], capture_output=True, text=True, check=False)
        try:
            p = int(r.stdout)
        except ValueError:
            break
    return out


def inside(state: dict, change: dict[str, bool], mine: set[int]) -> list[str]:
    """The servers `change` turns off that this process runs inside, by their CLI names."""
    return [
        key.replace("_", "-")
        for key in ("claude_rc", "codex_rc", "agy_rc")
        if change.get(key) is False and state.get(key, {}).get("pid") in mine
    ]
