# Architecture

## Layered Architecture

The application follows a strict layered architecture with clear separation of concerns:

```
┌─────────────────────────────────────┐
│           Router (HTTP)             │  ← Knows HTTP, request/response, validation
├─────────────────────────────────────┤
│           Service (Logic)           │  ← Business logic, NO HTTP, NO SQLAlchemy
├─────────────────────────────────────┤
│         Repository (Data)           │  ← ONLY layer that touches SQLAlchemy
├─────────────────────────────────────┤
│         Database (PostgreSQL)       │
└─────────────────────────────────────┘
```

### Rules

1. **Router**: Handles HTTP concerns only — request parsing, response serialization, status codes, authentication. Delegates to Service.
2. **Service**: Contains pure business logic. No HTTP framework imports, no SQLAlchemy. Receives domain objects, returns domain objects. Coordinates multiple repositories if needed.
3. **Repository**: The ONLY layer that imports and uses SQLAlchemy. Performs all database queries. No business logic.

## Directory Structure

```
backend/src/finance/
├── core/                 # Cross-cutting concerns
│   ├── config.py         # Settings management
│   ├── logging.py        # Structured logging (structlog)
│   ├── errors.py         # Application errors & handlers
│   └── security.py       # Token hashing, session management
├── db/                   # Database setup
│   ├── engine.py         # Async engine, session management
│   └── base.py           # Declarative base, mixins
├── modules/              # Feature modules (each self-contained)
│   ├── auth/
│   ├── accounts/
│   ├── transactions/
│   ├── categories/
│   ├── budgets/
│   ├── imports/
│   └── reports/
│       ├── models.py     # SQLAlchemy models
│       ├── schemas.py    # Pydantic request/response models
│       ├── repository.py # Data access (ONLY SQLAlchemy here)
│       ├── service.py    # Business logic (NO SQLAlchemy)
│       └── router.py     # HTTP endpoints
├── worker/               # Background jobs (arq)
│   └── settings.py       # Worker configuration
└── main.py               # FastAPI app factory
```

## Key Design Decisions

### Money Handling
- **Never use `float`** for money. All amounts stored as integers in minor units (cents, eurocents, etc.)
- Currency stored separately (ISO 4217, 3 letters) on the Account
- `Money` value object in `core/money.py` handles formatting/parsing per currency decimals (JPY=0, USD=2, KWD=3)
- In JSON: integer + currency field. In UI: `Intl.NumberFormat`

### Authentication
- **Magic link only** — no passwords to leak
- Token: single-use, 15 min TTL, only SHA-256 hash stored
- Session in Redis (revocable), cookie `HttpOnly; SameSite=Lax; Secure` in prod
- Verification is `POST` from SPA (email scanners would consume GET links)

### Import Deduplication
- `import_hash = SHA256(date, amount, normalized_description, file_row_ordinal)`
- Unique constraint on `(account_id, import_hash)` → reimporting same CSV = 0 duplicates
- Ordinal needed: two identical coffees same day = two distinct transactions

### Real-time
- WebSocket `/api/ws` authenticated via same session cookie
- Redis Pub/Sub channels: `import:{user_id}`, `ledger:{user_id}`
- Multi-replica ready (Pub/Sub fans out)
- Best-effort delivery; source of truth is REST API

### Database
- Async SQLAlchemy 2.0 + asyncpg
- UUID v7 primary keys (generated in app, sortable)
- `MappedAsDataclass` for clean models
- Naming convention for stable Alembic migrations
- `lazy="raise"` on relationships — unplanned access fails in tests

### Background Jobs
- `arq` worker with Redis queue
- CSV import: batched (500 rows), progress via Redis Pub/Sub
- Errors per row collected, don't abort entire file
- Idempotent via `import_hash`

## Testing Strategy

Four layers:
1. **Unit backend** — pure functions, services with mocked repositories
2. **Integration backend** — real DB (testcontainers), full request cycle
3. **Unit frontend** — Vitest + React Testing Library + MSW
4. **E2E** — Playwright against full stack (docker-compose.e2e.yml)

## Error Handling

All errors return consistent envelope:
```json
{
  "error": {
    "code": "VALIDATION_ERROR|NOT_FOUND|...",
    "message": "Human readable",
    "details": [{"field": "...", "issue": "..."}]
  }
}
```

- `AppError` hierarchy for domain errors
- FastAPI `RequestValidationError` → `VALIDATION_ERROR` with field details
- Unhandled exceptions → 500 `INTERNAL_ERROR` (no stack in response)

## Logging

- `structlog` with contextvars
- Dev: pretty console; Prod: JSON
- Request ID via middleware (`X-Request-Id`)
- Sensitive fields (cookies, auth headers, passwords) redacted
- Access log never includes `Cookie`, `Set-Cookie`, `Authorization`

## Migrations (Alembic)

- Async mode with `async_engine_from_config` for online migrations
- Autogenerate uses sync connection (psycopg2) for metadata inspection
- **CRITICAL**: Never version autogenerate output without manual review
  - Check all column types, constraints, indexes
  - Verify CHECK constraints are preserved (e.g., `month` day 1, account type enum)
  - Confirm ON DELETE CASCADE/SET NULL on foreign keys
  - Verify partial indexes and unique constraints
  - Ensure naming convention produces stable constraint names
  - Review CHECK constraints for correctness (e.g., `month` day 1, match_type enum)
  - The autogenerate plugin is a starting point, not a finished migration