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

#### Redis Session

```
Key:    session:{session_id}  (UUID v7)
Value:  JSON { "user_id": "...", "created_at": "..." }
TTL:    30 days (sliding on each request)
```

Cookie: `session_id=<uuid>; HttpOnly; SameSite=Lax; Secure; Path=/; Max-Age=2592000`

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

#### Rate Limiting

- **Magic link request**: 3 requests / hour per email (prevents spam)
- **Verification attempts**: 5 attempts / token (then auto-invalidates)
- Applied via Redis counters with sliding window

#### Logout

```
POST /auth/logout
→ Delete session from Redis
→ Clear cookie (Set-Cookie: session_id=; Max-Age=0)
→ 204 No Content
```

#### Session Refresh (Sliding TTL)

On each authenticated request:
- If session TTL < 24h remaining → reset to 30d in Redis
- No new cookie needed (same session_id)

### Import Deduplication
- `import_hash = SHA256(date, amount, normalized_description, file_row_ordinal)`
- Unique constraint on `(account_id, import_hash)` → reimporting same CSV = 0 duplicates
- Ordinal needed: two identical coffees same day = two distinct transactions

### Real-time
- WebSocket `/api/ws` authenticated via same session cookie
- Redis Pub/Sub channels: `import:{user_id}`, `ledger:{user_id}`
- **Multi-replica**: because all replicas publish and subscribe through the shared Redis Pub/Sub, real-time updates already work with multiple backend replicas — a client may be connected to any replica and still receive events for its user
- **Best-effort delivery**: Pub/Sub is fire-and-forget (no persistence, acknowledgement, ordering guarantee, or replay after disconnect). The source of truth is the REST API; clients should treat WebSocket messages as hints and re-fetch/reconcile state through the API (on reconnect and as needed)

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