"""Colors and text helpers shared by the ui's sections."""

from __future__ import annotations

import re
from pathlib import Path

from agent_server.client import home_short

GREEN, YELLOW, RED, DIM, ACCENT, CYAN, WHITE = 114, 221, 203, 244, 141, 117, 255
CSI_OR_OSC = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x1b]*\x1b\\")


def fg(color: int, text: str, bold: bool = False) -> str:
    return f"\x1b[{'1;' if bold else ''}38;5;{color}m{text}\x1b[0m"


def visible(text: str) -> int:
    return len(CSI_OR_OSC.sub("", text))


def clip(text: str, width: int) -> str:
    """Cut `text` to `width` visible columns, keeping escapes whole."""
    out, n, i = [], 0, 0
    while i < len(text) and n < width:
        m = CSI_OR_OSC.match(text, i)
        if m:
            out.append(m.group())
            i = m.end()
            continue
        out.append(text[i])
        n += 1
        i += 1
    if CSI_OR_OSC.sub("", text[i:]):  # visible text was cut: end on …
        for j in range(len(out) - 1, -1, -1):
            if not CSI_OR_OSC.fullmatch(out[j]):
                out[j] = "…"
                break
    return "".join(out) + "\x1b[0m"


def duration(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h {s % 3600 // 60}m"
    return f"{s // 86400}d {s % 86400 // 3600}h"


def fit(text: str, width: int) -> str:
    return text.ljust(width) if len(text) <= width else text[: max(0, width - 1)] + "…"


def link(url: str | None, text: str) -> str:
    return f"\x1b]8;;{url}\x1b\\{text}\x1b]8;;\x1b\\" if url else text


def pct_color(pct: int) -> int:
    return GREEN if pct < 50 else YELLOW if pct < 80 else RED


def bar(pct: int, cells: int) -> str:
    full = min(cells, round(pct / 100 * cells))
    return fg(pct_color(pct), "█" * full) + fg(238, "░" * (cells - full))


def rel_folder(path: str, repo: str | None) -> str:
    if repo and path == repo:
        return Path(repo).name
    if repo and path.startswith(repo + "/"):
        return path[len(repo) + 1 :]
    return home_short(path)
