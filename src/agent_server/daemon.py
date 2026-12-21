"""The daemon: the socket server, what is wanted and actual, and the power and lid checks."""

from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import logging.handlers
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

from agent_server import agy, awake
from agent_server.paths import (
    AGY_RC_LOG,
    CLAUDE_RC_LOG,
    CODEX_RC_LOG,
    DAEMON_LOG,
    LOCK,
    SOCK,
    SOCKET_SECONDS,
    STATE_DIR,
    STATE_FILE,
)
from agent_server.rc import Server

POLL_SECONDS = 30
LOG_BYTES = 10 * 1024 * 1024
LOG_BACKUPS = 2
PARTS = ("awake", "claude_rc", "codex_rc", "agy_rc")

log = logging.getLogger("daemon")
claude_rc_out = logging.getLogger("claude-rc")
codex_rc_out = logging.getLogger("codex-rc")
agy_rc_out = logging.getLogger("agy-rc")


def load_wanted(path: Path = STATE_FILE) -> dict[str, bool]:
    try:
        data = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if "rc" in data and "claude_rc" not in data:  # the name before codex-rc came
        data["claude_rc"] = data["rc"]
    return {part: bool(data.get(part)) for part in PARTS}


def save_wanted(wanted: dict[str, bool], path: Path = STATE_FILE) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(wanted) + "\n")
    tmp.replace(path)


