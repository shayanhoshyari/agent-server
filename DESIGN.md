# agent-server design

Lets you use your Mac from the Claude, ChatGPT and Antigravity apps with the lid closed. This file is the spec; the code follows it, and `SKILL.md` links here instead of repeating it.

Four parts, each turned on or off on its own:

- **awake**: the Mac stays awake with the lid closed while it is on AC power.
- **claude-rc**: one `claude remote-control` server runs in a folder you choose (the repo root, below), so the Claude phone app can start new sessions there. It is named after that folder.
- **codex-rc**: one `codex remote-control` server runs from the repo root, so the ChatGPT phone app can start Codex sessions on this Mac. The phone picks each session's folder.
- **agy-rc**: one `agy remote-control serve` runs from the repo root so the Antigravity app can start sessions. The app chooses the folder per project.

## Why

- With the lid closed, the Mac sleeps even on AC and with `caffeinate -i` running, so the phone app shows sessions as disconnected. Only `pmset -a disablesleep 1` (or an external display) keeps it awake.
- Remote Control is on for every session (`/config`). That puts sessions started at the laptop on the phone, but starting a new one from the phone needs `claude remote-control` running.
- Codex is the same: starting a Codex session from the ChatGPT app needs a `codex remote-control` server running on the Mac.

## Architecture

```plantuml
@startuml
left to right direction
skinparam shadowing false
skinparam roundCorner 12

package "**Clients**" {
  rectangle "an agent\nruns the CLI\n(status, <part> on|off,\ncodex-rc pair)" as cc
  rectangle "ui\nyou, with one-key toggles" as ui
}
package "**Read by the ui only**" {
  rectangle "claude -p /usage\nevery 2 min" as usage
  file "~/.claude/sessions/*.json\nevery 5 s" as sessions
  rectangle "Codex app-servers\nlimits every 2 min,\nsessions every 5 s" as codex
  rectangle "Antigravity CLI and databases\nlimits every 2 min,\nsessions every 5 s" as agy
  rectangle "md-viewer list --json\nevery 30 s" as mdv
}
package "**Daemon**" {
  rectangle "agent-server daemon\nalways running, kept up by launchd" as daemon
  file "state.json\nwanted" as state
}
package "**What happens**" {
  rectangle "Mac stays awake\n(only on AC)" as awake
  rectangle "claude remote-control\n→ Claude sessions from the phone" as crc
  rectangle "codex remote-control\n→ Codex sessions from the phone" as xrc
  rectangle "agy remote-control serve\n→ Antigravity app sessions" as grc
}

cc --> daemon : daemon.sock
cc --> xrc : pair
ui <--> daemon : daemon.sock,\nchanges pushed
daemon <-> state : saves on change,\nloads on start
ui --> usage : runs
ui --> sessions : reads
ui --> codex : asks
ui --> agy : reads
ui --> mdv : runs
daemon --> awake
daemon --> crc
daemon --> xrc
daemon --> grc
@enduml
```

The daemon owns power settings, remote-control processes and persisted state. The dashboard reads its own usage and session sources.

