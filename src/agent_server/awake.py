"""Reading and setting macOS power state: pmset and ioreg."""

from __future__ import annotations

import logging
import re
import subprocess

log = logging.getLogger("daemon")

SUDO_HELP = "sudo -n pmset failed; add the sudoers rule with scripts/install_sudoers.py"


def run(cmd: list[str], timeout: float = 10) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)


def read_disablesleep() -> bool:
    out = run(["pmset", "-g"]).stdout
    return any(line.split()[:2] == ["SleepDisabled", "1"] for line in out.splitlines())


def write_disablesleep(on: bool) -> str | None:
    """Set disablesleep through the sudoers rule. Returns an error, or None."""
    try:
        r = run(["sudo", "-n", "/usr/bin/pmset", "-a", "disablesleep", "1" if on else "0"])
    except subprocess.TimeoutExpired:
        return "sudo -n pmset timed out"
    if r.returncode != 0:
        log.warning("sudo -n pmset -a disablesleep %d failed: %s", on, r.stderr.strip())
        return SUDO_HELP
    log.info("disablesleep set to %d", on)
    return None


def read_power() -> tuple[str, int | None]:
    """('ac' or 'battery', charge percent or None)."""
    out = run(["pmset", "-g", "batt"]).stdout
    source = "battery" if "'Battery Power'" in out else "ac"
    m = re.search(r"(\d+)%", out)
    return source, int(m.group(1)) if m else None


def read_lid_closed() -> bool:
    out = run(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"]).stdout
    return bool(re.search(r'"AppleClamshellState" = Yes', out))


def notify(text: str) -> None:
    script = f'display notification "{text}" with title "agent-server"'
    try:
        run(["osascript", "-e", script])
    except Exception:
        log.exception("notification failed")


def sleep_now() -> None:
    r = run(["pmset", "sleepnow"])
    log.info("pmset sleepnow: %s", (r.stdout + r.stderr).strip())