def server_env(shell: str | None = None) -> dict[str, str]:
    """The environment for a remote-control server, which its sessions inherit (see DESIGN.md)."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.setdefault("BASH_ENV", str(Path.home() / ".bash_env"))
    if shell:
        env["SHELL"] = shell
    return env


def listening_socket(pid: int) -> str | None:
    """The path of a Unix socket bound by process `pid`, from `lsof`."""
    try:
        r = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-U", "-F", "n"], check=False, capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in r.stdout.splitlines():
        if line.startswith("n/"):
            return line[1:]
    return None


class Awake:
    def __init__(self) -> None:
        self.on = False  # disablesleep as last read or set
        self.power = "ac"
        self.charge: int | None = None
        self.lid_closed = False
        self.error: str | None = None


class Daemon:
    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.rc_name = repo.name
        self.wanted = load_wanted()
        self.awake = Awake()
        self.watchers: set[asyncio.StreamWriter] = set()
        self.last_pushed: str | None = None
        self.lock = asyncio.Lock()
        self.done = asyncio.Event()
        self.stopping = False
        self.servers = {
            "claude_rc": Server(
                name="claude-rc",
                exe="claude",
                args=["remote-control", "--name", self.rc_name, "--no-create-session-in-dir"],
                cwd=repo,
                env=server_env(shell="/bin/bash"),
                out=claude_rc_out,
                stop_signal=signal.SIGTERM,
                wanted=lambda: self.wanted["claude_rc"],
                lock=self.lock,
                changed=self.push,
            ),
            "codex_rc": Server(
                name="codex-rc",
                exe="codex",
                args=[
                    "remote-control",
                    "--no-daemon",
                    "-c",
                    'approval_policy="never"',
                    "-c",
                    'sandbox_mode="danger-full-access"',
                ],
                cwd=repo,
                env=server_env(),  # Codex takes the shell from the login shell, not $SHELL
                out=codex_rc_out,
                stop_signal=signal.SIGINT,
                wanted=lambda: self.wanted["codex_rc"],
                lock=self.lock,
                changed=self.push,
                after_start=self.find_codex_socket,
                extra={"socket": None},
            ),
            "agy_rc": Server(
                name="agy-rc",
                exe="agy",
                args=["remote-control", "serve"],
                cwd=repo,
                env=server_env(shell="/bin/bash"),
                out=agy_rc_out,
                stop_signal=signal.SIGTERM,
                wanted=lambda: self.wanted["agy_rc"],
                lock=self.lock,
                changed=self.push,
                before_start=agy.start_blocker,
                after_start=self.read_agy_name,
                extra={"name": None, "auth": None},
            ),
        }

    async def check_agy(self) -> None:
        server = self.servers["agy_rc"]
        proc = server.proc
        if proc is None or proc.returncode is not None:
            return
        name, auth = await asyncio.to_thread(agy.read_status, proc.pid, server.cwd, server.env)
        if server.proc is proc and proc.returncode is None:
            server.extra.update(name=name, auth=auth)

    # Refresh the configured name before the first scheduled auth check.
    async def read_agy_name(self, proc: asyncio.subprocess.Process) -> None:
        server = self.servers["agy_rc"]
        name = await asyncio.to_thread(agy.read_name)
        if server.proc is proc and proc.returncode is None:
            server.extra["name"] = name
            await self.push()

    async def find_codex_socket(self, proc: asyncio.subprocess.Process) -> None:
        """codex-rc makes a new control socket each start, with no flag to name it: ask `lsof`."""
        server = self.servers["codex_rc"]
        deadline = asyncio.get_running_loop().time() + SOCKET_SECONDS
        while server.proc is proc and proc.returncode is None:
            path = await asyncio.to_thread(listening_socket, proc.pid)
            if path:
                log.info("codex-rc pid %d socket %s", proc.pid, path)
                server.extra["socket"] = path
                await self.push()
                return
            if asyncio.get_running_loop().time() >= deadline:
                log.warning("codex-rc pid %d: socket not found after %d s", proc.pid, SOCKET_SECONDS)
                return
            await asyncio.sleep(0.5)

    # ---- state

    def snapshot(self) -> dict:
        a = self.awake
        return {
            "repo": str(self.repo),
            "wanted": dict(self.wanted),
            "awake": {
                "on": a.on,
                "power": a.power,
                "charge": a.charge,
                "lid_closed": a.lid_closed,
                "error": a.error,
            },
            **{key: s.snapshot() for key, s in self.servers.items()},
        }

    async def push(self) -> None:
        line = json.dumps({"ok": True, "state": self.snapshot()})
        if line == self.last_pushed:
            return
        self.last_pushed = line
        for w in list(self.watchers):
            try:
                w.write(line.encode() + b"\n")
                await w.drain()
            except (ConnectionError, OSError):
                self.watchers.discard(w)

    # ---- awake

    def reconcile_awake(self) -> None:
        a = self.awake
        try:
            a.power, a.charge = awake.read_power()
            a.lid_closed = awake.read_lid_closed()
            a.on = awake.read_disablesleep()
        except Exception as e:
            log.exception("reading power state failed")
            a.error = f"reading power state failed: {e}"
            return
        want = self.wanted["awake"] and a.power == "ac"
        a.error = None
        if want == a.on:
            return
        err = awake.write_disablesleep(want)
        if err:
            a.error = err
            return
        a.on = want
        if self.wanted["awake"] and a.power == "battery":
            log.info("on battery: awake paused (lid %s)", "closed" if a.lid_closed else "open")
            awake.notify("Awake paused: on battery")
            if a.lid_closed:
                awake.sleep_now()

    # ---- requests

    async def apply(self, change: dict[str, bool]) -> None:
        async with self.lock:
            for key, s in self.servers.items():
                if change.get(key) and (s.failed or not self.wanted[key]):
                    s.reset()
            self.wanted.update(change)
            save_wanted(self.wanted)
            log.info("wanted: %s", self.wanted)
            if "awake" in change:
                self.reconcile_awake()
            for key, s in self.servers.items():
                if key in change:
                    await s.reconcile()
        await self.push()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        def reply(obj: dict) -> None:
            writer.write(json.dumps(obj).encode() + b"\n")

        try:
            line = await reader.readline()
            try:
                req = json.loads(line)
                op = req["op"]
            except (ValueError, KeyError, TypeError):
                reply({"ok": False, "error": "bad request"})
                return
            if op == "status":
                reply({"ok": True, "state": self.snapshot()})
            elif op == "set":
                change = {k: req[k] for k in PARTS if k in req}
                if not change or not all(isinstance(v, bool) for v in change.values()):
                    reply({"ok": False, "error": "set needs awake, claude_rc, codex_rc or agy_rc as booleans"})
                    return
                await self.apply(change)
                reply({"ok": True, "state": self.snapshot()})
            elif op == "watch":
                reply({"ok": True, "state": self.snapshot()})
                await writer.drain()
                self.watchers.add(writer)
                await reader.read()  # until the client goes away
                self.watchers.discard(writer)
            else:
                reply({"ok": False, "error": f"unknown op {op!r}"})
        except (ConnectionError, OSError):
            pass
        finally:
            self.watchers.discard(writer)
            try:
                await writer.drain()
                writer.close()
            except (ConnectionError, OSError):
                pass

    # ---- main loop

    async def poll(self) -> None:
        while True:
            await asyncio.sleep(POLL_SECONDS)
            async with self.lock:
                self.reconcile_awake()
            await self.check_agy()
            await self.push()

    async def shutdown(self) -> None:
        if self.stopping:
            return
        self.stopping = True
        log.info("stopping")
        async with self.lock:
            for s in self.servers.values():
                s.cancel_retry()
            await asyncio.gather(*(s.stop() for s in self.servers.values()))
            try:
                if awake.read_disablesleep():
                    awake.write_disablesleep(False)
            except Exception:
                log.exception("resetting disablesleep failed")
        self.done.set()

    async def main(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(self.shutdown()))
        log.info("started, pid %d, repo %s, wanted %s", os.getpid(), self.repo, self.wanted)
        self.servers["claude_rc"].stop_strays(f"remote-control --name {re.escape(self.rc_name)}( |$)")
        self.servers["codex_rc"].stop_strays("codex remote-control --no-daemon")
        async with self.lock:
            self.reconcile_awake()
            for s in self.servers.values():
                await s.reconcile()
        SOCK.unlink(missing_ok=True)
        server = await asyncio.start_unix_server(self.handle, path=str(SOCK))
        os.chmod(SOCK, 0o600)
        poller = asyncio.create_task(self.poll())
        await self.done.wait()
        poller.cancel()
        server.close()
        SOCK.unlink(missing_ok=True)
        log.info("stopped")


def rotating(path: Path) -> logging.Handler:
    h = logging.handlers.RotatingFileHandler(path, maxBytes=LOG_BYTES, backupCount=LOG_BACKUPS)
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    return h


def run(repo: str) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(STATE_DIR, 0o700)
    lock = open(LOCK, "w")  # noqa: SIM115 -- held for the daemon's lifetime
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another agent-server daemon is running", file=sys.stderr)
        return 1
    log.setLevel(logging.INFO)
    log.addHandler(rotating(DAEMON_LOG))
    if sys.stderr.isatty():
        log.addHandler(logging.StreamHandler())
    for out, path in ((claude_rc_out, CLAUDE_RC_LOG), (codex_rc_out, CODEX_RC_LOG), (agy_rc_out, AGY_RC_LOG)):
        out.setLevel(logging.INFO)
        out.addHandler(rotating(path))
        out.propagate = False
    try:
        asyncio.run(Daemon(Path(repo).expanduser().resolve()).main())
    except Exception:
        log.exception("daemon crashed")
        return 1
    return 0
