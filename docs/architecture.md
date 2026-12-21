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
│   ├── config.py         # Settings management & *_FILE Docker secrets
│   ├── cookies.py        # Standardized HttpOnly session cookie helpers
│   ├── errors.py         # Application errors & handlers
│   ├── event_publisher.py# Redis Pub/Sub publisher for ledger events
│   ├── health.py         # Dependency health checks (Postgres + Redis)
│   ├── logging.py        # Structured logging (structlog)
│   ├── mail.py           # SMTP / InMemory magic-link mailer
│   ├── middleware.py     # Request ID, access log, security headers
│   ├── money.py          # Immutable Money value object (minor units)
│   ├── ratelimit.py      # Redis rate limiting helpers
│   └── sessions.py       # Redis-backed sessions with SHA-256 keys & GETEX
├── db/                   # Database setup
│   ├── engine.py         # Async engine, session management, close_db()
│   └── base.py           # Declarative base, UUID v7 & timestamp mixins
├── modules/              # Feature modules (each self-contained)
│   ├── auth/
│   ├── accounts/
│   ├── transactions/
│   ├── transfers/
│   ├── categories/
│   ├── budgets/
│   ├── imports/
│   ├── reports/
│   └── websocket/        # /api/ws real-time endpoint (1001 on shutdown)
│       ├── models.py     # SQLAlchemy models
│       ├── schemas.py    # Pydantic request/response models
│       ├── repository.py # Data access (ONLY SQLAlchemy here)
│       ├── service.py    # Business logic (NO SQLAlchemy)
│       └── router.py     # HTTP / WebSocket endpoints
├── worker/               # Background jobs (arq)
│   ├── jobs.py           # Batched CSV import job & resource cleanup
│   └── settings.py       # Worker configuration (queue, timeout, shutdown)
└── main.py               # FastAPI app factory & graceful shutdown lifespan
```

## Key Design Decisions

### Money Handling & Currency Isolation
- **Never use `float`** for money. All amounts are stored as signed integers in minor units (cents, eurocents, yen, etc.): positive = income, negative = expense.
- Currency is stored separately as an ISO 4217 3-letter uppercase code on `Account`.
- Immutable `Money(amount_minor: int, currency: str)` value object (`core/money.py`) enforces:
  - Type validation (`int` only for `amount_minor`, 3-letter ISO string for `currency`).
  - Currency decimal precision table: `0` decimals (`JPY`, `KRW`, `VND`, `CLP`, `PYG`), `2` decimals default (`EUR`, `USD`, `GBP`, `MXN`, etc.), `3` decimals (`KWD`, `BHD`, `OMR`, `JOD`, `TND`, `LYD`).
  - **Currencies are never mixed**: `Money.__add__` and `Money.__sub__` raise `ValueError` if currencies differ.
- **Reports never aggregate across currencies**: `modules/reports/repository.py` groups spending by `(category/month, currency)` and cashflow by `(month, currency)`. The frontend (`lib/report-transforms.ts` + `ReportsPage.tsx`) renders separate charts and textual tables per currency.
- **Transfers**: stored as linked transaction pairs (`transfer_id`) where each leg uses its own account's currency and explicit minor-unit amount (no implicit FX conversion).
- In JSON: integer `*_minor` + ISO `currency` field. In UI: formatted with `Intl.NumberFormat('es-ES', ...)`.

### Authentication (Magic Link)

**Goal**: Passwordless authentication — no passwords to leak, no credential stuffing, no reset flows.

#### Flow

```
┌─────────┐     POST /api/auth/magic-link     ┌─────────────┐
│  SPA    │ ─────────────────────────────────▶ │   Backend   │
│         │  { "email": "user@domain" }       │             │
└─────────┘                                    └──────┬──────┘
                                                      │
                               (always same response) │
                                                      ▼
                              ┌─────────────────────────────────────┐
                              │  1. Lookup user by email            │
                              │  2. Generate 32-byte random token   │
                              │  3. Store SHA256(token) + metadata  │
                              │     in login_tokens table           │
                              │  4. Send email with magic link      │
                              │     containing PLAIN token          │
                              │  5. Return 202 Accepted regardless  │
                              │     whether email exists            │
                              └─────────────────────────────────────┘
                                                      │
                                                      ▼
