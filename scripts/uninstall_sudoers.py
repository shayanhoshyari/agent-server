#!/usr/bin/env -S uv run --quiet --no-project --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Undo install_sudoers.py: let the Mac sleep again and delete the sudo rule.

Run it after ./uninstall, which stops the daemon. Asks for your password:

  1. `sudo pmset -a disablesleep 0`, in case the Mac was left kept awake.
  2. Delete /etc/sudoers.d/agent-server.

Safe to re-run.
"""

import subprocess
from pathlib import Path

RULE_FILE = Path("/etc/sudoers.d/agent-server")


def main() -> None:
    if not RULE_FILE.exists():
        print("no sudo rule to remove")
        return
    subprocess.run(["sudo", "/usr/bin/pmset", "-a", "disablesleep", "0"], check=True)
    subprocess.run(["sudo", "rm", str(RULE_FILE)], check=True)
    print(f"removed {RULE_FILE}")


if __name__ == "__main__":
    main()
