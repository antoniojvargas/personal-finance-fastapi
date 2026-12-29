# ADR 0006: Importación CSV idempotente, reanudable y con exclusión multi-worker

- **Estado:** Aceptado
- **Fecha:** 2026-12-29
- **Referencias:** `backend/src/finance/worker/jobs.py`, `backend/src/finance/modules/imports/router.py`, `docs/scaling.md`

## Contexto

Los extractos bancarios pueden ser grandes, contener dos movimientos legítimamente idénticos en el mismo día (ej. dos cafés por el mismo importe), fallar a mitad de proceso o ejecutarse con múltiples réplicas del worker `arq` (`--scale worker=3`). Además, conservar los CSV subidos de forma indefinida acumula datos sensibles en disco.

## Decisión

1. **Hash de deduplicación con ordinal:**
   - `import_hash = SHA-256(booked_on_iso | amount_minor | normalized_description | ordinal)`.
   - El `ordinal` cuenta repeticiones de la misma tupla dentro del archivo completo (manteniendo `seen_keys` entre lotes). Así, dos cafés idénticos se importan ambos, y reimportar el mismo CSV produce `0` insertados y `2` duplicados mediante `UNIQUE (account_id, import_hash)` + `ON CONFLICT DO NOTHING`.
2. **Procesamiento reanudable por lotes de 500:**
   - Cada lote confirma en una misma transacción sus filas y el checkpoint `ImportJob.last_committed_batch`.
   - En un reintento se reconstruye `seen_keys` para los lotes previos y se continúa en `last_committed_batch + 1`.
   - Los contadores `inserted` y `duplicates` se recalculan desde PostgreSQL (`COUNT` por `import_job_id`) en lugar de acumularse en memoria.
3. **Exclusión mutua multi-worker en 3 capas:**
   - Encolado en `arq` con `_job_id=f"import:{job_id}"` para evitar doble entrada en cola Redis.
   - Advisory lock de sesión en PostgreSQL (`pg_try_advisory_lock` en conexión dedicada `AUTOCOMMIT`) que sobrevive a los `commit()` por lote y se libera automáticamente si el worker muere.
   - Restricción única `uq_transactions_account_import_hash` como salvaguarda final.
4. **Limpieza automática de archivos:**
   - El CSV subido se elimina al terminar (tanto `done` como `failed` en el intento final) y un cron horario de `arq` (`cleanup_orphan_import_files`) purga huérfanos mayores de 24 h.

## Consecuencias

- **Positivas:**
  - Los reintentos y el escalado horizontal de workers no duplican filas ni corrompen contadores.
  - Un worker concurrente omite al instante el trabajo bloqueado en lugar de procesar lotes en paralelo.
  - Los archivos temporales no quedan almacenados indefinidamente.
- **Compromiso conocido:**
  - El advisory lock de sesión requiere conexión directa o un pooler en modo *session pooling* (no *transaction pooling* en PgBouncer) y consume 1 conexión adicional por importación en vuelo.
  - El volumen `imports_data` es local al host; despliegues multi-host requieren almacenamiento compartido (NFS/EFS o S3).
