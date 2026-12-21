"""Antigravity's local server checks and configured name."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

LAUNCHD_LABEL = "com.google.antigravity-cli-daemon"
CONFIG = Path.home() / ".gemini" / "config" / "config.json"
SERVE_COMMAND = re.compile(r"^(?:.*/)?agy\s+remote-control\s+serve(?:\s|$)")


def launchd_pid(text: str) -> int | None:
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[2] == LAUNCHD_LABEL and fields[0].isdecimal():
            return int(fields[0]) or None
    return None


def foreground_pid(text: str) -> int | None:
    for line in text.splitlines():
        fields = line.split(maxsplit=2)
        if len(fields) == 3 and fields[0].isdecimal() and fields[1] == "agy" and SERVE_COMMAND.match(fields[2]):
            return int(fields[0])
    return None


def start_blocker() -> str | None:
    """Report another server or a failed process check without touching any processes."""
    for argv, parse in (
        (["launchctl", "list"], launchd_pid),
        (["ps", "-axww", "-o", "pid=,ucomm=,command="], foreground_pid),
    ):
        try:
            result = subprocess.run(argv, check=True, capture_output=True, text=True, timeout=5, errors="replace")
        except (OSError, subprocess.SubprocessError):
            return f"couldn't check for another agy server with {argv[0]}"
        if pid := parse(result.stdout):
            stop = "agy remote-control stop" if parse is launchd_pid else f"kill {pid}"
            return f"another agy server runs (pid {pid}); stop it with: {stop}"
    return None


def read_name(path: Path = CONFIG) -> str | None:
    try:
        name = json.loads(path.read_text())["userSettings"]["cliRemoteControlHostname"]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return name.strip() or None if isinstance(name, str) else None


def auth_text(text: str, pid: int) -> str | None:
    fields = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return (fields.get("Auth") or None) if fields.get("PID") == str(pid) else None


def read_status(pid: int, cwd: Path, env: dict[str, str]) -> tuple[str | None, str | None]:
    try:
        result = subprocess.run(
            ["agy", "server", "status"],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return read_name(), None
    return read_name(), auth_text(result.stdout, pid)
