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

### Pila E2E (Playwright + `docker-compose.e2e.yml`)

La suite E2E vive en `e2e/` y corre sobre **Chromium** contra un stack aislado definido en `docker-compose.e2e.yml`:

- **`postgres-e2e` y `redis-e2e`**: efímeros en `tmpfs` para arrancar limpios en cada ejecución.
- **`mailpit-e2e`**: captura los correos SMTP reales y expone la API HTTP en `http://localhost:8025`.
- **`backend-e2e`**: corre con `APP_ENV=test`, ejecuta `alembic upgrade head` al arrancar y comparte el volumen `e2e_uploads` con el worker.
- **`worker-e2e`**: worker `arq` con `APP_ENV=test` para procesar importaciones CSV y publicar progreso por Redis Pub/Sub.
- **`frontend-e2e`**: servidor Vite en `http://localhost:5173` proxiando `/api` (HTTP + WebSocket) hacia `backend-e2e`.

El helper `e2e/helpers/auth.ts` (`login(page, email)`) autentica pidiendo el magic link real desde `/login` y leyendo el enlace desde Mailpit (`GET /api/v1/messages`), probando así el flujo real de email sin endpoints de puerta trasera.

```bash
# 1. Levantar la pila E2E
docker compose -f docker-compose.e2e.yml up -d --build

# 2. Instalar dependencias y navegador Chromium (primera vez)
cd e2e
npm install
npx playwright install chromium

# 3. Ejecutar toda la suite o solo @smoke
npm test
npm run test:smoke

# 4. Abrir reporte HTML (en CI se activan 2 reintentos automáticos)
npm run report

# 5. Apagar y limpiar contenedores/volúmenes E2E
cd ..
docker compose -f docker-compose.e2e.yml down -v
```

Specs incluidos en `e2e/tests/`:
- `smoke.spec.ts` (`@smoke`): login visible, `/api/health` ok y `/api/ws` sin sesión rechazado.
- `critical-flow.spec.ts`: login por email, crear cuenta, añadir y categorizar gasto, crear presupuesto y comprobar progreso.
- `import.spec.ts`: importar fixture CSV, seguir progreso hasta el 100 %, verificar movimientos y reimportar con 0 insertados.
- `realtime.spec.ts`: sincronización en tiempo real entre dos pestañas abiertas.

### Pirámide de pruebas (4 capas)

| Capa | Qué valida | Herramientas | Cobertura objetivo |
|---|---|---|---|
| **Unit** | Lógica pura sin I/O: validaciones, cálculos, reglas de negocio, serialización | `pytest`, `hypothesis` (property-based), `polyfactory` (fixtures) | ≥ 80 % líneas/ramas |
| **Integración** | Interacción con BD, Redis, worker `arq`, email, WebSocket: rutas API reales contra contenedores reales | `pytest-asyncio`, `testcontainers` (PostgreSQL 16, Redis 7), `httpx.AsyncClient`, migraciones Alembic aplicadas 1× por sesión, transacciones con SAVEPOINT rollback | ≥ 80 % líneas/ramas |
| **Contrato / API** | Esquema OpenAPI estable (`operationId`, `cookieAuth`, `ErrorResponse`), versión serializada en `backend/openapi.json`, test de regresión si el JSON versionado diverge | `uv run python -m finance.export_openapi`, `tests/test_openapi_schema.py` | 100 % compatibilidad |
| **E2E** | Flujos críticos de usuario en navegador real: login magic-link, crear cuenta/transacción, importar CSV, ver progreso WS, presupuestos | `Playwright`, `docker-compose.e2e.yml`, `MSW` (mock API opcional), `Vitest` + `React Testing Library` (unitarios frontend) | Rutas principales (happy paths) |

> **Nota**: La cobertura combinada (unit + integración) se exige en **80 % líneas y ramas** (`fail_under = 80` en `pyproject.toml`). El reporte HTML se genera en `backend/htmlcov/index.html`.

### CI y protección de `main`

El workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) corre en cada `push` y `pull_request` hacia `main` con `permissions: contents: read`, `concurrency` (`cancel-in-progress: true`) y `timeout-minutes` por job:

| Check requerido | Job | Qué valida |
|---|---|---|
| `Lint & Typecheck` | `lint` | `ruff check`, `ruff format --check`, `mypy`, `npm run lint`, `npm run format:check`, `npm run typecheck` |
| `Backend tests` | `backend-test` | `pytest` con cobertura sobre servicios Postgres y Redis |
| `Frontend tests & build` | `frontend-test` | `vitest` con cobertura, `npm run build` y deriva de tipos OpenAPI (`generate:types` + `git diff --exit-code`) |
| `Security audit` | `audit` | `pip-audit` sobre `uv export` y `npm audit --audit-level=high` |
| `E2E tests (Playwright)` | `e2e` | `docker-compose.e2e.yml up --wait`, suite Playwright, artefactos solo si falla y `down -v` siempre |
| `Build production images` | `build-prod-images` | Valida `docker-compose.prod.yml`, construye imágenes `.prod` y verifica usuario no root y healthchecks en ejecución |

#### Política de protección de la rama `main`

