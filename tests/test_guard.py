"""Refusing to turn off the remote-control server this command runs inside."""

from __future__ import annotations

import os

import pytest

from agent_server import __main__ as cli
from agent_server import client


def state(claude_pid: int | None, codex_pid: int | None, agy_pid: int | None = None) -> dict:
    return {"claude_rc": {"pid": claude_pid}, "codex_rc": {"pid": codex_pid}, "agy_rc": {"pid": agy_pid}}


def test_ancestors_include_this_process_and_its_parent() -> None:
    mine = client.ancestors()
    assert {os.getpid(), os.getppid()} <= mine


def test_inside_names_only_the_servers_turned_off_that_are_ancestors() -> None:
    s = state(10, 20)
    assert client.inside(s, {"claude_rc": False}, {1, 10}) == ["claude-rc"]
    assert client.inside(s, {"claude_rc": True}, {1, 10}) == []
    assert client.inside(s, {"codex_rc": False}, {1, 10}) == []
    off = {"awake": False, "claude_rc": False, "codex_rc": False}
    assert client.inside(s, off, {10, 20}) == ["claude-rc", "codex-rc"]
    assert client.inside(state(None, None), off, {10, 20}) == []


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Requests sent to a fake daemon whose claude-rc is this test process."""
    requests: list[dict] = []

    def request(req: dict, timeout: float = 30) -> dict:
        requests.append(req)
        return {"ok": True, "state": state(os.getpid(), None)}

    monkeypatch.setattr(client, "request", request)
    monkeypatch.setattr(client, "print_reply", lambda reply: 0)
    return requests


def test_off_refuses_inside_its_server(sent: list[dict], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.cmd_set({"claude_rc": False}) == 1
    assert [r["op"] for r in sent] == ["status"]
    assert "inside claude-rc" in capsys.readouterr().err


def test_force_and_other_parts_go_through(sent: list[dict]) -> None:
    assert cli.cmd_set({"claude_rc": False}, force=True) == 0
    assert cli.cmd_set({"codex_rc": False}) == 0
    assert cli.cmd_set({"awake": False}) == 0
    assert [r["op"] for r in sent] == ["set", "status", "set", "set"]


@pytest.mark.parametrize("change", [{"agy_rc": False}, {key: False for key in cli.PARTS.values()}])
def test_agy_refuses_off_from_inside(
    change: dict, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def request(req: dict) -> dict:
        assert req == {"op": "status"}
        return {"ok": True, "state": state(None, None, os.getpid())}

    monkeypatch.setattr(client, "request", request)
    assert cli.cmd_set(change) == 1
    assert "inside agy-rc" in capsys.readouterr().err
