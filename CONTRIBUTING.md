# Guía de contribución

Gracias por contribuir a **Personal Finance**. Sigue estas convenciones para mantener los cambios pequeños, verificables y fáciles de revisar.

## Dos reglas fundamentales

1. **"un refactor no cambia comportamiento: primero un test de caracterización"**
   - Antes de mover, dividir o limpiar código, asegúrate de que el comportamiento actual esté fijado por tests (por ejemplo, snapshots en `backend/tests/test_endpoint_snapshots.py`, `test_websocket_contract_snapshots.py`, `test_auth_cookie_contract_snapshots.py` o tests de unidad en Vitest).
   - No mezcles cambios funcionales con refactors en el mismo commit o PR.
2. **"una corrección empieza con un test que reproduce el defecto"**
   - Escribe primero un test mínimo que falle con el bug actual, comprueba que falla por la razón esperada y después aplica la corrección mínima hasta dejarlo en verde.

## Ramas

Nunca se hace push directo a `main` (la rama está protegida). Crea siempre una rama desde `main` actualizada usando un prefijo descriptivo:

- `feat/<tema>` — nueva funcionalidad
- `fix/<tema>` — corrección de defecto
- `refactor/<tema>` — refactor sin cambio de comportamiento
- `perf/<tema>` — optimización de consultas, índices o pools
- `test/<tema>` — tests o infraestructura de pruebas
- `chore/<tema>` — mantenimiento, limpieza o Docker
- `ci/<tema>` — cambios en GitHub Actions o Dependabot
- `docs/<tema>` — documentación y ADRs

Ejemplo:

```bash
git checkout main
git pull --ff-only origin main
git checkout -b fix/import-retry-counters
```

## Commits

Usa [Conventional Commits](https://www.conventionalcommits.org/) en minúsculas, en modo imperativo y con alcance opcional:

```text
<tipo>(<alcance>): <resumen corto>
```

Tipos habituales: `feat`, `fix`, `refactor`, `perf`, `test`, `chore`, `build`, `ci`, `docs`.

- Mantén cada commit enfocado en un único cambio lógico.
- No incluyas secretos, archivos `.env` reales ni artefactos temporales.
- Si cambias contratos de API o WebSocket, regenera y commitea los artefactos generados en el mismo cambio:
  - `backend/openapi.json` ↔ `backend/frontend/src/api/types.ts`
  - `backend/realtime.schema.json` ↔ `backend/frontend/src/realtime/types.ts`
  - `backend/requests.http`

## Verificación antes de abrir PR

Ejecuta únicamente lo que aplique a los archivos tocados (o todo antes de mergear):

```bash
# Backend (desde backend/)
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest -n auto --cov=finance --cov-report=term-missing --cov-branch

# Contratos (si cambiaron endpoints o mensajes WebSocket)
cd backend && uv run python -m finance.export_openapi && uv run python -m finance.export_realtime_schema
cd backend/frontend && npm run generate:types && npm run generate:realtime-types

# Frontend (desde backend/frontend/)
npm run lint
npm run format:check
npm run typecheck
npm run test:coverage
npm run build

# E2E (desde la raíz y e2e/)
docker compose -f docker-compose.e2e.yml up -d --build --wait
cd e2e && npm test
docker compose -f docker-compose.e2e.yml down -v

# Smoke de producción (nginx + CSP, desde la raíz)
make smoke-prod
```

## Pull Requests y CI

Cada PR hacia `main` ejecuta 7 jobs en [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

- **Requeridos por protección de rama (`strict: true`)**: `Lint & Typecheck`, `Backend tests`, `Frontend tests & build`, `Security audit`, `E2E tests (Playwright)`.
- **Adicionales en cada PR**: `Build production images` (incluye verificación de tamaños y ausencia de herramientas de build en el runtime) y `Prod smoke (nginx + CSP)`.

Requisitos antes de fusionar:

- La rama está actualizada con `main`.
- Todos los checks de CI están en verde.
- Las conversaciones de revisión están resueltas.
- La documentación relevante (`README.md`, `docs/`) refleja el cambio si aplica.
