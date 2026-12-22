# ADR 0001: Reloj inyectable y límites de mes en la zona horaria del usuario

- **Estado:** Aceptado
- **Fecha:** 2026-12-22
- **Hallazgos relacionados:** H4, R4 (`docs/architecture-review.md`)

## Contexto

La aplicación mezclaba dos problemas relacionados con el tiempo:

1. Varias capas invocaban directamente `datetime.now(UTC)` o `date.today()` (`auth/service.py`, `auth/repository.py`, `accounts/repository.py`, `core/sessions.py`, `db/base.py`, `reports/repository.py`, `seed.py`), lo que impedía probar expiraciones exactas (como el TTL de 15 minutos del magic link) y acoplaba los informes a la fecha local del servidor.
2. Aunque `User.timezone` se almacena por usuario (ej. `America/Mexico_City`), `budgets/repository.py` ignoraba el parámetro `user_tz` y `reports/repository.py` agrupaba sin considerar la zona horaria del usuario. Además, `structlog.processors.TimeStamper` no fijaba `utc=True`.

## Decisión

1. **Abstracción `Clock` en `backend/src/finance/core/clock.py`:**
   - Protocolo `Clock` con `now() -> datetime` (UTC *timezone-aware*) y `today(tz: str = "UTC") -> date` (fecha local mediante `zoneinfo.ZoneInfo`).
   - Implementación por defecto `SystemClock` y dependencia FastAPI `get_clock()` para permitir sustitución en tests mediante `app.dependency_overrides[get_clock]`.
2. **Sustitución de `datetime.now()` y `date.today()`:**
   - `AuthService` y `AuthRepository` reciben `clock` y usan `self.clock.now()` (en `consume_login_token` se captura una única vez para evaluar `expires_at > now` y asignar `used_at = now`).
   - `AccountRepository`, `SessionManager`, `ReportsRepository`, `db/base.py` y `seed.py` delegan en `Clock`.
   - `structlog.processors.TimeStamper(fmt="iso", utc=True)` garantiza marcas de tiempo UTC en los logs.
3. **Agrupación y filtrado mensual en SQL con `AT TIME ZONE :tz`:**
   - `backend/src/finance/db/time.py` define `effective_local_date_expr(booked_on, created_at, user_tz)`, que usa `func.timezone(bindparam("user_tz", user_tz), created_at)` (equivalente parametrizado de `created_at AT TIME ZONE :tz` en PostgreSQL).
   - Cuando `booked_on` coincide con la fecha UTC de `created_at`, se convierte `created_at` a `user_tz` para determinar la fecha local efectiva. Cuando `booked_on` difiere (movimientos con fecha contable explícita o retroactiva), se preserva `booked_on`.
   - `budgets/repository.py` filtra los límites del mes sobre esa expresión y `reports/repository.py` agrupa en SQL por mes (`to_char(effective_date, 'YYYY-MM')`) y calcula el ancla de `cashflow` con `self.clock.today(user_tz)` cuando falta `reference_date`.

## Consecuencias

- **Positivas:**
  - Los tests de expiración de tokens y cambio de mes en zonas negativas/positivas son deterministas sin `sleep` ni monkeypatching frágil.
  - Un gasto registrado el día 31 a las 23:30 en `America/Mexico_City` (`05:30 UTC` del día 1) se contabiliza en el presupuesto y en el informe mensual del mes local.
  - La agrupación mensual de informes ocurre en PostgreSQL usando parámetros enlazados (sin riesgo de inyección SQL).
- **Compromiso conocido y evolución futura:**
  - `transactions.booked_on` sigue siendo `DATE` (sin componente horario). La heurística `booked_on == timezone('UTC', created_at)::date` cubre movimientos registrados en tiempo real sin exigir migración de esquema.
  - Si en el futuro se requiere representar explícitamente la hora real de cualquier transacción (incluidas importaciones bancarias con hora), el siguiente paso natural es añadir una columna nullable `occurred_at TIMESTAMPTZ` y preferir `COALESCE(occurred_at, ...)` en `effective_local_date_expr`.
