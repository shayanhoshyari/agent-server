"""md-viewer servers, from `md-viewer list --json`."""

from __future__ import annotations

import json
import shutil
import time

from agent_server.ui.poller import Poller, run_text
from agent_server.ui.style import ACCENT, CYAN, DIM, RED, WHITE, fg, fit, link, rel_folder

MDV_SECONDS = 30


class MdViewers(Poller):
    """`md-viewer list --json`."""

    seconds = MDV_SECONDS

    def __init__(self) -> None:
        self.servers: list[dict] = []
        self.missing = False
        super().__init__()

    def fetch(self) -> None:
        exe = shutil.which("md-viewer")
        self.missing = exe is None
        if exe is None:
            self.servers = []
            return
        try:
            self.servers = json.loads(run_text([exe, "list", "--json"]))
        except Exception as e:
            raise RuntimeError(f"md-viewer list failed: {e}") from e


def mdv_name(server: dict, repo: str | None) -> str:
    return rel_folder(server["root"], repo)


def mdv_lines(mdv: MdViewers, repo: str | None, inner: int) -> tuple[str, list[str]]:
    """The divider title and the rows."""
    ago = "reading..." if mdv.busy or not mdv.read_at else f"{round(time.time() - mdv.read_at)}s ago"
    n = len(mdv.servers)
    title = f"md-viewer {fg(DIM, '·')} {n} server{'' if n == 1 else 's'} {fg(DIM, '· ' + ago)}"
    if mdv.error:
        return title, [fg(RED, mdv.error)]
    if mdv.missing:
        return "md-viewer", [fg(DIM, "md-viewer not found on PATH")]
    if not mdv.servers:
        return title, [fg(DIM, "none running")]
    names = [mdv_name(s, repo) for s in mdv.servers]
    longest_url = max(len(s["url"]) for s in mdv.servers)
    width = max(8, min(inner - 3 - 3 - 2 - longest_url - 1, max(len(x) for x in names)))
    rows = []
    for i, (s, name) in enumerate(zip(mdv.servers, names, strict=True), start=1):
        key = fg(ACCENT, str(i), True) if i <= 9 else " "
        rows.append(f"{key}  {fg(WHITE, fit(name, width))}  {link(s['url'], fg(CYAN, s['url']))}")
    return title, rows
