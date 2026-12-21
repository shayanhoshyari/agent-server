"""`agent-server ui`: the loop, the keys, and the terminal setup."""

from __future__ import annotations

import json
import os
import select
import shutil
import signal
import subprocess
import sys
import termios
import time
import tty

from agent_server.client import connect, request
from agent_server.paths import NOT_RUNNING
from agent_server.ui.codex import CodexLimits, CodexSessions, Sockets
from agent_server.ui.draw import Sources, frame, screen
from agent_server.ui.mdviewer import MdViewers, mdv_name
from agent_server.ui.sessions import SESSIONS_SECONDS, read_sessions
from agent_server.ui.style import ASK_BACKGROUND, read_background
from agent_server.ui.usage import Usage

BACKGROUND_SECONDS = 5
KEYS = {"a": "awake", "r": "claude_rc", "c": "codex_rc", "g": "agy_rc"}


def run() -> int:
    s = connect()
    if s is None:
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    s.sendall(b'{"op": "watch"}\n')
    buf = b""
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    state: dict | None = None
    sockets = Sockets()
    src = Sources(Usage(), CodexLimits(sockets), CodexSessions(sockets), MdViewers())
    pollers = (src.usage, src.codex_limits, src.codex_sessions, src.agy_limits, src.agy_sessions, src.mdv)
    for poller in pollers:
        poller.start()
    sessions_at = 0.0
    note, note_until, tick = "", 0.0, 0
    # A resize writes a byte to this pipe, which wakes the select below at once.
    resized_r, resized_w = os.pipe()
    os.set_blocking(resized_w, False)
    signal.signal(signal.SIGWINCH, lambda *_: os.write(resized_w, b"x"))

    def say(text: str) -> None:
        nonlocal note, note_until
        note, note_until = text, time.time() + 4

    def draw() -> None:
        nonlocal sessions_at
        if time.monotonic() - sessions_at >= SESSIONS_SECONDS:
            src.claude_sessions, sessions_at = read_sessions(skip_parent=os.getpid()), time.monotonic()
        cols = shutil.get_terminal_size((80, 24)).columns
        lines = frame(state, src, tick, note if time.time() < note_until else "", cols)
        sys.stdout.write(screen(lines))
        sys.stdout.flush()

    try:
        tty.setcbreak(fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J" + ASK_BACKGROUND)
        draw()
        next_tick = time.monotonic() + 1
        while True:
            ready, _, _ = select.select([s, fd, resized_r], [], [], max(0, next_tick - time.monotonic()))
            if resized_r in ready:
                os.read(resized_r, 1024)
                sys.stdout.write("\x1b[2J")
            if s in ready:
                chunk = s.recv(65536)
                if not chunk:
                    state = None
                    say("daemon went away")
                    draw()
                    return 1
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    reply = json.loads(line)
                    if reply.get("ok"):
                        state = reply["state"]
                        phone = state["codex_rc"]["socket"]
                        if phone != sockets.phone:
                            # codex-rc's server came, went or moved: read Codex again
                            # now, not at the next poll (limits wait 2 min).
                            sockets.phone = phone
                            src.codex_limits.refresh()
                            src.codex_sessions.refresh()
            if fd in ready:
                key = os.read(fd, 1).decode(errors="ignore").lower()
                if key == "\x1b":
                    # The terminal's background color, or an arrow or other special key:
                    # read the whole escape sequence, so "\x1b[A" does not read as "a"
                    # and toggle awake.
                    rest = b""
                    while select.select([fd], [], [], 0.02)[0]:
                        rest += os.read(fd, 64)
                    read_background(rest.decode(errors="ignore"))
                    key = ""
                if state and key in KEYS:
                    part = KEYS[key]
                    if part not in state["wanted"]:
                        say("reload the daemon to enable agy-rc")
                        draw()
                        continue
                    say(f"turning {part.replace('_', '-')} {'off' if state['wanted'][part] else 'on'}...")
                    draw()
                    reply = request({"op": "set", part: not state["wanted"][part]})
                    if reply and not reply["ok"]:
                        say(f"error: {reply['error']}")
                    else:
                        note_until = 0
                elif key == "m":
                    for poller in pollers:
                        poller.refresh()
                    sessions_at = 0.0
                elif key.isdigit() and key != "0":
                    i = int(key) - 1
                    servers = src.mdv.servers
                    if i < len(servers):
                        subprocess.run(["open", servers[i]["url"]], check=False)
                        say(f"opened {mdv_name(servers[i], state['repo'] if state else None)}")
            if time.monotonic() >= next_tick:
                tick += 1
                next_tick = time.monotonic() + 1
                if tick % BACKGROUND_SECONDS == 0:
                    sys.stdout.write(ASK_BACKGROUND)
            draw()
    except KeyboardInterrupt:
        return 0
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, old)  # drops a background reply still unread
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        s.close()
