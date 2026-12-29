# ADR 0005: Outbox en memoria tras `commit` y único commit por petición

- **Estado:** Aceptado
- **Fecha:** 2026-12-29
- **Referencias:** `backend/src/finance/core/events.py`, `backend/src/finance/db/engine.py`

## Contexto

Publicar eventos en Redis Pub/Sub o encolar trabajos `arq` antes de confirmar la transacción en PostgreSQL provoca dos fallos graves:
1. Si la transacción hace *rollback* tras el `INSERT`, los clientes WebSocket reciben movimientos inexistentes.
2. Si un worker lee una cola `arq` antes del `commit` del `ImportJob`, no encuentra la fila en base de datos.

Además, llamadas dispersas a `session.commit()` en servicios o repositorios rompen la atomicidad de operaciones compuestas.

## Decisión

1. **Outbox y callbacks en `session.info` (`core/events.py`):**
   - Los servicios añaden eventos de dominio con `enqueue_outbox_event(session, publisher, event)` (clave `session.info["outbox"]`) y efectos externos como encolado en `arq` con `enqueue_after_commit(session, callback)` (clave `session.info["after_commit_callbacks"]`).
   - Listeners globales de SQLAlchemy (`after_commit` y `after_rollback`) se registran una única vez sobre `Session`.
   - Tras `commit`, `_flush_outbox` extrae las entradas y programa su ejecución en el event loop activo.
   - Tras `rollback`, `_discard_outbox` descarta ambas colas sin publicar ni encolar nada.
2. **Único commit por petición:**
   - Ni servicios ni repositorios llaman a `session.commit()`; solo hacen `flush()` cuando necesitan IDs generados.
   - La dependencia de sesión confirma una sola vez al terminar con éxito la petición (o revierte ante excepción).

## Consecuencias

- **Positivas:**
  - Ningún evento fantasma llega al WebSocket ni se encola un import inexistente si la transacción falla.
  - Todas las operaciones de una petición HTTP comparten una única frontera transaccional.
  - Sin tablas adicionales ni procesos *relay* para el volumen actual.
- **Compromiso conocido:**
  - Al ser un outbox en memoria y publicar en Redis Pub/Sub (*fire-and-forget*), si el proceso muere justo entre `commit` y el envío del task en memoria, el aviso en tiempo real puede perderse. La API REST sigue siendo la fuente de verdad y el frontend invalida sus queries al reconectar.