- **Daemon** (`agent-server daemon`). launchd starts it at login and again if it dies (`KeepAlive`, which implies `RunAtLoad`), so it is always running. With every part off it sits idle. It:
  - answers requests on the socket, applies them, and replies with the new state;
  - checks power and the lid every 30 s, and checks Antigravity authentication while agy-rc runs;
  - notices at once when a remote-control server exits, since it is its parent, and starts it again if that part is wanted: up to 3 tries, 10 s apart, then it gives up and status says so with the count. A run that lasted 60 s or more counts as healthy, so the next exit starts the count over. Turning a failed part on again resets its retries. Each server is supervised independently;
  - keeps what is actual in memory, rebuilt from the system when it starts. A `claude remote-control --name <repo folder name>` or `codex remote-control --no-daemon` it did not start (left over from a daemon that was killed outside launchd) is stopped, since the daemon cannot watch it;
  - after starting codex-rc, finds its control socket (see [Details](#details));
  - takes an exclusive `flock` on `daemon.lock` at start, so a second daemon exits. The OS drops the lock if the daemon dies;
  - on a normal stop (launchd's SIGTERM, or SIGINT when run by hand), sets `disablesleep` 0 and stops all three servers before it exits. `disablesleep` is a persistent macOS setting, and with no daemon nothing would pause it on battery.
- **Restarts.** A daemon restart also restarts the remote-control servers and ends the sessions started from the phone: a normal stop stops them, and after a crash or `kill -9` the new daemon replaces Claude and Codex leftovers and reports any Antigravity leftover as a conflict. That is fine: it is rare (a crash, or an install reloading it), and a conversation can be resumed from the phone. An install that reloads the daemon from a phone session is killed along with it before it can load it again, which leaves the Mac offline, so run the install or restart from a local terminal. When the installed plist already matches, launchd keeps the current process. To reload code in that case, send it SIGTERM with `launchctl kill SIGTERM "gui/$(id -u)/com.xiaoverse.agent-server"`. KeepAlive launches the replacement. The xiaoverse repo-wide installer refuses in that case, and with `--force` reloads the daemon from a detached process.
- **Socket** (`daemon.sock`, a Unix socket, mode 0600). One JSON request per line, one JSON reply per line. Only your user can open it, unlike a localhost port. Requests:
  - `{"op": "status"}`;
  - `{"op": "set", "awake": true}`, with any of `awake`, `claude_rc`, `codex_rc` and `agy_rc`, as booleans;
  - `{"op": "watch"}`: the daemon replies with the state at once, then pushes it on every change, which is how the ui stays current without polling.

  A reply is `{"ok": true, "state": {...}}` or `{"ok": false, "error": "..."}`. The state holds what is wanted, what is actual for each part, and the repo root. `claude_rc`, `codex_rc` and `agy_rc` each hold `running`, `pid`, `since`, `tries`, `max_tries`, `failed`, `retry_at` and `error`; `codex_rc` also holds `socket`, its control socket's path or null. `agy_rc` also holds `name` (the configured instance name) and `auth` (`ok` or the authentication warning). Either may be null when unavailable.
- **state.json**. Only what is wanted, `{"awake": bool, "claude_rc": bool, "codex_rc": bool, "agy_rc": bool}`, written by the daemon on every change and read when it starts. An older file's `rc` key is read as `claude_rc`, and the next write uses the new form. An older file without `agy_rc` reads it as false. It is on disk because wanted can differ from actual on purpose: on battery awake is paused, and only the file says to turn it on again at the next plug-in. With the daemon down, `status` prints it and says the daemon is down.
- **Clients.** Every command but `daemon` is a client: it connects, sends one request, prints the reply, and exits. The ui is a client that stays connected. Closing it, or never opening it, changes nothing.
- **ui.** A dashboard for the terminal tab left open on this Mac, see [ui](#ui).

On battery with awake on, the daemon lets the Mac sleep again (`disablesleep` 0) and posts a macOS notification, "Awake paused: on battery". If the lid is already closed, it also runs `pmset sleepnow`, since the lid-close event that would have put the Mac to sleep has passed. Plugging back in while the Mac is awake turns awake on again. `claude remote-control` survives the sleep and reconnects on wake. While the Mac sleeps, the phone app shows sessions started with `claude` in a terminal as disconnected, but may still show those started from the phone as connected.

Turning claude-rc off ends the Claude sessions started from the phone, since they are children of `claude remote-control`. Sessions started with `claude` in a terminal are separate processes and stay on the phone through the global Remote Control setting. Turning codex-rc off likewise ends the Codex sessions started from the phone, which run inside `codex remote-control`; terminal `codex` sessions run in Codex's own server and stay. Turning agy-rc off interrupts Antigravity app turns because their commands run as children of `serve`. The conversation survives and the app can reconnect and retry the interrupted command. `claude-rc off`, `codex-rc off`, `agy-rc off` and `off` refuse when the command runs inside the server it would stop (that server's `pid` from the daemon's status is one of its ancestors): they print an error naming the server, change nothing, and exit 1. An agent takes that to the user, and with `--force` the command turns the server off and the session ends. `awake off` is never refused.

## Command line

```
agent-server ui              live dashboard: toggles, limits, sessions, md-viewer (see ui)
agent-server status          status once, for agents
agent-server awake on | off
agent-server claude-rc on | off [--force] | logs
agent-server codex-rc on | off [--force] | logs | pair
agent-server agy-rc on | off [--force] | logs
agent-server on | off [--force]
                             all four parts together
agent-server daemon --repo PATH
                             run by launchd, not by hand
```

With no subcommand it prints help. If the daemon is not running, a command says so and points to `./install --repo PATH`, exiting 1. `on` and `off`, for a part or for all, print the status after the change. `--force` lets `off` stop a server the command runs inside, see above. `logs` tails that server's log. `codex-rc pair` prints a code for pairing the ChatGPT app, see [codex-rc pair](#codex-rc-pair).

Status looks like:

```
awake      wanted ON, on (AC, lid closed)
awake      wanted ON, paused (on battery, 62%)
awake      wanted ON, error: sudo -n pmset failed; add the sudoers rule with scripts/install_sudoers.py
awake      wanted OFF, off
claude-rc  wanted ON, running since 09:12, pid 4821, sessions start in ~/code/myrepo
claude-rc  wanted ON, exited, try 2 of 3 in 10 s, see claude-rc.log
claude-rc  wanted ON, failed after 3 tries, see claude-rc.log
claude-rc  wanted OFF, stopped
codex-rc   wanted ON, running since 09:12, pid 4830, folder chosen on the phone
codex-rc   wanted ON, running since 09:12, pid 4830, socket not found
codex-rc   wanted ON, failed after 3 tries, see codex-rc.log (last: codex not found on PATH)
agy-rc     wanted ON, running since 09:12, pid 4840, as example-mac
agy-rc     wanted ON, running since 09:12, pid 4840, signed out: unauthenticated
agy-rc     wanted ON, failed: another agy server runs (pid 5120); stop it with: agy remote-control stop
```

## codex-rc pair

The ChatGPT app asks for a code the first time it connects to a Codex server. `codex remote-control pair` cannot give one for codex-rc: it only reaches Codex's own server. So `agent-server codex-rc pair` asks codex-rc itself:

- It asks the daemon for state; if codex-rc is not running or its socket was not found, it says so and exits 1.
- It calls `remoteControl/pairing/start` with `{"manualCode": true}` on codex-rc's socket (see [Talking to Codex](#talking-to-codex)) and prints:

  ```
  Pairing code: QX7M-4TRA   (expires 21:44)
  On the phone: ChatGPT app → Codex → Connect computer → Enter code manually.
  ```

Pairing is needed once and survives a codex-rc restart. There is no QR code, since the manual code works from a phone-started session too.

## ui

`agent-server ui` is a full-screen dashboard for the terminal tab left open on this Mac: the four parts, the Claude, Codex and Antigravity usage limits, every live session from those tools (so phone-started ones, which have no tab, can be seen), and the md-viewer servers. It runs on the terminal's alternate screen, so quitting leaves the terminal as it was. Stdlib only: ANSI 256 colors and box drawing, nothing wider than one column.

```
╭─ agent-server ─────────────────────────────────────────────────── 14:32:07 ─╮
│                                                                             │
│   (•ᴗ•)  holding the Mac awake, lid closed                                  │
│                                                                             │
│   ● awake      ON   AC  ██████████ 92%  lid closed                          │
│   ● claude-rc  ON   up 3h 12m · pid 4821 · ~/code/myrepo                    │
│   ● codex-rc   ON   up 3h 12m · pid 4830                                    │
│   ● agy-rc     ON   up 3h 12m · pid 4840 · example-mac                      │
│                                                                             │
│   claude  session     ███████░░░  54%  resets 7:10pm                        │
│           week        ██░░░░░░░░  17%  resets Dec 8 at 11am                 │
│           week Fable  ░░░░░░░░░░   0%  resets Dec 8 at 11am                 │
│                                                                             │
│   codex   5h          ░░░░░░░░░░   2%  resets 2:51am                        │
│           week        ░░░░░░░░░░   2%  resets Dec 22 at 11am                │
│                                                                             │
│   agy     week        ███░░░░░░░  35%  resets Dec 21 at 11am                │
│                                                                             │
├─ claude · 2 sessions · 1 busy ──────────────────────────────────────────────┤
│   ◉ api-tests-78             services/api      busy   3h 25m                │
│   ○ myrepo-89  phone         myrepo            idle   4m                    │
│                                                                             │
├─ codex · 2 sessions · 0 busy ───────────────────────────────────────────────┤
│   ○ Weight 1  phone          realms/weight     idle   12m                   │
│   ○ Inspect shell env        myrepo            idle   1h 3m                 │
│                                                                             │
├─ agy · 1 session · 1 busy ──────────────────────────────────────────────────┤
│   ◉ Review agent status phone  myrepo          busy   2m                    │
│                                                                             │
├─ md-viewer · 1 server · 12s ago ────────────────────────────────────────────┤
│   1  myrepo                       http://127.0.0.1:63774/                   │
│                                                                             │
╰─ a awake · r claude-rc · c codex-rc · g agy-rc · 1-9 open · m · ctrl-c ─────╯
```

- **Drawing.** Redrawn in place every second, on every push from the daemon, and at once on a resize (`SIGWINCH`). The box fills the terminal minus one column, so the right border never wraps, and is at least 40 wide. Extra width goes to text: session names and folders, md-viewer names, and the limit bars (up to 40 cells). Text still too long is cut with `…`.
- **Colors.** Two palettes, for dark and light backgrounds. The ui asks the terminal for its background color (`OSC 11`) at the start and every 5 s, so it follows a switch between light and dark while it is open. The reply arrives among the keys. A terminal that doesn't answer gets the dark palette.
- **Face.** Awake at a glance: `(•ᴗ•)` while the Mac is held awake, blinking now and then; `(•_•)` paused on battery; `(-ᴗ-) zZ` when awake is off, the z's drifting; `(°□°)` on an error. The words beside it say the same.
- **Parts.** One line each, with a dot: green on, yellow paused or retrying, red error or failed, dim off. A server's dot pulses while it runs. awake shows the power source, a battery bar and the lid; claude-rc its uptime, process ID and folder, or what `status` says; codex-rc the same without a folder, since the phone picks it, and `socket not found` when the daemon has none. agy-rc shows its uptime, process ID and instance name, with a yellow authentication warning when present.
- **Limits.** Three groups, `claude`, `codex` and `agy`, each named by a dim label on its first row and separated by one blank line. Bars, percents and reset times line up across all three. A row is a label, a bar (green under 50%, yellow under 80%, red), the percent, and the reset time, without the date when it is today.
  - Claude's source: `claude -p /usage --no-session-persistence`, run in a thread every 2 min and on `m`, from the state folder so no project's settings load. It is a local command: no model call, no tokens, about 2.5 s. The flag keeps each run from saving a transcript.
  - One row per `Current <what>: N% used · resets <when>` line: the label (`session`, `week`, `week Fable`) and the reset time without the time zone. Other `· ` parts between the percent and `resets`, such as `1h 22m of 5h` or `day 4 of 7`, are skipped.
  - That is display text, so a Claude Code update could change it; with no matching line the group says `couldn't read /usage`.
  - Rejected: saving `rate_limits` from the status line's input (it ties the status line to this ui, and is fresh only when a session finishes a turn), and asking the endpoint behind `/usage` with the keychain login token (undocumented, and it means handling credentials).
  - Codex's source: `account/rateLimits/read` (see [Talking to Codex](#talking-to-codex)), in a thread every 2 min and on `m`, on Codex's own socket, or codex-rc's when that one does not answer. Its `rateLimits.primary` is the `5h` row and `secondary` the `week` row, each from `usedPercent` and `resetsAt`. Neither socket answering: one line, `couldn't read codex limits`.
  - Antigravity's source is `agy usage --json`, run in a thread every 2 min and on `m`. It takes about 2.5 s and makes no model call. Each bucket gives a row labeled by its window (`weekly` displays as `week`), with the group name prefixed when there are several groups. Used is `1 - remaining_fraction`; the reset comes from `reset_time`. On failure, the group says `couldn't read agy usage`.
- **Sessions.** Three sections, `claude`, `codex`, then `agy`, each titled with its count and how many are busy.
  - Claude's source: `~/.claude/sessions/<pid>.json`, which Claude Code keeps for each running session (`name`, `cwd`, `status`, `startedAt` in ms, `bridgeSessionId`), read every 5 s and on `m`. It is Claude Code's internal state, not a documented interface (checked on 2.1.334). The ui only reads it: a file that doesn't parse, lacks a field, or whose process is gone is skipped, never deleted.
  - From the phone: the session's parent process is claude-rc, whose process ID the daemon reports; one `ps -axo pid,ppid` per read gives the parents. The ui's own `claude -p /usage` is a session while it runs, so sessions whose parent is the ui are left out.
  - One row per session, newest first: a dot (busy green and pulsing, idle dim), the name, linked to `https://claude.ai/code/<bridgeSessionId>` when there is one, `phone` for a phone session, the folder (relative to the repo when inside it), busy or idle, and its age.
  - A phone session's name is Claude Code's automatic one (`myrepo-89`), not the title the phone shows: that title is only in claude-rc's terminal output, and parsing it was rejected as fragile.
  - Codex's source: every 5 s and on `m`, in a thread, `thread/loaded/list` on both sockets, then `thread/read` for each id. Phone sessions are the ones on codex-rc's socket, terminal ones on Codex's own; an id loaded in both is listed once, as `phone`.
  - A Codex row is the same as a Claude one: the thread's name, else its first message (`preview`); `phone`; the folder; busy for `active`, idle for `idle`, `error` in red for `systemError`; and the age from `createdAt`. No link: Codex threads have no web URL. Threads with no name and no first message (the phone opens an empty draft) and sub-agents (`parentThreadId` set) are left out.
  - Codex unloads an idle thread 60 s after its last client leaves, so a closed session stays listed about a minute.
  - A socket missing or not answering is skipped; with both, the section says `codex not running`.
  - Antigravity's source is one `lsof -c agy -Fpn` every 5 s and on `m`, in a thread. A conversation is live while an agy process holds its `~/.gemini/antigravity-cli/conversations/<id>.db` open. A row is tagged `phone` when the holder is agy-rc's PID.
  - The ui opens `conversation_summaries.db` read-only to get the title, folder from the first workspace URI, busy status (`CASCADE_RUN_STATUS_RUNNING`), and time since the last modification. Without details, the row reads `new` with no folder. Rows have no link. These are Antigravity internals, so a schema change may leave the session details unavailable. Without agy on `PATH`, the section says `agy not found on PATH`.
- **md-viewer.** The ui runs `md-viewer list --json` in a thread every 30 s and on `m`. md-viewer stays the only code that knows its registry. `md-viewer` is optional and found on `PATH` only; without it the section says `md-viewer not found on PATH`. Each server is a row: its number, its root (relative to the repo when under it, else with `~`), and its URL, which terminals make ⌘-clickable. `1`-`9` opens that server with `open`. Stopping one is the × in md-viewer's sidebar. If the command is missing or fails, the section says so in one line.
- **Not the daemon's business.** Limits, sessions and md-viewer servers have nothing to do with the phone parts, so only the ui reads them; the daemon is not involved.
- **Keys.** `a`, `r`, `c` and `g` toggle awake, claude-rc, codex-rc and agy-rc; `1`-`9` open an md-viewer server; `m` reads limits, sessions and servers again; only Ctrl-C quits, so a stray key cannot close the tab's dashboard. Arrows and other escape sequences are read whole and ignored. The footer names each key, and shortens `m refresh` and `ctrl-c quit` to their keys when the line would not fit, then shows just the keys with no labels on narrow screens.

## Talking to Codex

`codex-rc pair` and the ui ask Codex servers directly. The daemon finds codex-rc's socket and stops there.

- **Protocol.** Codex's app-server protocol (experimental, used by Codex's own apps; `codex app-server generate-json-schema` prints it): JSON-RPC over a WebSocket on a Unix socket. An HTTP upgrade, then one text frame per message. The client sends `initialize` with `clientInfo.name` `agent-server` (Codex stamps it as the originator on threads it touches) and `capabilities.experimentalApi` true, then `initialized`, then its requests.
- **Client.** A small stdlib one in `codex.py`: masked client frames, unmasked server frames, text only, answering pings. Each use opens a connection, sends its requests, reads replies by id, skips notifications, and closes; 5 s timeout.
- **Sockets.**
  - codex-rc's, from the daemon's state (`codex_rc.socket`): phone sessions.
  - Codex's own, `~/.codex/app-server-control/app-server-control.sock` (under `$CODEX_HOME` when set): terminal sessions.

## Files

In this folder:

- `DESIGN.md`: this file.
- `README.md`: what it is and how to install it, for people. `LICENSE`, `CHANGELOG.md`, and a `Makefile` with `lint`, `test` and `publish` go with it.
- `AGENTS.md`: development notes.
- `pyproject.toml`, `uv.lock`: a `uv` package with no runtime dependencies; pytest, ruff and ty for development.
- `src/agent_server/`: the code. `__main__.py` the command line and one-shot commands, `paths.py` the state folder, `daemon.py` the daemon, `awake.py` `pmset` and `ioreg`, `rc.py` one supervised remote-control server (used for all three), `client.py` requests to the daemon's socket and the status lines, `agy.py` the Antigravity process, configuration and auth checks, `codex.py` the client for Codex's app-server and `codex-rc pair`, and `ui/` the dashboard: `app.py` the loop and keys, `draw.py` the frame, `style.py` colors and text helpers, `poller.py` the background reads, `usage.py` the limits, `sessions.py` Claude's sessions, `codex.py` Codex's limits and sessions, `agy.py` Antigravity's limits and sessions, and `mdviewer.py`.
- `tests/`: pytest, offline: `/usage` parsing, frames at 40, 80 and 200 columns, the `state.json` migration, and the WebSocket framing against a fake server.
- `scripts/install_sudoers.py`: installs the sudoers rule as `/etc/sudoers.d/agent-server` (see sudo below), checked with `visudo` first. Run once by hand.
- `scripts/uninstall_sudoers.py`: sets `disablesleep` 0 and deletes the sudoers rule. Run by hand after `uninstall`.
- `install` and `uninstall`: link the command and the skill, and fill in and load the LaunchAgent (see launchd below), or undo that. They are the same generic pair as in the author's other published tools and run none of this tool's scripts. Stopping the daemon (`uninstall` boots it out) turns every part off. Both keep the state folder.
- `scripts/publish.py`: mirrors this folder to the public repo; not published itself.
- `bin/agent-server`: the command the skill calls, a wrapper that runs the package with `uv run --frozen --no-dev --project` this folder.
- `launchd/com.xiaoverse.agent-server.plist`: the LaunchAgent, as a template.
- `skills/xv-agent-server/SKILL.md`: the skill. Lets any session, including one from the phone, check status, turn any part on or off, and pair the ChatGPT app with codex-rc. Links to `DESIGN.md` instead of repeating it.

At run time, in `$XDG_STATE_HOME/agent-server/` (default `~/.local/state/agent-server/`): `state.json`, `daemon.sock`, `daemon.lock`, `daemon.log`, `claude-rc.log`, `codex-rc.log`, `agy-rc.log`.

## Details

- **launchd.** `launchd/<label>.plist` is a template. `./install --repo PATH` fills its placeholders (`{{HOME}}`, `{{REPO}}`, `{{DIR}}` for this folder, `{{UV}}`, and `{{PATH}}`, one that finds `uv`, `claude`, `codex` and `agy`, since launchd's is minimal), copies it to `~/Library/LaunchAgents/`, and reloads the job. It copies rather than links, since macOS can refuse a symlinked plist. `ProgramArguments` is `{{DIR}}/bin/agent-server daemon --repo {{REPO}}`; the wrapper finds `uv` on that `PATH`. In the author's monorepo, its shared install script fills the same placeholders instead, with `{{REPO}}` the monorepo root. `./uninstall` removes the LaunchAgent.
- **Server environment.** The remote-control servers inherit the daemon's environment without `VIRTUAL_ENV`, since `uv` sets it for the daemon and it would make `uv` warn in session tool calls. `BASH_ENV` defaults to `~/.bash_env` so non-interactive Bash commands can load the user's startup settings, including direnv. An existing `BASH_ENV` is preserved.
- **Starting claude-rc.** `claude remote-control --name <repo folder name> --no-create-session-in-dir`, run from the repo root with stdin on `/dev/null`, output to `claude-rc.log`. The flag stops each start from leaving another empty session in the app. No `--permission-mode`: sessions started from the phone follow `settings.json`, like any other session. `claude` is found on the daemon's `PATH`. `SHELL` is `/bin/bash` so the sessions' shell commands run in Bash.
- **Stopping claude-rc.** SIGTERM, then SIGKILL if it is still running after 10 s.
- **Starting codex-rc.** `codex remote-control --no-daemon -c approval_policy="never" -c sandbox_mode="danger-full-access"`, run from the repo root with stdin on `/dev/null`, output to `codex-rc.log`. `--no-daemon` keeps it in the foreground as the daemon's child. The two `-c` flags give the sessions it starts full access with no approvals; they are on this command only, so `~/.codex/config.toml` and terminal sessions are untouched. `codex` is found on the daemon's `PATH`; without it, status says `codex not found on PATH`. `SHELL` is left alone. Codex takes the shell from the user's login shell.
- **codex-rc's socket.** `codex remote-control --no-daemon` has no flag for its control socket and makes a new one each start, in `/tmp/codex-daemon-$UID/`. After a start, the daemon finds the Unix socket the child's process is listening on (`lsof -a -p PID -U`), polling for up to 10 s, and puts it in the state as `codex_rc.socket`. Not found: status says so and the process keeps running.
- **Stopping codex-rc.** SIGINT, its documented Ctrl-C, then SIGKILL if it is still running after 10 s.
- **Starting agy-rc.** `agy remote-control serve`, run from the repo root with stdin on `/dev/null`, output to `agy-rc.log` and `SHELL=/bin/bash`. Antigravity may log to its own CLI log after startup. `serve` is a hidden foreground command and may change in an update. `agy remote-control start` instead hands the server to launchd. agent-server supervises `serve` with the same retry rules as the other servers and stops it with SIGTERM. Antigravity chooses zsh for session commands and owns the global permission preset and terminal sandbox. The app connects through the signed-in Google account for the supported setup, with no agent-server pairing command.
- **One Antigravity server.** Before each launch, the daemon checks `launchctl list` for a running `com.google.antigravity-cli-daemon` job and `ps` for a foreground `agy remote-control serve`. A conflict blocks agy-rc immediately and reports the PID and how to stop it (`agy remote-control stop` for launchd, `kill <pid>` otherwise). A failed process check also blocks launch. `agy-rc on` tries again. The daemon leaves external servers alone, including its own leftovers after `kill -9`.
- **Antigravity status.** While agy-rc runs, the daemon checks `agy server status` every 30 s. An `Auth:` value other than `ok` appears as a warning and leaves the server running. The daemon reads the instance name from `userSettings.cliRemoteControlHostname` in `~/.gemini/config/config.json`, which Antigravity manages.
- **Codex's own server.** Codex starts a shared app-server of its own for terminal `codex` sessions, at a fixed path. It is Codex's: the daemon neither starts nor reports it, and only the ui reads from it.
- **One server, at the root.** Sessions started there load each subfolder's `AGENTS.md` and `.claude/skills/` when they touch it, so one server covers the whole repo. A subfolder's `.mcp.json` only loads when Claude starts in that folder. codex-rc runs from the root too, though the phone picks each session's folder: it offers the folders of past Codex sessions.
- **Repo root.** Filled into the plist by the install and passed to the daemon as `--repo`. claude-rc is named after its last path part, so the phone shows the folder's name, and a future daemon running one per folder would show each under its own.
- **Logs.** `daemon.log`, `claude-rc.log`, `codex-rc.log` and `agy-rc.log` each go through Python `logging` with a `RotatingFileHandler`: 10 MB per file, 2 backups, so at most 3 files and 30 MB each. The daemon reads each server's output from a pipe and logs it line by line, since a plain file redirect could not rotate. A server that redraws its status in place with terminal escapes; the daemon strips them and drops a line repeating one of the last few it logged. The plist sets no `StandardOutPath`, for the same reason. Run by hand from a terminal, the daemon also logs to stderr.
- **State folder.** Created with mode 0700. The daemon removes a stale `daemon.sock` after taking the lock, before it binds.
- **Naming.** `disablesleep` is macOS's name and appears only in the code that talks to `pmset` and in the sudoers rule. Everything you see says awake.
- **sudo.** `pmset -a disablesleep` needs root. A sudoers rule lets exactly `pmset -a disablesleep 0` and `1` run without a password. Without it, `sudo -n` fails and the daemon points to `scripts/install_sudoers.py` in status instead of asking for a password, which nothing could answer. `pmset sleepnow` needs no root.
- **Reading macOS.** `pmset -g` shows a `SleepDisabled` line only when `disablesleep` is 1; no line means 0. `pmset -g batt` gives the power source and charge. `ioreg -r -k AppleClamshellState` gives the lid.
- **After a reboot.** The daemon starts at login and brings actual back in line with `state.json`.
