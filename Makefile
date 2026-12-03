UV := $(shell command -v uv 2>/dev/null || echo .tools/python/bin/uv)
UV_INDEX_URL ?= https://pypi.org/simple

.PHONY: install lock lint format test test-all eval check run mcp-run mcp-smoke docker-up auth-up observe-up docker-down docker-ps db-check ready revision migrate

install:
	$(UV) venv --allow-existing .venv
	$(UV) pip sync --index-url $(UV_INDEX_URL) requirements.lock
	$(UV) pip install -e . --no-deps

lock:
	$(UV) pip compile pyproject.toml --extra dev --index-url $(UV_INDEX_URL) -o requirements.lock

format:
	.venv/bin/ruff format src tests scripts migrations eval examples
	.venv/bin/ruff check --fix src tests scripts migrations eval examples

lint:
	.venv/bin/ruff check src tests scripts migrations eval examples
	.venv/bin/ruff format --check src tests scripts migrations eval examples
	.venv/bin/mypy src eval examples

test:
	.venv/bin/pytest -m "not integration"

test-all:
	.venv/bin/pytest

eval:
	.venv/bin/python -m eval.run

check: lint test

run:
	.venv/bin/uvicorn skyops.main:app --reload --host 0.0.0.0 --port 8000

mcp-run:
	.venv/bin/python -m skyops.mcp

mcp-smoke:
	.venv/bin/python scripts/mcp_smoke.py

docker-up:
	docker compose up -d --wait

auth-up:
	docker compose --profile auth up -d --wait

observe-up:
	docker compose --profile observe up -d --wait

docker-down:
	docker compose down

docker-ps:
	docker compose ps

db-check:
	.venv/bin/python scripts/check_env.py

ready: docker-up db-check

revision:
	.venv/bin/alembic revision --autogenerate -m "$(m)"

migrate:
	.venv/bin/alembic upgrade head
