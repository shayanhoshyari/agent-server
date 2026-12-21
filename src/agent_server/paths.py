"""The state folder, its files, and the constants more than one module uses."""

from __future__ import annotations

import os
from pathlib import Path

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "agent-server"
STATE_FILE = STATE_DIR / "state.json"
SOCK = STATE_DIR / "daemon.sock"
LOCK = STATE_DIR / "daemon.lock"
DAEMON_LOG = STATE_DIR / "daemon.log"
CLAUDE_RC_LOG = STATE_DIR / "claude-rc.log"
CODEX_RC_LOG = STATE_DIR / "codex-rc.log"
AGY_RC_LOG = STATE_DIR / "agy-rc.log"

# How long the daemon looks for codex-rc's control socket after a start.
SOCKET_SECONDS = 10

NOT_RUNNING = (
    "the agent-server daemon is not running; re-run the install that set it up "
    "(./install --repo PATH in agent-server's folder)"
)
