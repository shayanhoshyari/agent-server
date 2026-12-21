# Changelog

## Unreleased

- Remote-control servers default `BASH_ENV` to `~/.bash_env`, so non-interactive Bash commands can load startup settings such as direnv.

- New part, **agy-rc**, for Antigravity app sessions. The dashboard adds the `g` toggle, Antigravity usage limits and live sessions, with app-started sessions marked `phone`.

- `claude-rc off`, `codex-rc off` and `off` refuse when run from a session started through the server they would stop, since that ends the session; `--force` turns it off anyway.

## 0.3.1 - 2026-12-16

- The dashboard is readable on light terminals: it asks the terminal for its background color and uses a darker palette on a light one, following a switch while it is open.

## 0.3.0 - 2026-12-15

- New part, **codex-rc**: a `codex remote-control` server kept running from the repo root, so the ChatGPT app can start Codex sessions on the Mac. Its sessions get full access with no approval prompts, set by flags on its command only. `agent-server codex-rc pair` prints the code the ChatGPT app asks for the first time. `codex` must be on the daemon's `PATH`, in the same folder as `claude`.
- **Breaking:** `rc` is renamed `claude-rc`: `agent-server claude-rc on | off`, with no alias. Top-level `logs` becomes `claude-rc logs` (and `codex-rc logs`), and `rc.log` becomes `claude-rc.log`. `state.json` now holds `claude_rc` and `codex_rc`; an old `rc` key is read as `claude_rc`. The socket's `set` takes `claude_rc` and `codex_rc`. `agent-server on | off` covers all three parts.
- The dashboard shows codex-rc's line (`c` toggles it), Codex's limits (`5h` and `week`) under Claude's, and a `codex` sessions section, with phone-started ones marked. It reads them from Codex's app-servers.
- The code is now a `uv` package in `src/agent_server/`, with tests, instead of one script. The LaunchAgent runs `bin/agent-server daemon`, so an existing install needs `./install --repo PATH` again.

## 0.2.0 - 2026-12-14

- Sessions started from the phone run their shell commands in bash (`SHELL=/bin/bash`), and no longer inherit the daemon's `VIRTUAL_ENV`, which made `uv` print a warning in every tool call.
- The scripts' `uv run` shebangs pass `--quiet`, so uv's install lines stay out of the output.
- The ui reads `/usage` again since Claude Code 2.1.346, which adds a progress part (`1h 22m of 5h`, `day 4 of 7`) before `resets`.
- Renamed from `claude-phone-server` to `agent-server`: the command, the LaunchAgent label (`com.xiaoverse.agent-server`), the sudoers file (`/etc/sudoers.d/agent-server`) and the skill (`xv-agent-server`).
- State moves from `~/.local/state/claude-phone-server/` to `~/.local/state/agent-server/` (under `$XDG_STATE_HOME`); nothing moves it for you. To upgrade: stop and remove the old LaunchAgent (`launchctl bootout gui/$(id -u)/com.xiaoverse.claude-phone-server`, then delete `~/Library/LaunchAgents/com.xiaoverse.claude-phone-server.plist`), move the state folder, delete the old command and skill links, run `./install --repo PATH` and `scripts/install_sudoers.py`, and delete the old sudoers file (`sudo rm /etc/sudoers.d/claude-phone-server`).
- `./install --repo PATH` and `./uninstall` at the top of the folder replace `scripts/install.py` and most of `scripts/uninstall.py`: they also link the command and the skill (for Claude Code, Codex and Antigravity), or remove them. `scripts/uninstall_sudoers.py` is what is left: it removes the sudoers rule after `./uninstall`.

## 0.1.0 - 2026-12-01

- First public release: the daemon with its two parts, awake and rc, the `claude-phone-server` command and its `ui` dashboard, and the Claude Code skill.
- `scripts/install.py --repo PATH` installs the daemon. rc is named after that folder.
- md-viewer is optional: the dashboard looks for it on `PATH` only and says so when it is missing.
