"""What the daemon wants, as saved in `state.json`, and the status lines."""

from __future__ import annotations

import json
import time
from pathlib import Path

from agent_server.client import describe
from agent_server.daemon import load_wanted, save_wanted


def test_old_rc_key_reads_as_claude_rc(tmp_path: Path) -> None:
    f = tmp_path / "state.json"
    f.write_text(json.dumps({"awake": True, "rc": True}))
    wanted = load_wanted(f)
    assert wanted == {"awake": True, "claude_rc": True, "codex_rc": False}
    save_wanted(wanted, f)
    assert json.loads(f.read_text()) == {"awake": True, "claude_rc": True, "codex_rc": False}


def test_new_key_wins_over_old(tmp_path: Path) -> None:
    f = tmp_path / "state.json"
    f.write_text(json.dumps({"rc": True, "claude_rc": False, "codex_rc": True}))
    assert load_wanted(f) == {"awake": False, "claude_rc": False, "codex_rc": True}


def test_missing_or_broken(tmp_path: Path) -> None:
    assert load_wanted(tmp_path / "none.json") == {"awake": False, "claude_rc": False, "codex_rc": False}
    (tmp_path / "bad.json").write_text("[1")
    assert load_wanted(tmp_path / "bad.json") == {"awake": False, "claude_rc": False, "codex_rc": False}


def server(**kw: object) -> dict:
    base = {
        "running": False,
        "pid": None,
        "since": None,
        "tries": 0,
        "max_tries": 3,
        "failed": False,
        "retry_at": None,
        "error": None,
    }
    return {**base, **kw}


def test_status_lines() -> None:
    since = time.time() - 600
    state = {
        "repo": str(Path.home() / "code" / "myrepo"),
        "wanted": {"awake": False, "claude_rc": True, "codex_rc": True},
        "awake": {"on": False, "power": "ac", "charge": 90, "lid_closed": False, "error": None},
        "claude_rc": server(running=True, pid=4821, since=since),
        "codex_rc": server(failed=True, error="codex not found on PATH", socket=None),
    }
    lines = describe(state)
    assert lines[0] == "awake      wanted OFF, off"
    assert lines[1].startswith("claude-rc  wanted ON, running since ")
    assert lines[1].endswith(", pid 4821, sessions start in ~/code/myrepo")
    assert lines[2] == "codex-rc   wanted ON, failed after 3 tries, see codex-rc.log (last: codex not found on PATH)"
    state["codex_rc"] = server(running=True, pid=4830, since=since, socket=None)
    assert describe(state)[2].endswith(", pid 4830, socket not found")
    state["codex_rc"]["socket"] = "/tmp/x.sock"
    assert describe(state)[2].endswith(", pid 4830, folder chosen on the phone")