┌─────────┐     Email with link:                    ┌─────────────┐
│  User   │  {FRONTEND_URL}/auth/verify?token=...   │   Browser   │
│ clicks  │ ──────────────────────────────────────▶ │             │
└─────────┘                                       └──────┬──────┘
                                                          │
                                        ┌─────────────────┘
                                        ▼
                          ┌─────────────────────────────────────────┐
                          │  SPA loads, extracts token from URL     │
                          │  POST /api/auth/verify { "token": "..." }│
                          │  ─────────────────────────────────────▶  │
                          │                                         │
                          │  Backend:                                │
                          │  1. Hash token → SHA256                 │
                          │  2. Atomic UPDATE login_tokens          │
                          │     SET used_at = now()                 │
                          │     WHERE token_hash = ?                │
                          │       AND used_at IS NULL               │
                          │       AND expires_at > now()            │
                          │     RETURNING *                         │
                          │  3. If no row → 401 Invalid/expired     │
                          │  4. Create session in Redis (30d TTL)   │
                          │  5. Set HttpOnly cookie with session_id │
                          │  6. Return 200 { "message": "Login..." }│
                          └─────────────────────────────────────────┘
```

**Why POST from SPA, not GET from email link?**

The magic link email contains a GET link (e.g., `https://app.example.com/auth/verify?token=abc123`) because that's what users expect — they click a link. However, **the actual verification is a POST from the SPA**, not a direct GET to the backend. Here's why:

| Threat | GET direct to backend | POST from SPA |
|--------|----------------------|---------------|
| **Email security scanners** (Microsoft Defender, Proofpoint, Google, corporate gateways) | ✅ **Follow GET links** to scan for malware/phishing — would consume the single-use token, invalidating it before the user clicks | ❌ **Do not POST** — scanners only follow GET links |
| **Email client previews/prefetch** (Outlook, Gmail, Apple Mail) | ✅ May prefetch GET links for preview | ❌ Never POST |
| **Browser prefetch/prerender** | ✅ May speculatively fetch GET | ❌ Never POST |
| **Accidental double-click** | ⚠️ Could send two GETs (race condition) | ✅ SPA can disable button after first click |
| **Referer header leakage** | ⚠️ Token in URL sent to third-party resources on page | ✅ Token in POST body, not URL |

**Implementation**: The email link points to the **frontend** (`{FRONTEND_URL}/auth/verify?token=...`). The SPA loads, reads the token from `window.location.search`, then calls `POST /api/auth/verify` with JSON `{ "token": "..." }`. This ensures:
- Token consumed only when user *intentionally* completes the flow in the app
- Atomic `UPDATE ... WHERE used_at IS NULL AND expires_at > now() RETURNING` prevents race conditions (two simultaneous POSTs → only one succeeds)
- Token never appears in backend access logs (not in URL)

#### Security Decisions

| Decision | Rationale |
|----------|-----------|
| **No password storage** | Eliminates credential leaks, reset flows, stuffing attacks |
| **Token TTL: 15 minutes** | Short window limits exposure if email intercepted |
| **Single-use token** | Prevents replay; consumed on verification |
| **Only SHA-256 stored** | DB breach → no usable tokens (preimage resistance) |
| **Identical response for exist/non-exist** | Prevents email enumeration (account discovery) |
| **POST verification (not GET)** | Email scanners/previewers won't consume the token |
| **Session in Redis** | Revocable instantly (logout, security events, admin action) |
| **Cookie: `HttpOnly; SameSite=Lax; Secure`** | XSS can't read; CSRF mitigated; HTTPS only in prod |
| **Session TTL: 30 days rolling** | Balance UX (stay logged in) vs. risk (bounded exposure) |
| **Token entropy: 32 bytes (256 bits)** | Cryptographically unguessable |

