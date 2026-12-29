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
| Logging / trazas | structlog + OpenTelemetry (consola / OTLP opcional) | — |
| Calidad backend | ruff (lint + format) + mypy --strict | — |
| Tests backend | pytest + pytest-asyncio + pytest-xdist + httpx + testcontainers + syrupy | — |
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
| Backend API | 3000 | API FastAPI (health: `/api/health`, `/api/health/live`, `/api/health/ready`, docs: `/api/docs`) |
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

### Capturas

| Login | Movimientos (desktop) |
|---|---|
| ![Pantalla de inicio de sesión](docs/screenshots/login.png) | ![Tabla de movimientos](docs/screenshots/transactions.png) |

| Importación CSV (progreso en vivo) | Movimientos (móvil 360 px) |
|---|---|
| ![Asistente de importación CSV](docs/screenshots/imports.png) | ![Tarjetas de movimientos a 360 px](docs/screenshots/transactions-mobile.png) |

#### Informes (gasto por categoría + flujo de caja mensual)

![Informes financieros](docs/screenshots/reports.png)

### Comandos útiles

#### Makefile

| Comando | Descripción |
|---|---|
| `make up` | Levantar el entorno de desarrollo (`docker compose up --build -d`) |
| `make down` | Parar y limpiar contenedores y volúmenes de desarrollo |
| `make logs` | Seguir los logs de todos los servicios en tiempo real |
| `make migrate` | Ejecutar migraciones Alembic (`alembic upgrade head`) |
| `make revision msg="mensaje"` | Generar una nueva migración Alembic (`--autogenerate`) |
| `make seed` | Poblar la base de datos con datos de demostración |
| `make test` | Ejecutar tests backend con cobertura |
| `make test-frontend` | Ejecutar tests frontend (Vitest) |
| `make test-e2e` | Ejecutar tests E2E (Playwright) _(ver nota abajo: CI usa `docker-compose.e2e.yml` standalone)_ |
| `make lint` | Ejecutar linters y typecheck (`ruff`, `mypy`, `eslint`) |
| `make format` | Formatear código backend y frontend (`ruff format`, `prettier`) |
| `make prod-up` | Levantar la pila de producción (`docker-compose.prod.yml`) |
| `make prod-down` | Apagar y limpiar la pila de producción |
| `make prod-logs` | Seguir los logs de la pila de producción |
| `make smoke-prod` | Ejecutar el smoke test de producción (nginx + CSP + `critical-flow.spec.ts`) con secretos efímeros |

