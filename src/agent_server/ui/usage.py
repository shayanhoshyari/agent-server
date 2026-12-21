"""Usage limits: Claude's from `claude -p /usage`, and the dashboard's limit groups."""

from __future__ import annotations

import re
import shutil
from datetime import datetime

from agent_server.paths import STATE_DIR
from agent_server.ui.agy import AgyLimits
from agent_server.ui.codex import CodexLimits
from agent_server.ui.poller import Poller, run_text
from agent_server.ui.style import DIM, RED, WHITE, bar, fg, pct_color

USAGE_SECONDS = 120

USAGE_LINE = re.compile(
    r"^Current (?P<what>.+?): (?P<pct>\d+)% used(?: · (?!resets )[^·]*?)*(?: · resets (?P<when>.+?))?\s*$"
)


def usage_rows(text: str, today: datetime | None = None) -> list[dict]:
    """The `Current <what>: N% used [· <progress>] · resets <when>` lines of `/usage`, as label, percent and reset."""
    today = today or datetime.now()
    rows = []
    for line in text.splitlines():
        m = USAGE_LINE.match(line.strip())
        if not m:
            continue
        label = m["what"].replace(" (all models)", "")
        label = re.sub(r" \((.+)\)$", r" \1", label)
        when = re.sub(r"\s*\([^)]*\)$", "", m["when"] or "")  # the time zone
        when = re.sub(rf"^{today:%b} {today.day} at ", "", when)  # the date, when it is today
        rows.append({"label": label, "pct": int(m["pct"]), "resets": when})
    return rows


class Usage(Poller):
    """`claude -p /usage`: a local command, no model call. Run from the state folder so no project loads."""

    seconds = USAGE_SECONDS

    def __init__(self) -> None:
        self.rows: list[dict] = []
        super().__init__()

    def fetch(self) -> None:
        exe = shutil.which("claude")
        if exe is None:
            raise RuntimeError("claude not found on PATH")
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        rows = usage_rows(run_text([exe, "-p", "/usage", "--no-session-persistence"], cwd=STATE_DIR))
        if not rows:
            raise RuntimeError("couldn't read /usage")
        self.rows = rows


def group(rows: list[dict], error: str | None, reading: str) -> tuple[list[dict], str | None]:
    """A group's rows and the one line shown under them or instead of them."""
    if error and not rows:
        return [], fg(RED, error)
    if not rows:
        return [], fg(DIM, reading)
    return rows, fg(RED, error) if error else None


def usage_lines(usage: Usage, codex: CodexLimits, agy: AgyLimits, inner: int) -> list[str]:
    """The usage groups with bars, percents and resets lined up."""
    groups = [
        ("claude", *group(usage.rows, usage.error, "reading /usage...")),
        ("codex", *group(codex.rows, codex.error, "reading codex limits...")),
        ("agy", *group(agy.rows, agy.error, "reading agy usage...")),
    ]
    every = [r for _, rows, _ in groups for r in rows]
    gw = max(len(name) for name, _, _ in groups)
    lw = max((len(r["label"]) for r in every), default=0)
    rw = max((len("resets " + r["resets"]) if r["resets"] else 0 for r in every), default=0)
    cells = max(10, min(40, inner - 3 - gw - 2 - lw - 2 - 2 - 4 - 2 - rw - 1))
    lines: list[str] = []
    for name, rows, note in groups:
        if lines:
            lines.append("")
        label = fg(DIM, name.ljust(gw))
        for r in rows:
            resets = fg(DIM, "resets " + r["resets"]) if r["resets"] else ""
            pct = fg(pct_color(r["pct"]), f"{r['pct']:>3}%")
            lines.append(f"{label}  {fg(WHITE, r['label'].ljust(lw))}  {bar(r['pct'], cells)}  {pct}  {resets}")
            label = " " * gw
        if note:
            lines.append(f"{label}  {note}")
    return lines