#### Database: `login_tokens` table

```sql
CREATE TABLE login_tokens (
    id           UUID PRIMARY KEY DEFAULT uuid_generate_v7(),
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   BYTEA NOT NULL,          -- SHA256(token)
    expires_at   TIMESTAMPTZ NOT NULL,    -- now + 15 min
    used_at      TIMESTAMPTZ,             -- null until consumed
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON login_tokens (user_id, used_at) WHERE used_at IS NULL;
```

#### Redis Session (`core/sessions.py` & `core/cookies.py`)

```
Session ID (cookie):  secrets.token_hex(32)  (64 hex chars, 256 bits entropy)
Redis session key:    session:{sha256(session_id)}
Redis session value:  JSON { "user_id": "...", "created_at": "...", "user_agent": "...", "ip_address": "..." }
Redis user index:     user_sessions:{user_id}  (SET of active session hashes for bulk revocation)
TTL:                  30 days (sliding on every validation via atomic Redis GETEX)
```

- Only the **SHA-256 hash** of the session ID is stored in Redis — a Redis read dump does not expose usable session tokens.
- Cookie: `session=<hex>; HttpOnly; SameSite=Lax; Secure (outside development); Path=/; Max-Age=2592000`.
- Per-user set `user_sessions:{user_id}` allows revoking all sessions for a user immediately on security events.

#### Token Generation

```python
# 32 random bytes → URL-safe base64 (no padding)
token = secrets.token_urlsafe(32)  # 43 chars, 256 bits entropy
token_hash = hashlib.sha256(token.encode()).digest()  # 32 bytes stored
```

#### Email Template (Text + HTML)

```
Subject: Your login link for Personal Finance

Hi,

Click the link below to sign in (expires in 15 minutes):

{frontend_url}/auth/verify?token={plain_token}

If you didn't request this, ignore this email.
```

#### Rate Limiting (`core/ratelimit.py` & `core/config.py`)

- **Magic link request**: `5` requests / hour per email (`MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR`) and `20` requests / hour per IP (`MAGIC_LINK_RATE_LIMIT_PER_IP_PER_HOUR`).
- Applied via Redis counters to prevent email bombing and enumeration bursts.

#### Logout

```
POST /api/auth/logout
→ Delete session:{sha256(session_id)} and remove from user_sessions:{user_id}
→ Clear cookie (Set-Cookie: session=; Max-Age=0)
→ 204 No Content
```

#### Session Refresh (Sliding TTL)

On each authenticated request (HTTP or WebSocket handshake):
- `validate_session()` executes an atomic Redis `GETEX key EX <ttl_seconds>` — fetches the session payload and resets its 30-day TTL in a single round trip.
- No new cookie is required (same session ID).

### Import Deduplication (Hash with Ordinal)
- Implemented in `worker/jobs.py` (`compute_import_hash` and `_OrdinalKey`):
  ```
  ordinal_key = (booked_on_iso, amount_minor, normalized_description)
  import_hash = SHA-256(booked_on_iso, amount_minor, normalized_description, ordinal)
  ```