> **Nota sobre `make test-e2e`:** el target del Makefile combina `docker-compose.yml` y `docker-compose.e2e.yml` esperando un servicio `e2e`. El arranque que valida el CI usa `docker-compose.e2e.yml` en solitario y ejecuta Playwright desde `e2e/` (ver sección [Pila E2E](#pila-e2e-playwright--docker-composee2eyml)).

#### Comandos directos frecuentes

```bash
# Backend (desde backend/)
uv run ruff check . && uv run ruff format --check . && uv run mypy .
uv run pytest -n auto --cov=finance --cov-report=term-missing --cov-branch
uv run python -m finance.export_openapi          # Exportar backend/openapi.json
uv run python -m finance.export_realtime_schema  # Exportar backend/realtime.schema.json

# Frontend (desde backend/frontend/)
npm run lint && npm run format:check && npm run typecheck
npm run test:coverage
npm run build:analyze                     # Generar reporte rollup-plugin-visualizer en dist/stats.html
npm run generate:types                    # Regenerar src/api/types.ts desde ../openapi.json
npm run generate:realtime-types           # Regenerar src/realtime/types.ts desde ../realtime.schema.json

# E2E (desde e2e/)
npm test
npm run test:smoke
npm run report

# Producción (desde la raíz)
make smoke-prod                                                                   # Misma validación que CI (nginx + CSP)
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --wait
docker compose -f docker-compose.prod.yml --env-file .env.production stop worker backend
docker compose -f docker-compose.prod.yml --env-file .env.production down -v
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
# 1. Levantar la pila E2E (exactamente como valida el CI)
docker compose -f docker-compose.e2e.yml up -d --build --wait

# 2. Instalar dependencias y navegador Chromium (primera vez)
cd e2e
npm ci
npx playwright install --with-deps chromium

# 3. Ejecutar toda la suite o solo @smoke
npm test
npm run test:smoke

# 4. Abrir reporte HTML (en CI se activan 2 reintentos automáticos)
npm run report

# 5. Apagar y limpiar contenedores/volúmenes E2E
cd ..
docker compose -f docker-compose.e2e.yml down -v
```

Specs incluidos en `e2e/tests/` (6 archivos, **8 tests**):
- `smoke.spec.ts` (`@smoke`, 3 tests): login visible, `/api/health` ok y `/api/ws` sin sesión rechazado.
- `critical-flow.spec.ts` (1 test): login por email, crear cuenta, añadir y categorizar gasto, crear presupuesto, comprobar progreso y verificar cero violaciones de CSP (`e2e/fixtures/csp.ts`).
- `import.spec.ts` (1 test): importar fixture CSV, seguir progreso hasta el 100 %, verificar movimientos y reimportar con 0 insertados.
- `realtime.spec.ts` (1 test): sincronización en tiempo real entre dos pestañas abiertas.
- `responsive.spec.ts` (1 test): tarjetas de movimientos en móvil e informes legibles sin overflow horizontal.
- `accessibility.spec.ts` (1 test): cero violaciones WCAG 2.0/2.1 A/AA en login, movimientos, importaciones e informes.

### Pirámide de pruebas (4 capas)

| Capa | Qué valida | Herramientas | Conteo actual | Cobertura objetivo |
|---|---|---|---|---|
| **Unit + Integración (backend)** | Lógica pura sin I/O (validaciones, cálculos, reglas, serialización) y rutas API reales contra PostgreSQL 16, Redis 7, worker `arq`, SMTP y WebSocket con migraciones Alembic y SAVEPOINT rollback | `pytest`, `pytest-asyncio`, `pytest-xdist`, `hypothesis`, `polyfactory`, `testcontainers`, `httpx.AsyncClient` | **336 tests** (incl. **21 snapshots**), **87.38 %** cobertura | ≥ 80 % líneas/ramas (`fail_under = 80`) |
| **Frontend (unit + componentes)** | Cliente API, `money.ts`, hooks de Query, handlers de realtime y páginas por feature | `Vitest`, `React Testing Library`, `MSW` | **240 tests** en **16 archivos** | Umbrales en `vitest.config.ts`: `79 / 70 / 76 / 80` (stmt/branch/fn/line) |
| **Contrato / API / Realtime** | Esquema OpenAPI (`backend/openapi.json`), esquema JSON del WebSocket (`backend/realtime.schema.json`), snapshots de endpoints, cookies y mensajes WS | `export_openapi`, `export_realtime_schema`, `syrupy`, `test_openapi_schema.py`, `test_realtime_schema.py`, `test_endpoint_snapshots.py`, `test_auth_cookie_contract_snapshots.py`, `test_websocket_contract_snapshots.py` | Incluidos en los **336 tests** backend | 100 % compatibilidad sin deriva |
| **E2E** | Flujos críticos en navegador real: login magic-link, CRUD, importación CSV, tiempo real, responsive, accesibilidad y CSP | `Playwright`, `docker-compose.e2e.yml`, `docker-compose.prod-smoke.override.yml` | **8 tests** en **6 specs** | Rutas principales + smoke prod |

> **Nota**: La cobertura combinada (unit + integración) del backend se exige en **80 % líneas y ramas** (`fail_under = 80` en `backend/pyproject.toml`; último run CI: **87.38 %**). El reporte HTML se genera en `backend/htmlcov/index.html`.

### CI y protección de `main`

El workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) corre en cada `push` y `pull_request` hacia `main` con `permissions: contents: read`, `concurrency` (`cancel-in-progress: true`) y `timeout-minutes` por job:

| Check | Job | Requerido en `main` | Qué valida |
|---|---|---|---|
| `Lint & Typecheck` | `lint` | Sí | `ruff check`, `ruff format --check`, `mypy`, `npm run lint`, `npm run format:check`, `npm run typecheck` |
| `Backend tests` | `backend-test` | Sí | `pytest -n auto` con cobertura sobre servicios Postgres 16 y Redis 7 (**336 tests / 21 snapshots**) |
| `Frontend tests & build` | `frontend-test` | Sí | `vitest` con cobertura (**240 tests**), `npm run build` y deriva de tipos OpenAPI (`generate:types`) y realtime (`generate:realtime-types`) |
| `Security audit` | `audit` | Sí | `pip-audit` sobre `uv export` y `npm audit --audit-level=high` |
| `E2E tests (Playwright)` | `e2e` | Sí | `docker compose -f docker-compose.e2e.yml up -d --build --wait`, suite Playwright (**8 tests**), artefactos solo si falla y `down -v` siempre |
| `Build production images` | `build-prod-images` | No | Valida `docker-compose.prod.yml`, construye imágenes `.prod` (caché BuildKit `type=gha`), reporta tamaños, verifica ausencia de build tools (`uv`, `gcc`, `pip`...), usuario no root y healthchecks en ejecución |
| `Prod smoke (nginx + CSP)` | `prod-smoke` | No | Carga las imágenes `.prod`, levanta `docker-compose.prod.yml` + `docker-compose.prod-smoke.override.yml` (Mailpit) con secretos efímeros, verifica cabecera `Content-Security-Policy` y ejecuta `critical-flow.spec.ts` contra `http://localhost:8080` |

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

- **Imágenes multi-stage no root fijadas por digest**: `backend/Dockerfile.prod` (UID `10001`, sin `uv`/compiladores/`pip`, `PYTHONDONTWRITEBYTECODE=1`, incluye `alembic` para `migrate`) y `backend/frontend/Dockerfile.prod` (`nginxinc/nginx-unprivileged`, UID `101`, gzip, CSP, fallback SPA y caché `immutable` solo en `/assets/`). Ver [`docs/perf/docker-image-sizes.md`](docs/perf/docker-image-sizes.md).
- **Límites y escalado**: todos los servicios definen `stop_grace_period` y límites de CPU y memoria (`deploy.resources.limits`). `backend` y `worker` pueden escalarse por separado (`--scale worker=3`); ver [`docs/scaling.md`](docs/scaling.md).
- **Migraciones**: servicio `migrate` de una sola ejecución (`alembic upgrade head`, `restart: "no"`); `backend` y `worker` esperan a `service_completed_successfully`.
- **Volumen compartido**: `imports_data:/data/uploads` en `backend` y `worker`.
- **Secretos**: archivos en `./secrets/` montados como Docker secrets y leídos vía `*_FILE` (`postgres_password`, `database_url`, `secret_key`, `smtp_password`).
- **Apagado ordenado**: la API cierra los WebSocket con código `1001`, Redis Pub/Sub y el engine SQLAlchemy; el worker espera hasta `25s` al lote en curso ante `SIGTERM` (`stop_grace_period: 30s`) y confirma cada lote en BD.
- **Smoke test de producción**: `make smoke-prod` reproduce localmente el job `Prod smoke (nginx + CSP)` de CI usando `docker-compose.prod-smoke.override.yml` y secretos efímeros.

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

### Variables de entorno

Ver `.env.example` (desarrollo) y `.env.production.example` (producción, sin secretos). En producción los secretos se montan como Docker secrets y se leen mediante las variantes `*_FILE`.

| Variable | Obligatoria | Default | Secreto (`*_FILE`) | Descripción |
|---|---|---|---|---|
| `APP_ENV` | No | `development` | — | Entorno: `development`, `staging`, `production` o `test` |
| `LOG_LEVEL` | No | `INFO` | — | Nivel de logging estructurado (`structlog`) |
| `POSTGRES_USER` | Compose | — | — | Usuario de PostgreSQL |
| `POSTGRES_PASSWORD` | Compose (dev/prod) | — | `POSTGRES_PASSWORD_FILE` | Contraseña del contenedor PostgreSQL |
| `POSTGRES_DB` | Compose | — | — | Nombre de la base de datos |
| `DATABASE_URL` | Sí | — | `DATABASE_URL_FILE` | DSN async de PostgreSQL (`postgresql+asyncpg://...`) |
| `DB_POOL_SIZE` | No | `5` | — | Conexiones persistentes de SQLAlchemy por proceso (`2` workers + `1` arq = `15` persistentes) |
| `DB_MAX_OVERFLOW` | No | `10` | — | Conexiones temporales extra por proceso (pico `3 × (5 + 10) = 45` bajo `max_connections=100`) |
| `DB_POOL_TIMEOUT_SECONDS` | No | `30` | — | Segundos de espera antes de fallar si el pool de BD está agotado |
| `DB_POOL_RECYCLE_SECONDS` | No | `1800` | — | Segundos tras los que se recicla una conexión inactiva (`-1` desactiva el reciclado) |
| `REDIS_URL` | Sí | — | `REDIS_URL_FILE` | URL de conexión a Redis (sesiones, colas, Pub/Sub) |
| `REDIS_MAX_CONNECTIONS` | No | `20` | — | Máximo de conexiones por pool/cliente Redis |
| `REDIS_SOCKET_CONNECT_TIMEOUT_SECONDS` | No | `5` | — | Timeout (s) al abrir conexión TCP con Redis |
| `REDIS_SOCKET_TIMEOUT_SECONDS` | No | `5` | — | Timeout (s) de lectura/escritura en clientes de comandos Redis (omitido en Pub/Sub) |
| `SECRET_KEY` | Sí | — | `SECRET_KEY_FILE` | Clave secreta de la app (mínimo 32 caracteres) |
| `SMTP_HOST` | Sí | — | — | Servidor SMTP (`mailpit` en dev/e2e) |
| `SMTP_PORT` | No | `587` | — | Puerto SMTP (`1025` en Mailpit) |
| `SMTP_USER` | Sí | — | — | Usuario SMTP |
| `SMTP_PASSWORD` | Sí | — | `SMTP_PASSWORD_FILE` | Contraseña SMTP |
| `MAIL_FROM` | Sí | — | — | Dirección remitente de los magic links |
| `MAILER_BACKEND` | No | auto | — | En `APP_ENV=test`, usar `smtp` para enviar correo real (E2E/Mailpit) |
| `FRONTEND_URL` | Sí | — | — | URL pública del frontend (CORS, Origin de WS y enlace mágico) |
| `FRONTEND_PORT` | No | `8080` | — | Puerto del host publicado por Nginx en `docker-compose.prod.yml` |
| `VITE_PROXY_TARGET` | Dev/E2E | `http://localhost:3000` | — | Destino del proxy `/api` en Vite dev server |
| `API_UPSTREAM` | Prod frontend | `http://backend:3000` | — | Upstream del proxy `/api/` y `/api/ws` en Nginx |
| `UVICORN_WORKERS` | No | `2` | — | Número de workers de Uvicorn en `backend/Dockerfile.prod` |
| `FORWARDED_ALLOW_IPS` | No | `172.16.0.0/12` | — | CIDRs/IPs del proxy de confianza (`172.28.0.0/24` en prod compose) |
| `IMPORT_UPLOAD_DIR` | No* | `/data/uploads` | — | Directorio compartido entre API y worker (*definir explícitamente en env) |
| `IMPORT_MAX_FILE_SIZE_MB` | No | `5` | — | Tamaño máximo de archivo CSV permitido |
| `MAGIC_LINK_TTL_MINUTES` | No | `15` | — | Validez del token de magic link en minutos |
| `MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR` | No | `5` | — | Límite de solicitudes de magic link por email/hora |
| `MAGIC_LINK_RATE_LIMIT_PER_IP_PER_HOUR` | No | `20` | — | Límite de solicitudes de magic link por IP/hora |
| `SESSION_TTL_DAYS` | No | `30` | — | Duración deslizante de la sesión en Redis (días) |
| `OTEL_SERVICE_NAME` | No | `finance-api` | — | Nombre del servicio en OpenTelemetry (el worker usa `finance-worker` si se mantiene el default) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | No | — | — | Endpoint OTLP/HTTP (p. ej. `http://otel-collector:4318`); si falta, exporta trazas a consola |