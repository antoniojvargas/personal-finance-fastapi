.PHONY: help up down logs migrate revision seed test test-frontend test-e2e lint format prod-up prod-down prod-logs smoke-prod

# Default target
help:
	@echo "Available targets:"
	@echo "  up              - Start all services (dev)"
	@echo "  down            - Stop all services (dev)"
	@echo "  logs            - Follow logs from all services"
	@echo "  migrate         - Run database migrations"
	@echo "  revision        - Create new Alembic migration (usage: make revision msg=\"message\")"
	@echo "  seed            - Seed database with demo data"
	@echo "  test            - Run backend tests"
	@echo "  test-frontend   - Run frontend tests"
	@echo "  test-e2e        - Run E2E tests"
	@echo "  lint            - Run linters (backend + frontend)"
	@echo "  format          - Format code (backend + frontend)"
	@echo "  smoke-prod      - Run production smoke test (nginx + CSP) with ephemeral secrets"

# Development environment
up:
	docker compose up --build -d

down:
	docker compose down -v

logs:
	docker compose logs -f

# Database
migrate:
	docker compose exec backend uv run alembic upgrade head

revision:
	@if [ -z "$(msg)" ]; then \
		echo "Usage: make revision msg=\"Your migration message\""; \
		exit 1; \
	fi
	docker compose exec backend uv run alembic revision --autogenerate -m "$(msg)"

seed:
	docker compose exec backend uv run python -m finance.seed

# Testing
test:
	docker compose -f docker-compose.yml -f docker-compose.test.yml up --build -d
	docker compose exec -T backend uv run pytest --cov=finance --cov-report=term-missing
	docker compose -f docker-compose.yml -f docker-compose.test.yml down -v

test-frontend:
	docker compose exec frontend npm run test

test-e2e:
	docker compose -f docker-compose.yml -f docker-compose.e2e.yml up --build -d
	docker compose -f docker-compose.yml -f docker-compose.e2e.yml exec -T e2e npx playwright test
	docker compose -f docker-compose.yml -f docker-compose.e2e.yml down -v

# Code quality
lint:
	cd backend && uv run ruff check .
	cd backend && uv run mypy .
	cd backend/frontend && npm run lint

format:
	cd backend && uv run ruff format .
	cd backend/frontend && npm run format

# Production
prod-up:
	docker compose -f docker-compose.prod.yml up --build -d

prod-down:
	docker compose -f docker-compose.prod.yml down -v

prod-logs:
	docker compose -f docker-compose.prod.yml logs -f

smoke-prod:
	@set -eu; \
	if [ -d secrets ]; then \
		echo "ERROR: ./secrets already exists; move it aside before running make smoke-prod." >&2; \
		exit 1; \
	fi; \
	export COMPOSE_FILE=docker-compose.prod.yml:docker-compose.prod-smoke.override.yml; \
	export POSTGRES_USER=finance POSTGRES_DB=finance SMTP_HOST=mailpit SMTP_PORT=1025 SMTP_USER=smoke MAIL_FROM=noreply@finance.local FRONTEND_URL=http://localhost:8080 FRONTEND_PORT=8080; \
	cleanup() { \
		docker compose down -v >/dev/null 2>&1 || true; \
		rm -rf secrets; \
	}; \
	trap cleanup EXIT INT TERM; \
	mkdir -p secrets; \
	printf 'smoke-postgres-pass' > secrets/postgres_password; \
	printf 'postgresql+asyncpg://finance:smoke-postgres-pass@postgres:5432/finance' > secrets/database_url; \
	printf 'smoke-secret-key-at-least-32-characters-long' > secrets/secret_key; \
	printf 'smoke-smtp-pass' > secrets/smtp_password; \
	chmod 644 secrets/*; \
	docker compose config --quiet; \
	docker compose up -d --build --wait; \
	curl -fsSI http://localhost:8080/ | grep -iq '^content-security-policy:'; \
	(cd e2e && E2E_BASE_URL=http://localhost:8080 E2E_MAILPIT_URL=http://localhost:8025 npx playwright test tests/critical-flow.spec.ts)