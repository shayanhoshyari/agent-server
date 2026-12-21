"""One supervised remote-control server: started as the daemon's child, restarted when it exits, stopped."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Awaitable, Callable, Coroutine
from pathlib import Path
from typing import Any

TRIES = 3
RETRY_SECONDS = 10
HEALTHY_SECONDS = 60
STOP_SECONDS = 10

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Za-z0-9]|\r")

log = logging.getLogger("daemon")


class Server:
    """A remote-control server the daemon keeps running while it is wanted.

    `exe` is found on PATH and run with `args` from `cwd`, in the environment `env`, with its output
    logged line by line to `out`. `wanted` says whether it should run; `lock` is the daemon's, held
    around a retry; `changed` pushes the new state to watchers. `after_start`, if given, runs as a
    task after each start, such as finding codex-rc's socket; what it learns goes in `extra`, which
    the snapshot carries and each start clears. `before_start` can block a launch with an error.
    """

    def __init__(
        self,
        name: str,
        exe: str,
        args: list[str],
        cwd: Path,
        env: dict[str, str],
        out: logging.Logger,
        stop_signal: int,
        wanted: Callable[[], bool],
        lock: asyncio.Lock,
        changed: Callable[[], Awaitable[None]],
        after_start: Callable[[asyncio.subprocess.Process], Coroutine[Any, Any, None]] | None = None,
        extra: dict | None = None,
        before_start: Callable[[], str | None] | None = None,
    ) -> None:
        self.name = name
        self.exe = exe
        self.args = args
        self.cwd = cwd
        self.env = env
        self.out = out
        self.stop_signal = stop_signal
        self.wanted = wanted
        self.lock = lock
        self.changed = changed
        self.after_start = after_start
        self.before_start = before_start
        self.blank = dict(extra or {})
        self.extra = dict(self.blank)
        self.proc: asyncio.subprocess.Process | None = None
        self.since: float | None = None
        self.tries = 0  # restarts since the last healthy run
        self.failed = False
        self.retry_at: float | None = None
        self.error: str | None = None
        self.retry_task: asyncio.Task | None = None
        self.stopping = False
        self.recent: list[str] = []

    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def snapshot(self) -> dict:
        p = self.proc
        return {
            "running": self.running(),
            "pid": p.pid if p and self.running() else None,
            "since": self.since,
            "tries": self.tries,
            "max_tries": TRIES,
            "failed": self.failed,
            "retry_at": self.retry_at,
            "error": self.error,
            **self.extra,
        }

    def reset(self) -> None:
        """Forget past failures, as `on` does."""
        self.cancel_retry()
        self.tries = 0
        self.failed = False
        self.error = None

    async def reconcile(self) -> None:
        if self.wanted():
            if not self.running() and not self.failed and self.retry_task is None:
                await self.start()
        else:
            self.reset()
            await self.stop()

    def cancel_retry(self) -> None:
        if self.retry_task:
            self.retry_task.cancel()
            self.retry_task = None
        self.retry_at = None

    async def start(self) -> None:
        exe = shutil.which(self.exe)
        cmd = [exe or self.exe, *self.args]
        log.info("starting %s: %s (cwd %s)", self.name, " ".join(cmd), self.cwd)
        if not exe:
            log.error("%s: %s not found on PATH %s", self.name, self.exe, os.environ.get("PATH", ""))
            self.out.info("failed to start: %s not found on PATH", self.exe)
            self.error = f"{self.exe} not found on PATH"
            self.exited(uptime=0)
            return
        if self.before_start:
            blocker = await asyncio.to_thread(self.before_start)
            if blocker:
                self.error = blocker
                self.failed = True
                self.tries = 0
                log.error("%s: %s", self.name, blocker)
                self.out.error("%s", blocker)
                return
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.cwd,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as e:
            log.error("%s failed to start: %s", self.name, e)
            self.out.info("failed to start: %s", e)
            self.error = str(e)
            self.exited(uptime=0)
            return
        self.proc = proc
        self.since = time.time()
        self.error = None
        self.recent.clear()
        self.extra = dict(self.blank)
        asyncio.create_task(self.read_output(proc))
        asyncio.create_task(self.wait(proc, self.since))
        if self.after_start:
            asyncio.create_task(self.after_start(proc))

    async def read_output(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout
        recent = self.recent
        while True:
            try:
                raw = await proc.stdout.readline()
            except (ValueError, asyncio.LimitOverrunError):
                continue
            if not raw:
                return
            for part in raw.decode(errors="replace").split("\r"):
                line = ANSI.sub("", part).rstrip()
                if not line.strip() or line in recent:
                    continue
                recent.append(line)
                del recent[:-12]
                self.out.info("%s", line)

    async def wait(self, proc: asyncio.subprocess.Process, started: float) -> None:
        code = await proc.wait()
        uptime = time.time() - started
        log.info("%s pid %d exited with %s after %.0f s", self.name, proc.pid, code, uptime)
        self.out.info("exited with %s", code)
        if self.proc is not proc:
            return
        self.since = None
        self.extra = dict(self.blank)
        if self.stopping or not self.wanted():
            await self.changed()
            return
        self.error = f"exited with {code}"
        self.exited(uptime)
        await self.changed()

    def exited(self, uptime: float) -> None:
        """An unexpected exit or a failed start: schedule a retry or give up."""
        if uptime >= HEALTHY_SECONDS:
            self.tries = 0
        if self.tries >= TRIES:
            self.failed = True
            self.retry_at = None
            log.error("%s failed after %d tries", self.name, TRIES)
            return
        self.tries += 1
        self.retry_at = time.time() + RETRY_SECONDS
        self.retry_task = asyncio.create_task(self.retry())

    async def retry(self) -> None:
        await asyncio.sleep(RETRY_SECONDS)
        async with self.lock:
            self.retry_task = None
            self.retry_at = None
            if self.wanted() and not self.running():
                log.info("%s try %d of %d", self.name, self.tries, TRIES)
                await self.start()
            await self.changed()

    async def stop(self) -> None:
        proc = self.proc
        if proc is None or proc.returncode is not None:
            return
        log.info("stopping %s pid %d", self.name, proc.pid)
        self.stopping = True
        try:
            proc.send_signal(self.stop_signal)
            try:
                await asyncio.wait_for(proc.wait(), STOP_SECONDS)
            except TimeoutError:
                log.warning(
                    "%s pid %d ignored %s; killing it", self.name, proc.pid, signal.Signals(self.stop_signal).name
                )
                proc.kill()
                await proc.wait()
        except ProcessLookupError:
            pass
        finally:
            self.stopping = False
            self.since = None
            self.extra = dict(self.blank)

    def stop_strays(self, pattern: str) -> None:
        """Stop processes matching `pattern` (a `pgrep -f` regex) that this daemon did not start."""
        r = subprocess.run(["pgrep", "-f", pattern], check=False, capture_output=True, text=True, timeout=10)
        for pid in (int(p) for p in r.stdout.split()):
            log.warning("stopping stray %s pid %d", self.name, pid)
            try:
                os.kill(pid, self.stop_signal)
            except ProcessLookupError:
                pass
