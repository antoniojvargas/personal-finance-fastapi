# Documentación

Índice de la documentación técnica del proyecto.

## Arquitectura y decisiones

- [architecture.md](architecture.md) — Arquitectura por capas, estructura de módulos (con diagrama Mermaid), flujos principales, manejo de errores, logging y migraciones.
- [architecture-review.md](architecture-review.md) — Revisión histórica de arquitectura y hallazgos priorizados.

### Architecture Decision Records (ADRs)

| # | Decisión | Estado |
|---|---|---|
| [0001](adr/0001-user-timezone-and-injectable-clock.md) | Reloj inyectable y límites de mes en la zona horaria del usuario | Aceptado |
| [0002](adr/0002-money-in-minor-units.md) | Dinero en unidades menores y aislamiento estricto de divisas | Aceptado |
| [0003](adr/0003-magic-link-post-verification.md) | Autenticación sin contraseñas con verificación de magic link por POST | Aceptado |
| [0004](adr/0004-redis-sessions.md) | Sesiones revocables en Redis con hash SHA-256 y TTL deslizante | Aceptado |
| [0005](adr/0005-post-commit-outbox.md) | Outbox en memoria tras `commit` y único commit por petición | Aceptado |
| [0006](adr/0006-idempotent-resumable-csv-imports.md) | Importación CSV idempotente, reanudable y con exclusión multi-worker | Aceptado |

## Operación y rendimiento

- [scaling.md](scaling.md) — Escalado independiente de API y workers (`--scale worker=3`), exclusión de importaciones concurrentes y presupuesto de conexiones PostgreSQL.
- [perf/explain-plans.md](perf/explain-plans.md) — Planes `EXPLAIN (ANALYZE, BUFFERS)` con seed ×50 e índices aplicados.
- [perf/docker-image-sizes.md](perf/docker-image-sizes.md) — Endurecimiento de imágenes Docker, digests multi-arch fijados y auditoría de tamaño.

## Capturas

- [screenshots/](screenshots/) — Capturas de login, movimientos (desktop y móvil), importación CSV e informes.
