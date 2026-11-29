# Personal Finance

**Personal Finance** es una aplicación web para gestionar tus finanzas personales de forma centralizada. Permite registrar múltiples cuentas y sus movimientos, importar extractos bancarios en formato CSV de manera idempotente y organizar automáticamente los gastos mediante reglas de categorización configurables.

Además, ofrece herramientas para definir presupuestos mensuales por categoría, hacer seguimiento del consumo frente a los límites establecidos y analizar las tendencias de gasto a lo largo del tiempo, todo ello operando con importes exactos en unidades menores sin aritmética de punto flotante.

## Stack tecnológico

| Pieza | Tecnología |
|---|---|
| Lenguaje / runtime | Python 3.12 |
| Gestor de paquetes | `uv` |
| HTTP | FastAPI |
| Validación | Pydantic v2 |
| ORM | SQLAlchemy 2 (async) + `asyncpg` |
| Migraciones | Alembic |
| Base de datos | PostgreSQL 16 |
| Caché / colas | Redis 7 |
| Trabajos en segundo plano | `arq` |
| Autenticación | Magic link por email + sesión en Redis (cookie `httpOnly`) |
| Email en desarrollo | Mailpit |
| Tiempo real | WebSocket nativo de FastAPI |
| Logging | `structlog` |
| Calidad | `ruff` + `mypy --strict` |
| Tests backend | `pytest` + `pytest-asyncio` + `httpx.AsyncClient` + `testcontainers` |
| Frontend | React 19 + Vite + TypeScript + Tailwind 4 |
| Datos en el cliente | TanStack Query + React Router 7 |
| Formularios | React Hook Form + Zod |
| Gráficas | Recharts |
| Tests frontend | Vitest + React Testing Library + MSW |
| E2E | Playwright |
| Contenedores | Docker Compose |
