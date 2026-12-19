# agent-server development notes

- `DESIGN.md` is the source of truth: change it first, then the code in `src/agent_server/` (`make lint` and `make test` before a commit), then `skills/xv-agent-server/SKILL.md`, which links to it instead of repeating it.
- This folder is mirrored to the public repo `shayanhoshyari/agent-server` by `make publish`, without `plans/` and `scripts/publish.py`; xiaoverse is the source of truth. Keep everything else here safe to publish: no personal names, paths or details.
- `README.md` copies the ui drawing from `DESIGN.md`; keep the two identical.
