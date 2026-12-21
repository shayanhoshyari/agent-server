"""The dashboard frame at narrow, usual and wide terminals."""

from __future__ import annotations

import re
import time

import pytest

from agent_server.ui import style
from agent_server.ui.codex import CodexLimits, CodexSessions, Sockets
from agent_server.ui.draw import Sources, frame
from agent_server.ui.mdviewer import MdViewers
from agent_server.ui.style import visible
from agent_server.ui.usage import Usage

REPO = "/Users/someone/code/myrepo"


def server(pid: int, since: float, **extra: object) -> dict:
    return {
        "running": True,
        "pid": pid,
        "since": since,
        "tries": 0,
        "max_tries": 3,
        "failed": False,
        "retry_at": None,
        "error": None,
        **extra,
    }


def state() -> dict:
    now = time.time()
    return {
        "repo": REPO,
        "wanted": {"awake": True, "claude_rc": True, "codex_rc": True, "agy_rc": True},
        "awake": {"on": True, "power": "ac", "charge": 92, "lid_closed": True, "error": None},
        "claude_rc": server(4821, now - 3 * 3600),
        "codex_rc": server(4830, now - 3 * 3600, socket="/tmp/codex-daemon-501/abc"),
        "agy_rc": server(4840, now - 3 * 3600, name="example-mac", auth="ok"),
    }


def sources() -> Sources:
    usage = Usage()  # not started: no thread, no `claude`
    usage.rows = [
        {"label": "session", "pct": 54, "resets": "7:10pm"},
        {"label": "week", "pct": 17, "resets": "Dec 8 at 11am"},
        {"label": "week Fable", "pct": 0, "resets": "Dec 8 at 11am"},
    ]
    sockets = Sockets()
    limits = CodexLimits(sockets)
    limits.rows = [
        {"label": "5h", "pct": 2, "resets": "2:51am"},
        {"label": "week", "pct": 2, "resets": "Dec 22 at 11am"},
    ]
    now = time.time()
    claude = [
        {
            "pid": 1,
            "name": "api-tests-78",
            "cwd": REPO + "/services/api",
            "busy": True,
            "started": now - 9000,
            "bridge": "abc",
            "ppid": 1,
        },
        {"pid": 2, "name": "myrepo-89", "cwd": REPO, "busy": False, "started": now - 240, "bridge": None, "ppid": 4821},
    ]
    codex = CodexSessions(sockets)
    codex.read_at = now
    codex.sessions = [
        {
            "id": "t1",
            "name": "Weight 1",
            "cwd": REPO + "/realms/weight",
            "state": "idle",
            "started": now - 720,
            "phone": True,
            "url": None,
        },
        {
            "id": "t2",
            "name": "Inspect shell env",
            "cwd": REPO,
            "state": "error",
            "started": now - 3780,
            "phone": False,
            "url": None,
        },
    ]
    mdv = MdViewers()
    mdv.read_at = now
    mdv.servers = [{"root": REPO, "url": "http://127.0.0.1:63774/"}]
    src = Sources(usage, limits, codex, mdv, claude_sessions=claude)
    src.agy_limits.rows = [{"label": "week", "pct": 35, "resets": "Dec 21 at 11am"}]
    src.agy_sessions.read_at = now
    src.agy_sessions.sessions = [
        {"name": "Review agent status", "cwd": REPO, "state": "busy", "started": now - 120, "pids": {4840}, "url": None}
    ]
    return src


def plain(lines: list[str]) -> str:
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x1b]*\x1b\\", "", "\n".join(lines))


@pytest.mark.parametrize("cols", [40, 80, 200])
def test_every_line_is_the_box_width(cols: int) -> None:
    lines = frame(state(), sources(), tick=0, note="", cols=cols)
    width = max(40, cols - 1)
    assert [visible(line) for line in lines] == [width] * len(lines)
    assert lines[0].startswith("\x1b[38;5;141m╭") and "╰" in lines[-1]


