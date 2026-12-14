# Changelog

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
