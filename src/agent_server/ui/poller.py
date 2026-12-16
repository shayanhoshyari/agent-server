"""A source the ui reads in a background thread."""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path


class Poller:
    """Runs `fetch` in a thread every `seconds`, or at once on `refresh`; keeps the last result or error."""

    seconds = 30.0

    def __init__(self) -> None:
        self.error: str | None = None
        self.read_at: float | None = None
        self.busy = False
        self.wake = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self.loop, daemon=True).start()

    def refresh(self) -> None:
        self.wake.set()

    def loop(self) -> None:
        while True:
            self.busy = True
            try:
                self.fetch()
                self.error = None
            except Exception as e:  # noqa: BLE001 - any failure becomes the section's one line
                self.error = str(e) or type(e).__name__
            self.read_at = time.time()
            self.busy = False
            self.wake.wait(self.seconds)
            self.wake.clear()

    def fetch(self) -> None:
        raise NotImplementedError


def run_text(argv: list[str], cwd: Path | None = None, timeout: float = 60) -> str:
    out = subprocess.run(
        argv, check=False, capture_output=True, text=True, timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL
    )
    if out.returncode != 0:
        raise RuntimeError((out.stderr.strip().splitlines() or [f"exit {out.returncode}"])[-1])
    return out.stdout
