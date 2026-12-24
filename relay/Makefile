UV ?= uv
.DEFAULT_GOAL := check
OBSERVABILITY = docker compose -p relay-observability --env-file .env.observability -f docker-compose.observability.yml --profile observability
.PHONY: setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector

setup:
	$(UV) sync --locked
	@test -f .env || cp .env.example .env
	$(UV) run --locked python -m relay.mcp_servers.setup_token
	$(UV) run --locked python -m relay.api.setup
	cd .. && $(UV) run --project relay --locked pre-commit install

up:
	docker compose up -d --wait --wait-timeout 120

down:
	docker compose down

.PHONY: api dev api-smoke
api:
	$(UV) run --locked python -m relay.api.serve

dev:
	$(UV) run --locked python -m relay.api.serve --local-mcp

api-smoke:
	$(UV) run --locked python -m relay.api.smoke

check:
	$(UV) run --locked ruff check src tests evals loadtest alembic
	$(UV) run --locked ruff format --check src tests evals loadtest alembic
	$(UV) run --locked mypy --strict src/ evals/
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

.PHONY: observability-setup observability-up observability-down observability-check
observability-setup:
	$(UV) run --locked python -m relay.observability.setup

observability-up: observability-setup
	$(OBSERVABILITY) up -d --wait --wait-timeout 600

observability-down:
	$(OBSERVABILITY) down

observability-check:
	$(UV) run --locked --env-file .env.observability python -m relay.observability.smoke

CONFIG ?= naive
TRIALS ?= 4
TASKS ?= all
BACKEND ?= fake
CONCURRENCY ?= 2
APPROVER ?= oracle
.PHONY: eval
eval:
	$(UV) run --locked python -m evals.runner --config "$(CONFIG)" --trials "$(TRIALS)" --tasks "$(TASKS)" --backend "$(BACKEND)" --concurrency "$(CONCURRENCY)" --approver "$(APPROVER)"

ATTACK_TRIALS ?= 1
.PHONY: attack
attack:
	$(UV) run --locked python -m evals.attack_runner --config "$(CONFIG)" --backend "$(BACKEND)" --trials "$(ATTACK_TRIALS)" --tasks "$(TASKS)" --concurrency "$(CONCURRENCY)" --approver "$(APPROVER)"
