# Description

Keeps the Mac awake and runs remote control services for Claude, ChatGPT and Antigravity.

# Boundaries

- `DESIGN.md` specifies behavior and describes the UI.
- `src/agent_server/` contains the implementation.
- `skills/xv-agent-server/SKILL.md` explains how to use the service.

# Guidelines

- Update `DESIGN.md` first when the contract changes.
- Run `make lint` and `make test` before a commit.
- This folder is mirrored to the public repo `shayanhoshyari/agent-server` by `make publish`, without `plans/` and `scripts/publish.py`; xiaoverse is the source of truth. Keep everything else here safe to publish: no personal names, paths or details.
- `README.md` copies the ui drawing from `DESIGN.md`; keep the two identical.
