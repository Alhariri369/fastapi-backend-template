.DEFAULT_GOAL := help

.PHONY: help setup dev dev-docker dev-mail docker-down test test-cov lint format typecheck check migrate revision downgrade seed-admin init-project

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n\nTargets:\n"} /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

setup: ## Install dependencies with uv and create .env if missing
	uv sync
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example"; fi

dev: ## Run the API locally with auto-reload (uses DATABASE_URL from .env)
	uv run uvicorn app.main:app --reload --port 8000

dev-docker: ## Start API and PostgreSQL with Docker Compose
	docker compose up --build

dev-mail: ## Start API, PostgreSQL, and Mailpit (SMTP :1025, UI :8025)
	EMAIL_BACKEND=smtp SMTP_HOST=mailpit SMTP_PORT=1025 SMTP_USE_TLS=false docker compose --profile mail up --build

docker-down: ## Stop Docker Compose services (including optional mail profile)
	docker compose --profile mail down

test: ## Run the test suite
	uv run pytest

test-cov: ## Run tests with coverage report (requires >=85%)
	uv run pytest --cov=app --cov-report=term-missing --cov-fail-under=85

lint: ## Run Ruff linter
	uv run ruff check .

format: ## Format code with Ruff
	uv run ruff format .

typecheck: ## Run strict Mypy type checks
	uv run mypy src tests

check: ## Run lint, format check, typecheck, and tests (matches CI)
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy src tests
	uv run pytest

migrate: ## Apply all pending database migrations
	uv run alembic upgrade head

revision: ## Create a new Alembic migration (usage: make revision m="add notes table")
	@test -n "$(m)" || (echo 'Error: provide a message, e.g. make revision m="add notes table"' && exit 1)
	uv run alembic revision --autogenerate -m "$(m)"

downgrade: ## Roll back the most recent database migration
	uv run alembic downgrade -1

seed-admin: ## Seed the initial admin user (reads FIRST_ADMIN_* env vars)
	uv run python scripts/seed_admin.py

init-project: ## Customize template metadata and generate a local .env
	python3 scripts/init_project.py