- Exigir pull request antes de hacer merge (sin push directo a `main`).
- Exigir que pasen todos los checks de CI (`strict: true` — rama actualizada con `main`).
- Revisiones obligatorias en `0` (`required_approving_review_count: 0`) para flujo individual, manteniendo `dismiss_stale_reviews: true` (subir a `1` si se incorporan más colaboradores).
- Resolver conversaciones pendientes antes del merge.
- Prohibir *force pushes* y borrado de `main`.
- No aplicar excepciones ni para administradores (`enforce_admins: true`).

> **Estado actual:** **activa** en GitHub sobre la rama `main` (repositorio público).

Comando `gh` utilizado para aplicarla:

```bash
gh api --method PUT repos/antoniojvargas/personal-finance-fastapi/branches/main/protection \
  --input - <<'EOF'
{
  "required_status_checks": {
    "strict": true,
    "contexts": [
      "Lint & Typecheck",
      "Backend tests",
      "Frontend tests & build",
      "Security audit",
      "E2E tests (Playwright)"
    ]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "required_approving_review_count": 0
  },
  "required_conversation_resolution": true,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
EOF
```

### Pila de producción (`docker-compose.prod.yml`)

La pila `finance-prod` no usa *bind mounts* y separa el tráfico en dos redes: `finance-internal` (`internal: true`, sin salida a internet ni puertos publicados) para `postgres`, `redis`, `migrate`, `backend` y `worker`, y `finance-proxy` (`172.28.0.0/24`) entre `frontend` (nginx no root en `:8080`) y `backend` (`uvicorn` con `--proxy-headers --forwarded-allow-ips 172.28.0.0/24`).

- **Imágenes multi-stage no root**: `backend/Dockerfile.prod` (UID `10001`, `PYTHONDONTWRITEBYTECODE=1`, incluye `alembic` para `migrate`) y `backend/frontend/Dockerfile.prod` (`nginxinc/nginx-unprivileged`, UID `101`, gzip, CSP, fallback SPA y caché `immutable` solo en `/assets/`).
- **Migraciones**: servicio `migrate` de una sola ejecución (`alembic upgrade head`, `restart: "no"`); `backend` y `worker` esperan a `service_completed_successfully`.
- **Volumen compartido**: `imports_data:/data/uploads` en `backend` y `worker`.
- **Secretos**: archivos en `./secrets/` montados como Docker secrets y leídos vía `*_FILE` (`postgres_password`, `database_url`, `secret_key`, `smtp_password`).
- **Apagado ordenado**: la API cierra los WebSocket con código `1001`, Redis Pub/Sub y el engine SQLAlchemy; el worker espera hasta `25s` al lote en curso ante `SIGTERM` (`stop_grace_period: 30s`) y confirma cada lote en BD.

#### Verificación local

```bash
# 1. Preparar variables no sensibles
cp .env.production.example .env.production

# 2. Crear secretos (en producción usar permisos 600 y propietario UID 10001 para backend/worker/migrate)
mkdir -p secrets
printf '%s' 'cambia-por-password-pg' > secrets/postgres_password
printf '%s' 'postgresql+asyncpg://finance:cambia-por-password-pg@postgres:5432/finance' > secrets/database_url
printf '%s' 'cambia-por-una-clave-aleatoria-de-al-menos-32-caracteres' > secrets/secret_key
printf '%s' 'cambia-por-password-smtp' > secrets/smtp_password

# 3. Construir y levantar esperando a que todos los servicios estén saludables
FRONTEND_PORT=18080 docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --wait

# 4. Comprobar estado (migrate en Exited (0), resto healthy) y usuarios no root
docker compose -f docker-compose.prod.yml --env-file .env.production ps -a
docker exec finance-prod-backend-1 id -u   # 10001
docker exec finance-prod-worker-1 id -u    # 10001
docker exec finance-prod-frontend-1 id -u  # 101

# 5. Comprobar volumen compartido backend <-> worker
docker exec finance-prod-backend-1 touch /data/uploads/.verify
docker exec finance-prod-worker-1 sh -c 'test -f /data/uploads/.verify && rm /data/uploads/.verify'

# 6. Comprobar proxy /api/health, fallback SPA, cabeceras CSP, gzip y WebSocket sin sesión
curl -fsS http://127.0.0.1:18080/api/health
curl -sI http://127.0.0.1:18080/transactions
ASSET=$(docker exec finance-prod-frontend-1 sh -c 'ls /usr/share/nginx/html/assets/index-*.js | head -n1 | xargs basename')
curl -sI -H "Accept-Encoding: gzip" "http://127.0.0.1:18080/assets/$ASSET"
curl -s -o /dev/null -w "%{http_code}\n" -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  http://127.0.0.1:18080/api/ws   # 403

# 7. Probar apagado ordenado del worker y la API (Exited 0 sin SIGKILL)
docker compose -f docker-compose.prod.yml --env-file .env.production stop worker backend
docker compose -f docker-compose.prod.yml --env-file .env.production logs --tail=20 worker backend

# 8. Limpiar contenedores y volúmenes de prueba (y borrar secretos temporales si no son reales)
docker compose -f docker-compose.prod.yml --env-file .env.production down -v
```

### Variables de entorno principales

Ver `.env.example` para la lista completa. Las obligatorias son:

- `DATABASE_URL` - Conexión a PostgreSQL (asyncpg)
- `REDIS_URL` - Conexión a Redis
- `SECRET_KEY` - Clave secreta (mín. 32 caracteres)
- `FRONTEND_URL` - URL del frontend para CORS y cookies
- `SMTP_*` - Configuración de email (Mailpit en dev)