- `normalized_description` is lowercased with collapsed whitespace; `ordinal` is the zero-based occurrence counter for that exact `(date, amount_minor, description)` tuple within the CSV file (`seen_keys` spans all 500-row batches in the job).
- **Why ordinal matters**: two identical coffees at the same café for the same amount on the same day receive `ordinal=0` and `ordinal=1`, yielding distinct hashes so both are imported. Re-importing the exact same CSV regenerates `ordinal=0` and `ordinal=1`, hitting `UNIQUE (account_id, import_hash)` via PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` → **0 inserted, 2 duplicates**.
- `imports/router.py` commits the `ImportJob` row before enqueueing onto ARQ queue `"finance"`, avoiding a race where the worker reads a not-yet-committed job.
- The worker commits after every 500-row batch so completed work persists even if graceful shutdown interrupts a large import.

### Real-time (WebSocket & Redis Pub/Sub)
- WebSocket endpoint `/api/ws` (`modules/websocket/router.py`) authenticates with the same `session` cookie and validates the `Origin` header against `FRONTEND_URL` (rejects missing/invalid origin or unauthenticated requests).
- Subscribes to per-user Redis Pub/Sub channels: `import:{user_id}` (`type: "import_progress"`) and `ledger:{user_id}` (`type: "ledger_update"`).
- **Multi-replica**: because all replicas publish and subscribe through shared Redis Pub/Sub, clients receive updates regardless of which backend replica holds their WebSocket.
- **Best-effort delivery**: Pub/Sub is fire-and-forget (no persistence, ACK, ordering guarantee, or replay after disconnect). The REST API is the source of truth; WebSocket messages act as invalidation/update hints.
- **Frontend client**: `useRealtime()` maintains a single reference-counted shared WebSocket connection per tab with exponential backoff + jitter. `useLedgerRealtimeSync` updates/invalidates TanStack Query caches on `transaction.*` events and invalidates all ledger queries upon reconnection.
- **Graceful shutdown**: on `SIGTERM`, FastAPI closes every tracked WebSocket with code `1001 Going Away`, closes the Redis Pub/Sub client, and disposes the SQLAlchemy engine.

### Database
- Async SQLAlchemy 2.0 + asyncpg
- UUID v7 primary keys (generated in app, sortable)
- `MappedAsDataclass` for clean models
- Naming convention for stable Alembic migrations
- `lazy="raise"` on relationships — unplanned access fails in tests
- `alembic/env.py` honors `DATABASE_URL_FILE` (Docker secrets) and `DATABASE_URL`

### Background Jobs
- `arq` worker (`worker/settings.py`) on dedicated Redis queue `"finance"` with `arq --check` healthcheck.
- CSV import: batched (500 rows), commits per batch, progress published via Redis Pub/Sub.
- All 6 SQLAlchemy model modules are imported in `worker/jobs.py` so mapper relationships configure cleanly outside FastAPI.
- Errors per row collected without aborting the entire file; idempotent via `import_hash`.
- **Graceful shutdown**: `job_timeout = 300`, `handle_signals = True`, `job_completion_wait = 25` (fits inside Docker `stop_grace_period: 30s`), and `on_shutdown` disposes the worker Redis client and SQLAlchemy engine.

## Known Limitations

- **No FX conversion**: currencies are strictly isolated; reports and totals never convert or sum across different currencies.
- **Best-effort WebSocket delivery**: Redis Pub/Sub provides no persistence, replay, or ordering guarantees. Clients rely on REST refetches (especially on reconnect) for consistency.
- **Shared filesystem for CSV uploads**: `backend` and `worker` share a named Docker volume (`imports_data:/data/uploads`) rather than object storage (S3/R2). Scaling across multiple hosts requires migrating upload storage.
- **Redis dependency for auth & rate limiting**: sessions and rate-limit counters live exclusively in Redis with no local in-memory fallback.
- **Large CSV shutdown window**: on `SIGTERM`, the worker waits up to `25s` (`stop_grace_period: 30s`) for the in-flight job. Imports taking longer than `25s` stop after the last committed 500-row batch.
- **Single-locale formatting**: UI strings and `Intl.NumberFormat` default to `es-ES`, while API error messages are in English.
- **Secret file permissions**: Docker `*_FILE` secrets mounted into `backend`, `worker`, and `migrate` must be readable by container UID `10001` (`appuser`).
- **No MFA / passkeys**: authentication relies solely on single-use email magic links.
- **Legacy directory layout**: root `frontend/` is empty; the React/Vite app lives in `backend/frontend/`.
- **ESLint peer range**: `eslint-plugin-jsx-a11y@6.10.2` declares a peer range older than `eslint@10`, so frontend installs use `npm ci --legacy-peer-deps`.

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