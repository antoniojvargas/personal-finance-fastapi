# ADR 0002: Dinero en unidades menores y aislamiento estricto de divisas

- **Estado:** Aceptado
- **Fecha:** 2026-12-29
- **Referencias:** `backend/src/finance/core/money.py`, `shared/money-cases.json`, `backend/frontend/src/lib/money.ts`

## Contexto

Los importes financieros representados con `float` introducen errores de redondeo binario en sumas, saldos, presupuestos e informes. Además, sumar importes de distintas divisas sin tipo de cambio produce totales sin sentido contable.

## Decisión

1. **Enteros con signo en unidades menores:**
   - Todos los importes (`amount_minor`, `opening_balance_minor`, `limit_minor`) se almacenan y transportan como enteros (`int`): positivo = ingreso, negativo = gasto.
   - La divisa se guarda aparte como código ISO 4217 de 3 letras en mayúsculas en `Account`.
2. **Objeto de valor inmutable `Money(amount_minor, currency)` (`core/money.py`):**
   - Valida que `amount_minor` sea `int` y `currency` un ISO de 3 letras.
   - Mantiene la tabla explícita de decimales: `0` (`JPY`, `KRW`, `VND`, `CLP`, `PYG`), `2` por defecto (`EUR`, `USD`, `GBP`, `MXN`, etc.) y `3` (`KWD`, `BHD`, `OMR`, `JOD`, `TND`, `LYD`).
   - Prohíbe mezclar divisas: `Money.__add__` y `Money.__sub__` lanzan `ValueError` si las divisas difieren.
3. **Paridad backend/frontend:**
   - Los 40 casos compartidos en `shared/money-cases.json` son consumidos tanto por los tests de `money.py` como por los de `money.ts`.
4. **Aislamiento en informes y transferencias:**
   - Los informes agrupan por `(categoría/mes, currency)` y nunca agregan entre divisas.
   - Las transferencias se almacenan como pares de movimientos enlazados (`transfer_id`), cada uno en la divisa y unidades menores de su propia cuenta (sin conversión FX implícita).

## Consecuencias

- **Positivas:**
  - Aritmética exacta sin errores de punto flotante.
  - Comportamiento idéntico entre API y SPA al parsear y formatear monedas de 0, 2 y 3 decimales.
  - Imposibilidad accidental de sumar euros con dólares o yenes.
- **Compromiso conocido:**
  - No existe conversión FX automática; un usuario con cuentas en varias divisas ve series y tablas separadas por moneda.
