"""Antigravity's process checks, auth, usage JSON and live session DBs."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from agent_server import agy
from agent_server.ui.agy import AgySessions, limit_rows, session_rows
from agent_server.ui.codex import reset_text

PS = """\
  10 zsh   zsh -c agy remote-control serve
  11 agy   agy remote-control server
  12 agy   /path with spaces/bin/agy remote-control serve --flag
"""
LAUNCHCTL = """\
PID	Status	Label
412	0	com.google.antigravity-cli-daemon-other
-	0	com.example.other
512	0	com.google.antigravity-cli-daemon
"""


def test_process_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    assert agy.foreground_pid(PS) == 12
    assert agy.foreground_pid(PS.rsplit("\n", 2)[0]) is None
    assert agy.foreground_pid("13 agy agy remote-control serve") == 13
    assert agy.launchd_pid(LAUNCHCTL) == 512

    def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(argv, 0, LAUNCHCTL if argv[0] == "launchctl" else PS)

    monkeypatch.setattr(agy.subprocess, "run", run)
    assert agy.start_blocker() == "another agy server runs (pid 512); stop it with: agy remote-control stop"

    monkeypatch.setattr(
        agy.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, PS if argv[0] == "ps" else ""),
    )
    assert agy.start_blocker() == "another agy server runs (pid 12); stop it with: kill 12"


def test_auth_and_name(tmp_path: Path) -> None:
    assert agy.auth_text("Status: running\n PID: 12\n Auth: ok\n", 12) == "ok"
    status = "Status: running\n PID: 12\n Auth: unauthenticated (dial: connection refused)\n"
    assert agy.auth_text(status, 12) == "unauthenticated (dial: connection refused)"
    assert agy.auth_text(status, 13) is None
    assert agy.auth_text("Status: inactive\n", 12) is None
    config = tmp_path / "config.json"
    assert agy.read_name(config) is None
    config.write_text('{"userSettings": {"cliRemoteControlHostname": "example-mac"}}')
    assert agy.read_name(config) == "example-mac"


def test_usage_json() -> None:
    recorded = (Path(__file__).parent / "fixtures" / "agy-usage.json").read_text()
    now = datetime(2026, 12, 19)
    reset = reset_text(datetime.fromisoformat("2026-12-21T19:33:34Z").timestamp(), now)
    assert limit_rows(recorded, now) == [{"label": "week", "pct": 35, "resets": reset}]
    usage = json.loads(recorded)
    groups = usage["command"]["data"]["groups"]
    groups.append({"name": "Other Models", "buckets": [{"window": "day", "remaining_fraction": 1}]})
    assert limit_rows(json.dumps(usage), now) == [
        {"label": "Gemini Models week", "pct": 35, "resets": reset},
        {"label": "Other Models day", "pct": 0, "resets": ""},
    ]


def test_live_sessions_and_schema_fallback(tmp_path: Path) -> None:
    path = tmp_path / "conversation_summaries.db"
    convo = tmp_path / "conversations"
    listing = (
        f"p10\nn{convo}/busy.db\nn{convo}/new.db\nn{convo}/ignore.db-wal\np20\nn{convo}/busy.db\nn{tmp_path}/other.db\n"
    )
    assert not path.exists()
    assert [row["name"] for row in session_rows(listing, tmp_path)] == ["new", "new"]
    assert not path.exists()  # mode=ro never creates a missing database
    workspace = tmp_path / "a project"
    timestamp = "2026-12-15 07:11:03.225037+00:00"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT)")
        assert [row["name"] for row in session_rows(listing, tmp_path)] == ["new", "new"]
        for field in ("workspace_uris", "status", "last_modified_time"):
            db.execute(f"ALTER TABLE conversation_summaries ADD COLUMN {field} TEXT")
        db.executemany(
            "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)",
            [
                ("busy", "Working\nnow", json.dumps([workspace.as_uri()]), "CASCADE_RUN_STATUS_RUNNING", timestamp),
                ("closed", "Not live", "[]", "CASCADE_RUN_STATUS_IDLE", timestamp),
            ],
        )
        db.commit()
    source = AgySessions()
    source.sessions = session_rows(listing, tmp_path)
    rows = source.rows(20)
    assert [row["id"] for row in rows] == ["busy", "new"]
    assert rows[0]["name"] == "Working now"
    assert rows[0]["cwd"] == str(workspace)
    assert rows[0]["state"] == "busy"
    assert rows[0]["started"] == datetime.fromisoformat(timestamp).timestamp()
    assert rows[0]["phone"] is True and rows[0]["url"] is None
    assert rows[1]["name"] == "new" and rows[1]["cwd"] == "" and rows[1]["started"] is None
    assert rows[1]["phone"] is False
