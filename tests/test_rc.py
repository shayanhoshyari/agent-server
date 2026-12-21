"""The supervised server: a command missing from PATH, and leftovers stopped at daemon start."""

from __future__ import annotations

import asyncio
import logging
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_server import daemon, rc


def make(tmp_path: Path, exe: str, args: list[str] | None = None) -> rc.Server:
    async def changed() -> None:
        pass

    return rc.Server(
        name="test-rc",
        exe=exe,
        args=args or [],
        cwd=tmp_path,
        env={"PATH": str(tmp_path)},
        out=logging.getLogger("test-rc"),
        stop_signal=signal.SIGINT,
        wanted=lambda: True,
        lock=asyncio.Lock(),
        changed=changed,
        extra={"socket": None},
    )


def test_server_env_sets_bash_startup_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BASH_ENV", raising=False)
    monkeypatch.setenv("VIRTUAL_ENV", "/example/venv")
    monkeypatch.setenv("SHELL", "/bin/zsh")
    env = daemon.server_env(shell="/bin/bash")
    assert env["BASH_ENV"] == str(Path.home() / ".bash_env")
    assert env["SHELL"] == "/bin/bash"
    assert "VIRTUAL_ENV" not in env

    monkeypatch.setenv("BASH_ENV", "/example/bash-startup")
    env = daemon.server_env()
    assert env["BASH_ENV"] == "/example/bash-startup"
    assert env["SHELL"] == "/bin/zsh"


def test_missing_command_fails_after_tries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rc, "RETRY_SECONDS", 0)
    monkeypatch.setenv("PATH", str(tmp_path))

    async def go() -> dict:
        s = make(tmp_path, "no-such-command-xv")
        await s.reconcile()
        while not s.failed:
            await asyncio.sleep(0.01)
        return s.snapshot()

    snap = asyncio.run(asyncio.wait_for(go(), 5))
    assert snap["failed"] and not snap["running"] and snap["pid"] is None
    assert snap["tries"] == rc.TRIES
    assert snap["error"] == "no-such-command-xv not found on PATH"
    assert snap["socket"] is None


def test_stop_strays_stops_a_leftover(tmp_path: Path) -> None:
    marker = f"xv-stray-{time.time_ns()}"
    script = "import signal, sys, time; signal.signal(signal.SIGINT, lambda *_: sys.exit(0)); time.sleep(60)"
    proc = subprocess.Popen([sys.executable, "-c", script, marker])
    try:
        time.sleep(0.3)
        make(tmp_path, "unused").stop_strays(marker)
        assert proc.wait(5) == 0  # exited through its SIGINT handler
    finally:
        if proc.poll() is None:
            proc.kill()
