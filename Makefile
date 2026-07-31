.PHONY: setup test lint typecheck security dev

PYTHON ?= python3

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install -e ".[dev,llm]"

test:
	.venv/bin/pytest

lint:
	.venv/bin/ruff check app tests

typecheck:
	.venv/bin/mypy app

security:
	.venv/bin/bandit -q -r app
	.venv/bin/pip-audit

dev:
	.venv/bin/uvicorn app.main:app --reload --port 8000
