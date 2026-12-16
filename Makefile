UV := $(shell command -v uv 2>/dev/null)

.PHONY: lint test publish _check_uv

lint: _check_uv
	$(UV) run ruff check src tests
	$(UV) run ruff format --check src tests
	$(UV) run ty check src tests

test: _check_uv
	$(UV) run pytest -q tests

publish: _check_uv
	$(UV) run --script scripts/publish.py

_check_uv:
ifndef UV
	$(error uv not found. Install it from https://docs.astral.sh/uv/getting-started/installation/)
endif
