UV ?= uv
.DEFAULT_GOAL := check
.PHONY: setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector

setup:
	$(UV) sync --locked
	@test -f .env || cp .env.example .env
	$(UV) run --locked python -m relay.mcp_servers.setup_token
	cd .. && $(UV) run --project relay --locked pre-commit install

up:
	docker compose up -d --wait --wait-timeout 120

down:
	docker compose down

check:
	$(UV) run --locked ruff check src tests evals loadtest alembic
	$(UV) run --locked ruff format --check src tests evals loadtest alembic
	$(UV) run --locked mypy --strict src/
	$(UV) run --locked pytest

migrate:
	$(UV) run --locked alembic upgrade head

seed:
	$(UV) run --locked python -m relay.db.seed

test-all:
	$(UV) run --locked pytest tests

model-setup:
	$(UV) run --locked python -m relay.policy.index download

index-policies:
	$(UV) run --locked python -m relay.policy.index index

search-setup:
	$(MAKE) model-setup
	$(MAKE) index-policies

mcp:
	$(UV) run --locked python -m relay.mcp_servers.serve $(SERVER)

inspector:
	cd tools/inspector && npm ci --ignore-scripts
	$(UV) run --locked python -m relay.mcp_servers.inspector
