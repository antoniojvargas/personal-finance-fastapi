# Personal Finance

Una aplicación de finanzas personales para registrar **cuentas** y **movimientos**, importar extractos bancarios en **CSV**, categorizar gastos con **reglas de categorización**, fijar **presupuestos mensuales por categoría** y visualizar **tendencias de gasto** e informes de flujo de caja. El objetivo es ofrecer una visión clara y privada de a dónde va el dinero, sin depender de servicios externos ni compartir datos bancarios.

La app usa **magic link** por email (sin contraseñas) para autenticar al usuario, mantiene la sesión en Redis con cookies `HttpOnly`, y procesa las importaciones de CSV en segundo plano con un worker `arq` que publica el progreso en tiempo real vía WebSocket. Los importes se guardan siempre en unidades menores (céntimos) como enteros para evitar errores de punto flotante, y cada movimiento importado recibe un hash que impide duplicados al reimportar el mismo archivo.

## Stack

| Capa | Tecnología | Versión |
|---|---|---|
| Lenguaje / runtime | Python | 3.12 |
| Gestor de paquetes | uv | — |
| API framework | FastAPI | — |
| Validación | Pydantic | v2 |
| ORM | SQLAlchemy 2 (async) + asyncpg | — |
| Migraciones | Alembic | — |
| Base de datos | PostgreSQL | 16 |
| Caché / colas | Redis | 7 |
| Worker async | arq | — |
| Auth | Magic link (email) + sesión Redis + cookie HttpOnly | — |
| Email (dev) | Mailpit | — |
| Tiempo real | WebSocket nativo FastAPI + Redis Pub/Sub | — |
| Logging | structlog | — |
| Calidad backend | ruff (lint + format) + mypy --strict | — |
| Tests backend | pytest + pytest-asyncio + httpx + testcontainers | — |
| Frontend | React 19 + Vite + TypeScript + Tailwind 4 | — |
| Estado cliente | TanStack Query + React Router 7 | — |
| Formularios | React Hook Form + Zod | — |
| Gráficas | Recharts | — |
| Tests frontend | Vitest + React Testing Library + MSW | — |
| E2E | Playwright | — |
| Contenedores | Docker Compose (dev, test, e2e, prod) | — |

## Puertos

| Servicio | Puerto | Descripción |
|---|---|---|
| Frontend | 5173 | Aplicación React (Vite dev server) |
| Backend API | 3000 | API FastAPI (health: `/api/health`, docs: `/api/docs`) |
| PostgreSQL | 5432 | Base de datos principal |
| Redis | 6379 | Caché, colas, sesiones, Pub/Sub |
| Mailpit UI | 8025 | Interfaz web para ver emails de desarrollo |
| Mailpit SMTP | 1025 | Servidor SMTP para envío de emails |

## Arranque rápido

### Requisitos previos

- Docker y Docker Compose
- `make` (opcional, para usar el Makefile)

### Desarrollo

```bash
# Clonar el repositorio
git clone <repo-url>
cd personal-finance-fastapi

# Copiar variables de entorno
cp .env.example .env
# Editar .env si es necesario (SECRET_KEY, etc.)

# Levantar todos los servicios
make up
# o: docker compose up --build -d
```

La aplicación estará disponible en:
- **Frontend**: http://localhost:5173
- **API docs**: http://localhost:3000/api/docs
- **Emails (Mailpit)**: http://localhost:8025

### Comandos útiles (Makefile)

```bash
make up           # Iniciar servicios
make down         # Parar y limpiar volúmenes
make logs         # Ver logs en tiempo real
make migrate      # Ejecutar migraciones de BD
make revision msg="mensaje"  # Nueva migración Alembic
make seed         # Poblar BD con datos demo
make test         # Tests backend
make test-frontend # Tests frontend
make lint         # Linting (backend + frontend)
make format       # Formateo de código
make help         # Ver todos los comandos
```

### Tests

```bash
# Tests unitarios e integración backend
make test

# Tests unitarios frontend
make test-frontend

# Tests E2E (requiere docker-compose.e2e.yml)
make test-e2e
```

### Pirámide de pruebas (4 capas)

| Capa | Qué valida | Herramientas | Cobertura objetivo |
|---|---|---|---|
| **Unit** | Lógica pura sin I/O: validaciones, cálculos, reglas de negocio, serialización | `pytest`, `hypothesis` (property-based), `polyfactory` (fixtures) | ≥ 80 % líneas/ramas |
| **Integración** | Interacción con BD, Redis, worker `arq`, email, WebSocket: rutas API reales contra contenedores reales | `pytest-asyncio`, `testcontainers` (PostgreSQL 16, Redis 7), `httpx.AsyncClient`, migraciones Alembic aplicadas 1× por sesión, transacciones con SAVEPOINT rollback | ≥ 80 % líneas/ramas |
| **Contrato / API** | Esquema OpenAPI estable (`operationId`, `cookieAuth`, `ErrorResponse`), versión serializada en `backend/openapi.json`, test de regresión si el JSON versionado diverge | `uv run python -m finance.export_openapi`, `tests/test_openapi_schema.py` | 100 % compatibilidad |
| **E2E** | Flujos críticos de usuario en navegador real: login magic-link, crear cuenta/transacción, importar CSV, ver progreso WS, presupuestos | `Playwright`, `docker-compose.e2e.yml`, `MSW` (mock API opcional), `Vitest` + `React Testing Library` (unitarios frontend) | Rutas principales (happy paths) |

> **Nota**: La cobertura combinada (unit + integración) se exige en **80 % líneas y ramas** (`fail_under = 80` en `pyproject.toml`). El reporte HTML se genera en `backend/htmlcov/index.html`.

### Variables de entorno principales

Ver `.env.example` para la lista completa. Las obligatorias son:

- `DATABASE_URL` - Conexión a PostgreSQL (asyncpg)
- `REDIS_URL` - Conexión a Redis
- `SECRET_KEY` - Clave secreta (mín. 32 caracteres)
- `FRONTEND_URL` - URL del frontend para CORS y cookies
- `SMTP_*` - Configuración de email (Mailpit en dev)