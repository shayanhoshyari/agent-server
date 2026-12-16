"""Parsing the text of `claude -p /usage`."""

from __future__ import annotations

from datetime import datetime

from agent_server.ui.usage import usage_rows

USAGE = """\
You are currently using your subscription to power your Claude Code usage

Current session: 30% used · 3h 35m of 5h · resets Dec 15 at 11:40pm (America/Los_Angeles)
Current week (all models): 11% used · day 1 of 7 · resets Dec 22 at 11am (America/Los_Angeles)
Current week (Fable): 0% used · resets Dec 22 at 11am (America/Los_Angeles)

What's contributing to your usage?
  39%  See what fills your context · run /context
"""


def test_rows() -> None:
    assert usage_rows(USAGE, today=datetime(2026, 12, 15)) == [
        {"label": "session", "pct": 30, "resets": "11:40pm"},
        {"label": "week", "pct": 11, "resets": "Dec 22 at 11am"},
        {"label": "week Fable", "pct": 0, "resets": "Dec 22 at 11am"},
    ]


def test_without_progress_or_reset() -> None:
    rows = usage_rows("Current session: 54% used · resets 7:10pm (UTC)\nCurrent week: 5% used\n")
    assert rows == [{"label": "session", "pct": 54, "resets": "7:10pm"}, {"label": "week", "pct": 5, "resets": ""}]


def test_nothing_matches() -> None:
    assert usage_rows("Usage is unavailable") == []
