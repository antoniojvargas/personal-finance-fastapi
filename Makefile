.PHONY: help up down logs migrate revision seed test test-frontend test-e2e lint format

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