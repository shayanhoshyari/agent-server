"""The frame: the box, the face, the part lines, and the sections."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

from agent_server.client import agy_auth_warning, home_short
from agent_server.paths import SOCKET_SECONDS
from agent_server.ui.agy import AgyLimits, AgySessions
from agent_server.ui.codex import CodexLimits, CodexSessions
from agent_server.ui.mdviewer import MdViewers, mdv_lines
from agent_server.ui.sessions import claude_rows, session_lines
from agent_server.ui.style import (
    ACCENT,
    CYAN,
    DIM,
    GREEN,
    PULSE,
    RED,
    TRACK,
    WHITE,
    YELLOW,
    clip,
    duration,
    fg,
    visible,
)
from agent_server.ui.usage import Usage, usage_lines


@dataclass
class Sources:
    """What the ui reads besides the daemon's state."""

    usage: Usage
    codex_limits: CodexLimits
    codex_sessions: CodexSessions
    mdv: MdViewers
    agy_limits: AgyLimits = field(default_factory=AgyLimits)
    agy_sessions: AgySessions = field(default_factory=AgySessions)
    claude_sessions: list[dict] = field(default_factory=list)


def battery_bar(charge: int, cells: int = 10) -> str:
    color = RED if charge < 20 else YELLOW if charge < 50 else GREEN
    full = round(charge / 100 * cells)
    return fg(color, "█" * full) + fg(TRACK, "░" * (cells - full)) + " " + fg(color, f"{charge}%")


def mood(state: dict | None, tick: int) -> tuple[str, str]:
    """The face and the words beside it."""
    if state is None:
        return fg(DIM, "(·_·)"), fg(DIM, "waiting for the daemon...")
    wanted, a = state["wanted"], state["awake"]
    if a["error"]:
        return fg(RED, "(°□°)", True), fg(RED, a["error"])
    if wanted["awake"] and a["power"] == "battery":
        return fg(YELLOW, "(•_•)", True), "on battery, letting the Mac sleep until it is plugged in"
    if a["on"]:
        face = "(-ᴗ-)" if tick % 6 == 0 else "(•ᴗ•)"
        lid = "lid closed" if a["lid_closed"] else "lid open"
        return fg(GREEN, face, True), f"holding the Mac awake, {lid}"
    z = ["z  ", "zZ ", "zZz", " Zz", "  z", "   "][tick % 6]
    return fg(DIM, "(-ᴗ-) ") + fg(CYAN, z), fg(DIM, "the Mac sleeps when the lid closes")


def part_lines(state: dict, tick: int) -> list[str]:
    wanted, a = state["wanted"], state["awake"]

    def head(dot_color: int, name: str, want: bool, dot: str = "●") -> str:
        flag = fg(WHITE, "ON ", True) if want else fg(DIM, "OFF")
        return f"{fg(dot_color, dot)} {fg(WHITE, name.ljust(10), True)} {flag}  "

    power = fg(CYAN, "AC ") if a["power"] == "ac" else fg(YELLOW, "BAT")
    if a["charge"] is not None:
        power += " " + battery_bar(a["charge"])
    power += "  " + fg(DIM, "lid closed" if a["lid_closed"] else "lid open")
    if a["error"]:
        awake = head(RED, "awake", wanted["awake"]) + fg(RED, "error, see above")
    elif wanted["awake"] and a["power"] == "battery":
        awake = head(YELLOW, "awake", True) + power
    elif a["on"]:
        awake = head(GREEN, "awake", wanted["awake"]) + power
    else:
        awake = head(DIM, "awake", wanted["awake"], "○") + power

    claude = server_line(head, state["claude_rc"], "claude-rc", wanted["claude_rc"], tick, home_short(state["repo"]))
    x = state["codex_rc"]
    if x["socket"]:
        codex_detail = None
    elif x["since"] and time.time() - x["since"] < SOCKET_SECONDS + 1:
        codex_detail = fg(DIM, "looking for its socket")
    else:
        codex_detail = fg(YELLOW, "socket not found")
    codex = server_line(head, x, "codex-rc", wanted["codex_rc"], tick, codex_detail)
    lines = [awake, claude, codex]
    if g := state.get("agy_rc"):
        warning = agy_auth_warning(g)
        detail = fg(YELLOW, warning) if warning else g["name"]
        lines.append(server_line(head, g, "agy-rc", wanted["agy_rc"], tick, detail, warned=bool(warning)))
    return lines


