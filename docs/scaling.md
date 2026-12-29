# Escalado independiente de API y workers

[`docker-compose.prod.yml`](../docker-compose.prod.yml) no define `container_name` ni puertos fijos en `backend` ni en `worker`, por lo que ambos servicios se pueden escalar de forma independiente.

## Escalar en un solo host (Docker Compose)

```bash
# Escalar solo los workers de arq (p. ej. 3 réplicas)
docker compose -f docker-compose.prod.yml up -d --no-build --scale worker=3

# Escalar solo la API (p. ej. 2 réplicas de backend)
docker compose -f docker-compose.prod.yml up -d --no-build --scale backend=2

# Escalar ambos a la vez
docker compose -f docker-compose.prod.yml up -d --no-build --scale backend=2 --scale worker=3
```

> [!IMPORTANT]
> **Balanceo en nginx tras escalar `backend`:** en [`backend/frontend/nginx/default.conf.template`](../backend/frontend/nginx/default.conf.template), `proxy_pass ${API_UPSTREAM}` resuelve el nombre DNS `backend` al arrancar nginx. Después de cambiar `--scale backend=N`, recarga o reinicia `frontend` para que descubra las nuevas IPs:
>
> ```bash
> docker compose -f docker-compose.prod.yml restart frontend
> ```

## Por qué las importaciones CSV no se procesan dos veces

Con múltiples réplicas de `worker` escuchando la cola `finance`, la exclusión mutua e idempotencia se garantizan en tres capas:

1. **Deduplicación en la cola `arq`/Redis (`_job_id`)**:
   - [`create_import`](../backend/src/finance/modules/imports/router.py) encola cada tarea con `_job_id=f"import:{job_id}"` y `_queue_name="finance"`.
   - `arq` impide encolar dos veces el mismo `job_id` mientras siga pendiente, en ejecución o dentro de `keep_result` (24 h), y entrega cada trabajo a un único worker de forma atómica.
2. **Advisory lock de sesión en PostgreSQL (`_acquire_import_job_lock`)**:
   - Antes de leer el CSV o abrir lotes, [`_run_process_csv_import`](../backend/src/finance/worker/jobs.py) adquiere `pg_try_advisory_lock(import_job_lock_key(job_id))` sobre una conexión dedicada en `AUTOCOMMIT`.
   - A diferencia de `SELECT ... FOR UPDATE` (que se libera en el primer `commit()` por lote), el advisory lock permanece activo durante **todos** los lotes y se libera automáticamente si el proceso del worker muere o pierde conexión TCP (permitiendo el reintento en otro worker).
   - Si una segunda réplica intenta procesar el mismo `job_id` mientras la primera sigue viva (incluso con `status = running`), recibe `False` de inmediato y retorna `{"status": "skipped", "reason": "Job is already locked by another worker"}` sin tocar el CSV ni los contadores.
   - Una vez adquirido el lock, `_init_job` bloquea la fila con `SELECT ... FOR UPDATE`, omite trabajos en estado `done`/`failed` y reanuda trabajos `running` desde `last_committed_batch + 1`.
3. **Restricción única e idempotencia en PostgreSQL**:
   - Los lotes se insertan con `ON CONFLICT (account_id, import_hash) DO NOTHING` (`uq_transactions_account_import_hash`).
   - Cada lote confirma su checkpoint (`last_committed_batch`) en la misma transacción que las filas insertadas y recalcula `inserted`/`duplicates` desde PostgreSQL al finalizar.

## Verificación automatizada

La garantía se comprueba en [`backend/tests/test_import_concurrency.py`](../backend/tests/test_import_concurrency.py):

- `test_import_job_lock_key_is_deterministic_signed_int64`: valida determinismo y rango `int64` del hash de advisory lock.
- `test_concurrent_worker_skips_when_advisory_lock_held`: confirma que un segundo worker omite el trabajo si el lock está ocupado.
- `test_create_import_enqueues_with_deterministic_arq_job_id`: verifica `_job_id="import:<uuid>"` al encolar en `arq`.
- `test_two_workers_racing_after_batch_0_commit_process_job_once`: pausa al worker A justo tras confirmar el lote 0 (cuando `FOR UPDATE` ya se liberó), lanza al worker B sobre el mismo `job_id` y confirma que B devuelve `skipped`, cada lote (`0, 500, 1000`) se procesa exactamente una vez y hay 1200 filas únicas.

## Límites y consideraciones al escalar

- **Presupuesto de conexiones a PostgreSQL**:
  - Cada proceso usa `DB_POOL_SIZE=5` y `DB_MAX_OVERFLOW=10` (máx. 15 conexiones).
  - Un worker procesando un import usa 1 conexión para el advisory lock + 1 conexión para la sesión de lotes.
  - Con `backend` (`UVICORN_WORKERS=2` → 30 máx.) y `worker=3` (45 máx.), el pico es **75 conexiones** (< `max_connections=100` por defecto de PostgreSQL).
  - Si se añade un pooler externo como PgBouncer, debe usarse en modo **session pooling** (el modo transaction pooling no soporta advisory locks de sesión).
- **Almacenamiento compartido (`imports_data`)**:
  - En un solo host, el volumen local `imports_data` es compartido por `backend` y todas las réplicas de `worker`.
  - En despliegues multi-host, hay que sustituirlo por almacenamiento compartido (NFS/EFS o almacenamiento de objetos tipo S3).
- **Latido de workers (`worker:heartbeat`)**:
  - Todas las réplicas actualizan la misma clave `worker:heartbeat` en Redis. Al reducir réplicas (p. ej. de 3 a 2), la réplica que se apaga borra la clave en `shutdown_worker`; `/api/health/ready` puede reportar brevemente el worker como no disponible hasta el siguiente pulso (`WORKER_HEARTBEAT_INTERVAL_SECONDS`) de una réplica activa.
- **CPU y memoria**:
  - Cada réplica de `backend` y `worker` tiene `cpus: "1.0"` y `memory: 512m` en `docker-compose.prod.yml`; ajusta el número de réplicas acorde a los recursos del host.
