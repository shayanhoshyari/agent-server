"""Running sessions: Claude's from `~/.claude/sessions/`, and the rows of the dashboard sections."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from agent_server.ui.poller import run_text
from agent_server.ui.style import CYAN, DIM, GREEN, PULSE, RED, WHITE, duration, fg, fit, link, rel_folder

SESSIONS_SECONDS = 5
SESSIONS_DIR = Path.home() / ".claude" / "sessions"


def read_sessions(folder: Path = SESSIONS_DIR, skip_parent: int | None = None) -> list[dict]:
    """Every running Claude Code session from its registry file, newest first, with its parent process ID."""
    try:
        ps = run_text(["ps", "-axo", "pid=,ppid="], timeout=5)
        parents = {int(a): int(b) for a, b in (line.split() for line in ps.splitlines() if line.strip())}
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        parents = {}
    sessions = []
    for f in folder.glob("*.json") if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text())
            pid = int(d["pid"])
            entry = {
                "pid": pid,
                "name": str(d["name"]),
                "cwd": str(d["cwd"]),
                "busy": d.get("status") == "busy",
                "started": float(d["startedAt"]) / 1000,
                "bridge": d.get("bridgeSessionId"),
                "ppid": parents.get(pid),
            }
            os.kill(pid, 0)
        except (OSError, ValueError, KeyError, TypeError):
            continue  # unreadable, missing a field, or its process is gone
        if skip_parent is not None and entry["ppid"] == skip_parent:
            continue
        sessions.append(entry)
    return sorted(sessions, key=lambda s: -s["started"])


def claude_rows(sessions: list[dict], rc_pid: int | None) -> list[dict]:
    """Claude sessions as rows for `session_lines`: phone when claude-rc is the parent."""
    return [
        {
            "name": s["name"],
            "cwd": s["cwd"],
            "state": "busy" if s["busy"] else "idle",
            "started": s["started"],
            "phone": rc_pid is not None and s["ppid"] == rc_pid,
            "url": f"https://claude.ai/code/{s['bridge']}" if s["bridge"] else None,
        }
        for s in sessions
    ]


def session_lines(
    what: str, rows: list[dict], repo: str | None, inner: int, tick: int, empty: str = "none running"
) -> tuple[str, list[str]]:
    """The divider title and the rows of a sessions section.

    Each row has `name`, `cwd`, `state` (busy, idle or error), `started`, `phone` and `url` (or None).
    """
    n, busy = len(rows), sum(s["state"] == "busy" for s in rows)
    title = f"{what} {fg(DIM, '·')} {n} session{'' if n == 1 else 's'} {fg(DIM, '·')} {busy} busy"
    if not rows:
        return title, [fg(DIM, empty)]
    names = [s["name"] for s in rows]
    folders = [rel_folder(s["cwd"], repo) for s in rows]
    ages = [duration(time.time() - s["started"]) if s["started"] is not None else "" for s in rows]
    tag_w = 7 if any(s["phone"] for s in rows) else 0  # "  phone"
    status_w = 5 if any(s["state"] == "error" for s in rows) else 4
    age_w = max(len(a) for a in ages)
    room = inner - 3 - 2 - tag_w - 2 - 2 - status_w - 3 - age_w - 1  # dot, gaps, status, age
    nw, fw = max(len(x) for x in names), max(len(x) for x in folders)
    if nw + fw > room:
        nw = min(nw, max(room // 2, room - fw))
        fw = max(4, room - nw)
    lines = []
    for s, name, folder, age in zip(rows, names, folders, ages, strict=True):
        if s["state"] == "busy":
            dot, status = fg(GREEN if tick % 2 == 0 else PULSE, "◉"), fg(GREEN, "busy".ljust(status_w))
        elif s["state"] == "error":
            dot, status = fg(RED, "●"), fg(RED, "error".ljust(status_w))
        else:
            dot, status = fg(DIM, "○"), fg(DIM, "idle".ljust(status_w))
        tag = fg(CYAN, "  phone") if s["phone"] else " " * tag_w
        shown = link(s["url"], fg(WHITE, fit(name, nw)))
        lines.append(f"{dot} {shown}{tag}  {fg(DIM, fit(folder, fw))}  {status}   {fg(DIM, age)}")
    return title, lines
