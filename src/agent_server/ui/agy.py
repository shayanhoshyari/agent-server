"""Antigravity's usage limits and live conversations."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from agent_server.ui.codex import reset_text
from agent_server.ui.poller import Poller, run_text

AGY_DIR = Path.home() / ".gemini" / "antigravity-cli"


def limit_rows(text: str, now: datetime | None = None) -> list[dict]:
    groups = json.loads(text)["command"]["data"]["groups"]
    rows = []
    for group in groups:
        for bucket in group["buckets"]:
            window = bucket["window"]
            label = "week" if window == "weekly" else window
            if len(groups) > 1:
                label = f"{group['name']} {label}"
            reset = bucket.get("reset_time")
            remaining = bucket["remaining_fraction"]
            if isinstance(remaining, bool) or not isinstance(remaining, (int, float)) or not 0 <= remaining <= 1:
                raise ValueError("invalid remaining_fraction")
            rows.append(
                {
                    "label": label,
                    "pct": round(100 * (1 - remaining)),
                    "resets": reset_text(datetime.fromisoformat(reset).timestamp(), now) if reset else "",
                }
            )
    return rows


class AgyLimits(Poller):
    seconds = 120

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []

    def fetch(self) -> None:
        try:
            self.rows = limit_rows(run_text(["agy", "usage", "--json"], timeout=15))
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
            self.rows = []
        if not self.rows:
            raise RuntimeError("couldn't read agy usage")


def holders(text: str, folder: Path) -> dict[str, set[int]]:
    """Map each conversation DB stem to the processes holding the main DB open."""
    live: dict[str, set[int]] = {}
    pid = None
    for line in text.splitlines():
        if line.startswith("p"):
            pid = int(line[1:]) if line[1:].isdecimal() else None
        elif pid is not None and line.startswith("n/"):
            path = Path(line[1:])
            if path.parent == folder and path.suffix == ".db":
                live.setdefault(path.stem, set()).add(pid)
    return live


def workspace_folder(uris: str | None) -> str:
    try:
        first = json.loads(uris or "[]")[0]
        uri = urlsplit(first)
        return unquote(uri.path) if uri.scheme == "file" and uri.netloc in ("", "localhost") else ""
    except (ValueError, TypeError, IndexError, KeyError, AttributeError):
        return ""


def modified_at(value: str | None) -> float | None:
    try:
        return datetime.fromisoformat(value).timestamp() if value else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def session_details(path: Path, ids: list[str]) -> dict[str, dict]:
    """Read summaries only for live IDs. A missing file, table or column leaves rows without details."""
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1)) as db:
            placeholders = ",".join("?" for _ in ids)
            return {
                cid: {
                    "name": " ".join(title.split()) if isinstance(title, str) and title.strip() else "new",
                    "cwd": workspace_folder(uris),
                    "state": "busy" if status == "CASCADE_RUN_STATUS_RUNNING" else "idle",
                    "started": modified_at(modified),
                }
                for cid, title, uris, status, modified in db.execute(
                    "SELECT conversation_id, title, workspace_uris, status, last_modified_time "
                    f"FROM conversation_summaries WHERE conversation_id IN ({placeholders})",
                    ids,
                )
            }
    except sqlite3.Error:
        return {}


def session_rows(text: str, folder: Path) -> list[dict]:
    live = holders(text, folder / "conversations")
    if not live:
        return []
    details = session_details(folder / "conversation_summaries.db", list(live))
    blank = {"name": "new", "cwd": "", "state": "idle", "started": None}
    rows = [{"id": cid, "pids": pids, "url": None, **details.get(cid, blank)} for cid, pids in live.items()]
    return sorted(rows, key=lambda session: -(session["started"] or 0))


class AgySessions(Poller):
    seconds = 5

    def __init__(self) -> None:
        super().__init__()
        self.sessions: list[dict] = []

    def fetch(self) -> None:
        if not shutil.which("agy"):
            self.sessions = []
            raise RuntimeError("agy not found on PATH")
        try:
            result = subprocess.run(
                ["lsof", "-c", "agy", "-Fpn"], check=False, capture_output=True, text=True, errors="replace", timeout=5
            )
        except (OSError, subprocess.TimeoutExpired):
            self.sessions = []
            raise RuntimeError("couldn't read agy sessions") from None
        # lsof exits 1 when no process matches.
        if result.returncode not in (0, 1) or (result.returncode == 1 and result.stderr):
            self.sessions = []
            raise RuntimeError("couldn't read agy sessions")
        self.sessions = session_rows(result.stdout, AGY_DIR)

    def rows(self, rc_pid: int | None) -> list[dict]:
        return [{**session, "phone": rc_pid in session["pids"]} for session in self.sessions]