@pytest.mark.parametrize("cols", [40, 80, 200])
def test_without_the_daemon(cols: int) -> None:
    src = sources()
    src.claude_sessions = []
    lines = frame(None, src, tick=1, note="daemon went away", cols=cols)
    assert {visible(line) for line in lines} == {max(40, cols - 1)}


@pytest.mark.parametrize("cols", [40, 80, 200])
def test_fallbacks(cols: int) -> None:
    """codex-rc off and failing, Codex's servers down, limits unreadable."""
    s = state()
    s["wanted"]["codex_rc"] = True
    s["codex_rc"] = {**s["codex_rc"], "running": False, "pid": None, "since": None, "socket": None}
    s["codex_rc"].update(failed=True, tries=3, error="codex not found on PATH")
    src = sources()
    src.codex_sessions.sessions, src.codex_sessions.down = [], True
    src.codex_limits.rows, src.codex_limits.error = [], "couldn't read codex limits"
    lines = frame(s, src, tick=0, note="", cols=cols)
    assert {visible(line) for line in lines} == {max(40, cols - 1)}
    if cols >= 80:
        text = plain(lines)
        assert "codex not running" in text
        assert "couldn't read codex limits" in text
        assert "failed after 3 tries (codex not found on PATH)" in text


def test_parts_and_sections_at_80() -> None:
    text = plain(frame(state(), sources(), tick=0, note="", cols=80))
    assert "holding the Mac awake, lid closed" in text
    assert re.search(r"claude-rc +ON +up 3h 0m · pid 4821 · ", text)
    assert re.search(r"codex-rc +ON +up 3h 0m · pid 4830 +│", text)
    assert re.search(r"myrepo-89 +phone", text)
    assert "claude · 2 sessions · 1 busy" in text
    assert "codex · 2 sessions · 0 busy" in text
    assert re.search(r"Weight 1 +phone +realms/weight +idle", text)
    assert re.search(r"Inspect shell env +myrepo +error", text)
    assert re.search(r"agy-rc +ON +up 3h 0m · pid 4840 · example-mac", text)
    assert "agy · 1 session · 1 busy" in text
    assert re.search(r"Review agent status +phone +myrepo +busy", text)
    assert "http://127.0.0.1:63774/" in text


def test_limits_line_up_across_groups() -> None:
    lines = plain(frame(state(), sources(), tick=0, note="", cols=80)).splitlines()
    rows = [line for line in lines if "resets" in line]
    assert [line.split()[1] for line in rows[:1]] == ["claude"]
    assert any(line.split()[1:3] == ["codex", "5h"] for line in rows)
    assert any(line.split()[1:3] == ["agy", "week"] for line in rows)
    assert len({line.index("%") for line in rows}) == 1  # percents in one column
    assert len({line.index("resets") for line in rows}) == 1


def test_footer_shortens() -> None:
    wide = plain(frame(state(), sources(), tick=0, note="", cols=120)).splitlines()[-1]
    narrow = plain(frame(state(), sources(), tick=0, note="", cols=80)).splitlines()[-1]
    assert "m refresh · ctrl-c quit" in wide
    assert "g agy-rc · 1-9 open · m · ctrl-c" in narrow
    smallest = plain(frame(state(), sources(), tick=0, note="", cols=40)).splitlines()[-1]
    assert "a · r · c · g · 1-9 · m · ctrl-c" in smallest


def test_palette_follows_the_background(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(style, "light_background", False)
    style.read_background("]11;rgb:ffff/ffff/ffff\x1b\\")
    light = "".join(frame(state(), sources(), tick=0, note="", cols=80))
    assert "38;5;235m" in light and "38;5;255m" not in light
    style.read_background("[A")  # an arrow key changes nothing
    assert style.light_background
    style.read_background("]11;rgb:1e1e/1e1e/1e1e\x07")
    assert "38;5;255m" in "".join(frame(state(), sources(), tick=0, note="", cols=80))
