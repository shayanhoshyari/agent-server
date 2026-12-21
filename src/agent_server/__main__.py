"""Keep this Mac usable from the Claude, ChatGPT and Antigravity apps with the lid closed.

Four parts, each on or off on its own:
  awake      the Mac stays awake with the lid closed while on AC power
  claude-rc  one `claude remote-control` server runs in a folder you choose, named after it
  codex-rc   one `codex remote-control` server runs there too; the phone picks each session's folder
  agy-rc     one Antigravity remote-control server runs there too

A daemon run by launchd does all the work; every other command is a client that talks to it
over a Unix socket. DESIGN.md in the tool's folder is the spec.
"""

from __future__ import annotations

import argparse
import os
import sys

from agent_server import client
from agent_server.daemon import load_wanted
from agent_server.paths import AGY_RC_LOG, CLAUDE_RC_LOG, CODEX_RC_LOG

PARTS = {"awake": "awake", "claude-rc": "claude_rc", "codex-rc": "codex_rc", "agy-rc": "agy_rc"}
LOGS = {"claude-rc": CLAUDE_RC_LOG, "codex-rc": CODEX_RC_LOG, "agy-rc": AGY_RC_LOG}


def cmd_status() -> int:
    reply = client.request({"op": "status"})
    if reply is None:
        w = load_wanted()
        print(
            "daemon     not running; re-run the install that set it up (./install --repo PATH in agent-server's folder)"
        )
        for part, key in PARTS.items():
            print(f"{part.ljust(10)} wanted {client.on_off(w[key])}")
        return 1
    return client.print_reply(reply)


def cmd_set(change: dict[str, bool], force: bool = False) -> int:
    if not force and any(change.get(PARTS[part]) is False for part in LOGS):
        status = client.request({"op": "status"})
        if status and status["ok"]:
            for name in client.inside(status["state"], change, client.ancestors()):
                print(
                    f"error: this command runs inside {name}, so turning it off would end this session; "
                    "ask the user, then re-run with --force",
                    file=sys.stderr,
                )
                return 1
    return client.print_reply(client.request({"op": "set", **change}))


def cmd_logs(part: str) -> int:
    os.execvp("tail", ["tail", "-n", "50", "-F", str(LOGS[part])])


def main() -> int:
    parser = argparse.ArgumentParser(
        epilog="Agents: load the xv-agent-server skill first; it is the usage guide.",
        prog="agent-server",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("ui", help="live dashboard: toggles, md-viewer servers")
    sub.add_parser("status", help="status once, for agents")
    sub.add_parser("awake", help="turn awake on or off").add_argument("value", choices=["on", "off"])
    force = "with off: turn off the server this command runs inside, ending this session"
    p = sub.add_parser("claude-rc", help="turn claude-rc on or off, or tail its log")
    p.add_argument("value", choices=["on", "off", "logs"])
    p.add_argument("--force", action="store_true", help=force)
    p = sub.add_parser("codex-rc", help="turn codex-rc on or off, tail its log, or pair the phone")
    p.add_argument("value", choices=["on", "off", "logs", "pair"])
    p.add_argument("--force", action="store_true", help=force)
    p = sub.add_parser("agy-rc", help="turn agy-rc on or off, or tail its log")
    p.add_argument("value", choices=["on", "off", "logs"])
    p.add_argument("--force", action="store_true", help=force)
    sub.add_parser("on", help="all four parts on")
    sub.add_parser("off", help="all four parts off").add_argument("--force", action="store_true", help=force)
    p = sub.add_parser("daemon", help="run by launchd, not by hand")
    p.add_argument("--repo", required=True, help="folder the servers run in; claude-rc is named after it")
    args = parser.parse_args()

    match args.cmd:
        case None:
            parser.print_help()
            return 0
        case "claude-rc" | "codex-rc" | "agy-rc" if args.value == "logs":
            return cmd_logs(args.cmd)
        case "codex-rc" if args.value == "pair":
            from agent_server import codex

            return codex.pair()
        case "awake" | "claude-rc" | "codex-rc" | "agy-rc":
            return cmd_set({PARTS[args.cmd]: args.value == "on"}, getattr(args, "force", False))
        case "on" | "off":
            return cmd_set(dict.fromkeys(PARTS.values(), args.cmd == "on"), getattr(args, "force", False))
        case "ui":
            from agent_server.ui.app import run

            return run()
        case "status":
            return cmd_status()
        case "daemon":
            from agent_server import daemon

            return daemon.run(args.repo)
    return 2


if __name__ == "__main__":
    sys.exit(main())