def server_line(head, r: dict, name: str, want: bool, tick: int, detail: str | None, *, warned: bool = False) -> str:
    """A remote-control server's part line: uptime, process ID and `detail` while it runs."""
    if r["running"]:
        pulse = YELLOW if warned else (GREEN if tick % 2 == 0 else PULSE)
        since = duration(time.time() - r["since"]) if r["since"] else "?"
        text = f"up {fg(WHITE, since, True)} {fg(DIM, '·')} pid {r['pid']}"
        if detail:
            text += f" {fg(DIM, '·')} {detail}"
        return head(pulse, name, want) + text
    if r["failed"]:
        if r["tries"] == 0:
            return head(RED, name, want) + fg(RED, f"failed: {r['error']}")
        last = f" ({r['error']})" if r["error"] else ""
        return head(RED, name, want) + fg(RED, f"failed after {r['max_tries']} tries{last}, see {name}.log")
    if r["retry_at"]:
        wait = max(0, round(r["retry_at"] - time.time()))
        return head(YELLOW, name, want) + fg(YELLOW, f"exited, try {r['tries']} of {r['max_tries']} in {wait}s")
    return head(DIM, name, want, "○") + fg(DIM, "stopped")


def footer(w: int) -> str:
    """The keys, with `m refresh` and `ctrl-c quit` shortened to their keys when the line would not fit."""

    def join(keys: list[tuple[str, str]]) -> str:
        return f" {fg(DIM, '·')} ".join(f"{fg(ACCENT, k, True)}{' ' + fg(DIM, v) if v else ''}" for k, v in keys)

    keys = [
        ("a", "awake"),
        ("r", "claude-rc"),
        ("c", "codex-rc"),
        ("g", "agy-rc"),
        ("1-9", "open"),
        ("m", "refresh"),
        ("ctrl-c", "quit"),
    ]
    full = join(keys)
    if visible(full) + 6 <= w:  # "╰─ " and " ─╯"
        return full
    short = join([*keys[:-2], ("m", ""), ("ctrl-c", "")])
    if visible(short) + 6 <= w:
        return short
    return join([(k, "") for k, _ in keys])


def frame(state: dict | None, src: Sources, tick: int, note: str, cols: int) -> list[str]:
    """The dashboard's lines, each exactly the box's width."""
    w = max(40, cols - 1)  # outer width; one column spare so the border never wraps
    inner = w - 2
    repo = state["repo"] if state else None

    def b(s: str) -> str:
        return fg(ACCENT, s)

    def rule(left: str, title: str, right: str, end: str = "") -> str:
        head = b(left + "─ ") + title + " "
        tail = (" " + end + b(" ─") if end else "") + b(right)
        return clip(head + b("─" * max(0, w - visible(head) - visible(tail))) + tail, w)

    def row(text: str = "", pad: int = 3) -> str:
        body = clip(" " * pad + text, inner)
        return b("│") + body + " " * max(0, inner - visible(body)) + b("│")

    clock = fg(DIM, datetime.now().strftime("%H:%M:%S"))
    lines = [rule("╭", fg(WHITE, "agent-server", True), "╮", clock), row()]
    face, words = mood(state, tick)
    lines += [row(f"{face}  {words}"), row()]
    if state:
        lines += [row(x) for x in part_lines(state, tick)]
        lines.append(row())
    lines += [row(x) for x in usage_lines(src.usage, src.codex_limits, src.agy_limits, inner)]
    lines.append(row())
    rc_pid = state["claude_rc"]["pid"] if state else None
    title, rows = session_lines("claude", claude_rows(src.claude_sessions, rc_pid), repo, inner, tick)
    lines += [rule("├", title, "┤"), *(row(x) for x in rows), row()]
    cs = src.codex_sessions
    if cs.down:
        empty = "codex not running"
    elif cs.read_at is None:
        empty = "reading..."
    else:
        empty = "none running"
    title, rows = session_lines("codex", cs.sessions, repo, inner, tick, empty)
    lines += [rule("├", title, "┤"), *(row(x) for x in rows), row()]
    a = src.agy_sessions
    agy_pid = state.get("agy_rc", {}).get("pid") if state else None
    empty = a.error or ("reading..." if a.read_at is None else "none running")
    title, rows = session_lines("agy", a.rows(agy_pid), repo, inner, tick, empty)
    lines += [rule("├", title, "┤"), *(row(x) for x in rows), row()]
    title, rows = mdv_lines(src.mdv, repo, inner)
    lines += [rule("├", title, "┤"), *(row(x) for x in rows), row()]
    if note:
        lines.append(row(fg(YELLOW, note)))
    lines.append(rule("╰", footer(w), "╯"))
    return lines


def screen(lines: list[str]) -> str:
    """The lines as one write that redraws the terminal in place."""
    return "\x1b[H" + "".join(line + "\x1b[K\r\n" for line in lines) + "\x1b[J"
