UV := $(shell command -v uv 2>/dev/null)

.PHONY: lint test publish _check_uv

lint: _check_uv
	$(UV) run --locked ruff check src tests scripts
	$(UV) run --locked ruff format --check src tests scripts
	$(UV) run --locked ty check src tests scripts/install.py

test: _check_uv
	$(UV) run pytest -q tests

publish: _check_uv
	$(UV) run --script scripts/publish.py

_check_uv:
ifndef UV
	$(error uv not found. Install it from https://docs.astral.sh/uv/getting-started/installation/)
endif
