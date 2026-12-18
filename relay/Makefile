UV ?= uv
.DEFAULT_GOAL := check
.PHONY: setup up down check migrate seed test-all

setup:
	$(UV) sync --locked
	@test -f .env || cp .env.example .env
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
