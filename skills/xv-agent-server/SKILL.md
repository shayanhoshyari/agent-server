---
name: xv-agent-server
description: Check or change whether this Mac can be used from the Claude and ChatGPT phone apps with the lid closed - the Mac kept awake on AC power ("awake"), a `claude remote-control` server that lets the Claude app start new sessions ("claude-rc"), and a `codex remote-control` server that lets the ChatGPT app start Codex sessions ("codex-rc"). Use this when asked whether the phone server is up, to turn any part on or off ("let the Mac sleep again", "start the phone server", "start codex remote"), to pair the ChatGPT app with this Mac, or why the phone shows the Mac as offline.
---

# Phone server

A daemon kept up by launchd does the work; the `agent-server` command talks to it. Its install scripts are in the tool's `scripts/`, `$(dirname "$(dirname "$(realpath "$(command -v agent-server)")")")/scripts`. [DESIGN.md](../../DESIGN.md) is the spec.

```bash
agent-server status              # all three parts, wanted and actual
agent-server awake on|off
agent-server claude-rc on|off|logs
agent-server codex-rc on|off|logs|pair
agent-server on|off              # all three together
```

- Each `on` or `off` prints the status after the change. Report the status lines back as they are.
- **Before turning claude-rc or codex-rc off** (or `off` for all), check whether this session was started from the phone through that server. This prints `claude-rc` or `codex-rc` if one of this session's ancestors is that server:

  ```bash
  p=$PPID; while [ "$p" -gt 1 ]; do c=$(ps -o command= -p "$p"); case "$c" in *"claude remote-control --name"*) echo claude-rc;; *"codex remote-control --no-daemon"*) echo codex-rc;; esac; p=$(ps -o ppid= -p "$p" | tr -d ' '); done
  ```

  If it prints the server being turned off, that ends this session along with every other one started from the phone through it: warn and confirm first. Sessions started with `claude` or `codex` in a terminal stay either way.
- **Pairing the ChatGPT app.** When the phone asks for a code to connect to this Mac, run `agent-server codex-rc pair` and give the user the code it prints, with its expiry and the line saying where to enter it. It needs codex-rc running. Pairing is needed once, not after each restart.
- `awake` is paused on battery by design, not an error; it comes back when the Mac is plugged in.
- `error: sudo -n pmset failed` means the sudoers rule is missing: ask the user to run `scripts/install_sudoers.py` themselves, since it asks for their password. Do not run `sudo` yourself.
- `failed after 3 tries`: read the end of that server's log (`~/.local/state/agent-server/claude-rc.log` or `codex-rc.log`) for the reason, then `claude-rc on` or `codex-rc on` to try again. `codex not found on PATH` means `codex` is not on the `PATH` the install gave the daemon.
- `socket not found` for codex-rc: the server runs, but pairing and the dashboard's phone sessions cannot reach it; `codex-rc off` then `on` usually fixes it.
- `daemon not running`: re-running the install that set it up starts it (`./install --repo <folder>` in agent-server's folder), with `<folder>` the one the servers run in; ask the user which if `status` doesn't show it. `~/.local/state/agent-server/daemon.log` has its log.
