# agent-server

> [!TIP]
> This tool is one part of a larger setup. [xiaoverse-operating-model](https://github.com/shayanhoshyari/xiaoverse-operating-model)
> shows how I run life admin, projects and agent tools from one git repo of markdown, and how
> this tool fits in with the others.

Use your Mac from the Claude, ChatGPT and Antigravity apps with the lid closed, packaged as a [Claude Code](https://claude.com/claude-code) skill. A small daemon does four things, each turned on or off on its own:

- **awake**: keeps the Mac awake with the lid closed while it is on AC power (`pmset -a disablesleep 1`), and lets it sleep again on battery.
- **claude-rc**: keeps one `claude remote-control` server running in a folder you choose, so the Claude app can start new sessions there, not just continue ones started at the laptop.
- **codex-rc**: keeps one `codex remote-control` server running there too, so the ChatGPT app can start [Codex](https://developers.openai.com/codex) sessions on the Mac, with full access and no approval prompts.
- **agy-rc**: keeps one `agy remote-control serve` running so the Antigravity app can start sessions on the Mac. The app chooses each project folder.

`agent-server ui` is a dashboard for a terminal tab left open on the Mac: the four parts with one-key toggles, usage limits and running sessions for Claude, Codex and Antigravity (phone-started ones marked), and any [md-viewer](https://github.com/shayanhoshyari/md-viewer) servers:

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

> [!NOTE]
> This is a personal project, shaped around the author's own use: one Mac, one folder, and the author's Claude Code setup. The dashboard reads `claude -p /usage` output and `~/.claude/sessions/`, which are Claude Code internals, Codex's experimental app-server protocol, and Antigravity's internal session files; any of them may change with an update. Keeping an Apple Silicon Mac awake with the lid closed through `pmset` is only tested on the author's Mac.
>
> If you only want the Mac to stay awake with the lid closed, these do that and are more general:
>
> - [agentawake](https://github.com/meshulga/agentawake): a CLI that keeps the Mac awake only while a Claude Code or Codex turn is running, through hooks.
> - [Adrafinil](https://github.com/kageroumado/adrafinil): a menu bar app that keeps the Mac awake while agents work, through hooks or an MCP toggle.
> - [Lidless](https://github.com/nghialuong/Lidless): a menu bar toggle with a timer and battery and temperature guards.
> - [nosleep](https://github.com/tmad4000/nosleep): a bash CLI around `pmset`, with an optional timer.
> - Plain `sudo pmset -a disablesleep 1`, and `0` to undo it.
>
> What this adds is the Claude, Codex and Antigravity remote-control servers, kept running and restarted by a launchd daemon, pausing on battery, and the dashboard.

## Install

Needs macOS, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Claude Code logged in with a claude.ai account, which Remote Control needs. To also see sessions started at the laptop on your phone, turn on Remote Control for every session in `/config`. For codex-rc, the [Codex CLI](https://developers.openai.com/codex/cli) logged in with a ChatGPT account, installed in the same folder as `claude` (such as `~/.local/bin`): the daemon finds both on the one `PATH` the install gives it. For agy-rc, put the signed-in Antigravity CLI (`agy`) in that folder and use the same Google account in the Antigravity app.

```bash
git clone https://github.com/shayanhoshyari/agent-server ~/code/agent-server
cd ~/code/agent-server
./install --repo ~/code/myrepo   # phone sessions start in ~/code/myrepo
scripts/install_sudoers.py       # once: lets the daemon run `pmset -a disablesleep 0|1` without a password
```

`install` links the `agent-server` command into `~/.local/bin/` (which should be on your `PATH`) and the skill into the skill folders of Claude Code, Codex and Antigravity, then installs the daemon as a LaunchAgent and starts it. It runs from the clone, so keep the folder; the first run sets up the package's environment in `.venv` with `uv`. `install_sudoers.py` asks for your password once.

Phone sessions using non-interactive Bash load `~/.bash_env` if present. You can put shell startup settings such as direnv activation there.

Run `claude` in the `--repo` folder once first and accept the workspace trust prompt; until then `claude remote-control` refuses to start there. The Claude app then lists the server under the folder's name (`myrepo`). The ChatGPT app asks for a code the first time it connects to codex-rc: `agent-server codex-rc pair` prints one. Re-run `./install --repo PATH` to change the folder. After a `git pull`, run `launchctl kill SIGTERM "gui/$(id -u)/com.xiaoverse.agent-server"` from a local terminal to reload the daemon. The restart interrupts app-started sessions.

## Use

```bash
agent-server on | off [--force]    # all four parts
agent-server awake on | off
agent-server claude-rc on | off [--force] | logs
agent-server codex-rc on | off [--force] | logs | pair
agent-server agy-rc on | off [--force] | logs
agent-server status
agent-server ui                    # the dashboard
```

Or ask Claude ("keep the Mac awake", "is the phone server up?"); the skill knows these commands. Turning a server off interrupts the sessions started through it. From such a session, `off` refuses unless given `--force`.

## Uninstall

```bash
cd ~/code/agent-server
./uninstall                      # stops the daemon, which turns every part off; removes it and the links
scripts/uninstall_sudoers.py     # removes the sudoers rule; asks for your password
```

Then delete the folder, and `~/.local/state/agent-server/` with its logs if you like.

## More

- [SKILL.md](skills/xv-agent-server/SKILL.md): what Claude does with it.
- [DESIGN.md](DESIGN.md): the full spec: daemon, socket, dashboard, sudo.
- [CHANGELOG.md](CHANGELOG.md): releases.
