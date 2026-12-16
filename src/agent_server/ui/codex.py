"""Codex's limits and sessions, asked of its app-servers: codex-rc's (phone) and Codex's own (terminal)."""

from __future__ import annotations

from datetime import datetime

from agent_server import codex
from agent_server.ui.poller import Poller

LIMITS_SECONDS = 120
SESSIONS_SECONDS = 5


class Sockets:
    """Where the two servers are. The ui sets `phone` from the daemon's state as it changes."""

    def __init__(self) -> None:
        self.phone: str | None = None

    def own(self) -> str:
        return str(codex.own_socket())


def reset_text(ts: float, now: datetime | None = None) -> str:
    """`7:10pm` today, else `Dec 22 at 11am`, as Claude's `/usage` writes it."""
    now = now or datetime.now()
    t = datetime.fromtimestamp(ts)
    clock = f"{t.hour % 12 or 12}{t.strftime(':%M') if t.minute else ''}{'am' if t.hour < 12 else 'pm'}"
    return clock if t.date() == now.date() else f"{t:%b} {t.day} at {clock}"


def limit_rows(result: dict, now: datetime | None = None) -> list[dict]:
    """`account/rateLimits/read`'s windows as rows: `primary` is `5h`, `secondary` is `week`."""
    limits = result.get("rateLimits") or {}
    rows = []
    for key, label in (("primary", "5h"), ("secondary", "week")):
        w = limits.get(key)
        if not isinstance(w, dict) or w.get("usedPercent") is None:
            continue
        resets = reset_text(w["resetsAt"], now) if w.get("resetsAt") else ""
        rows.append({"label": label, "pct": round(w["usedPercent"]), "resets": resets})
    return rows


class CodexLimits(Poller):
    """`account/rateLimits/read` on Codex's own server, or codex-rc's when that one does not answer."""

    seconds = LIMITS_SECONDS

    def __init__(self, sockets: Sockets) -> None:
        self.sockets = sockets
        self.rows: list[dict] = []
        super().__init__()

    def fetch(self) -> None:
        for path in (self.sockets.own(), self.sockets.phone):
            if not path:
                continue
            try:
                rows = limit_rows(codex.call(path, "account/rateLimits/read"))
            except codex.CodexError:
                continue
            if rows:
                self.rows = rows
                return
        raise RuntimeError("couldn't read codex limits")


def read_threads(path: str) -> list[dict]:
    """Every loaded thread on one server, as `thread/read` gives it."""
    threads = []
    with codex.Connection(path) as c:
        ids: list[str] = []
        cursor = None
        while True:
            page = c.call("thread/loaded/list", {"cursor": cursor} if cursor else {})
            ids += page.get("data") or []
            cursor = page.get("nextCursor")
            if not cursor:
                break
        for tid in ids:
            try:
                threads.append(c.call("thread/read", {"threadId": tid})["thread"])
            except (codex.CodexError, KeyError):
                continue  # unloaded since the list
    return threads


def session_entry(t: dict, phone: bool) -> dict | None:
    """A row's fields, or None for a thread the ui leaves out: a sub-agent, or the phone's empty draft."""
    if t.get("parentThreadId"):
        return None
    name = (t.get("name") or "").strip() or " ".join((t.get("preview") or "").split())
    if not name:
        return None
    status = (t.get("status") or {}).get("type")
    return {
        "id": t["id"],
        "name": name,
        "cwd": str(t.get("cwd") or ""),
        "state": {"active": "busy", "systemError": "error"}.get(status or "", "idle"),
        "started": float(t.get("createdAt") or 0),
        "phone": phone,
        "url": None,
    }


class CodexSessions(Poller):
    """`thread/loaded/list` and `thread/read` on both servers. A thread on codex-rc's is a phone one."""

    seconds = SESSIONS_SECONDS

    def __init__(self, sockets: Sockets) -> None:
        self.sockets = sockets
        self.sessions: list[dict] = []
        self.down = False  # neither server answered
        super().__init__()

    def fetch(self) -> None:
        found: dict[str, dict] = {}
        answered = False
        for path, phone in ((self.sockets.phone, True), (self.sockets.own(), False)):
            if not path:
                continue
            try:
                threads = read_threads(path)
            except codex.CodexError:
                continue
            answered = True
            for t in threads:
                e = session_entry(t, phone)
                if e and e["id"] not in found:  # loaded in both: listed once, as phone
                    found[e["id"]] = e
        self.down = not answered
        self.sessions = sorted(found.values(), key=lambda s: -s["started"])
