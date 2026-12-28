# EXPLAIN (ANALYZE, BUFFERS) — seed ×50 (PostgreSQL 16)

Planes capturados en un contenedor `postgres:16` limpio con `alembic upgrade head`, `seed_database()` y las transacciones multiplicadas ×50 (**6,700 filas**, 3 cuentas, 20 categorías, 72 presupuestos, 5 % sin categorizar) seguidos de `ANALYZE`.

## Resumen de resultados

| Consulta (`limit 50`) | Antes | Después | Índice añadido |
| --- | --- | --- | --- |
| Movimientos general (sin filtros) | `Incremental Sort` + `Index Scan Backward` (`ix_transactions_booked_on`), 45 buffers, `0.046 ms` | `Index Scan` (sin Sort), 38 buffers, `0.021 ms` | `ix_transactions_user_booked_id_desc (user_id, booked_on DESC, id DESC)` |
| Movimientos por `account_id` selectiva (`USD Account`, 200 filas) | `Incremental Sort` + 2,026 filas filtradas, **1,441 buffers**, `0.188 ms` | `Index Scan` (sin Sort, 0 filtradas), **53 buffers (27× menos)**, **`0.026 ms`** | `ix_transactions_account_booked_id_desc (account_id, booked_on DESC, id DESC)` |
| Movimientos por `category_id` + rango de fechas | `Incremental Sort` + 189 filas filtradas, 170 buffers, `0.043 ms` | `Index Scan` (sin Sort, 0 filtradas), **29 buffers (5.9× menos)**, `0.023 ms` | `ix_transactions_user_category_booked_id_desc (user_id, category_id, booked_on DESC, id DESC)` |
| Movimientos sin categorizar (`category_id IS NULL`) | `Incremental Sort` + 2,265 filas filtradas, **1,608 buffers**, `0.247 ms` | `Index Scan` (sin Sort, 0 filtradas), **4 buffers (402× menos)**, **`0.015 ms`** | `ix_transactions_user_uncategorized_booked_id_desc (user_id, booked_on DESC, id DESC) WHERE category_id IS NULL` |
| Búsqueda `q=netflix #45` (`ILIKE`, 6 filas) | `Seq Scan` (6,694 filas descartadas), 132 buffers, **`1.787 ms`** | `Bitmap Index Scan` + `Bitmap Heap Scan`, **20 buffers (6.6× menos)**, **`0.035 ms`** | `ix_transactions_description_trgm GIN (description gin_trgm_ops)` *(extensión `pg_trgm`)* |
| Búsqueda `q=mercadona` (`ILIKE`, 0 filas) | `Seq Scan` (6,700 filas descartadas), 132 buffers, **`1.842 ms`** | `Bitmap Index Scan`, **15 buffers (8.8× menos)**, **`0.022 ms`** | `ix_transactions_description_trgm GIN (description gin_trgm_ops)` *(extensión `pg_trgm`)* |
| Búsqueda `q=netflix` (`ILIKE`, común, ~300 filas) | `Incremental Sort` + `ix_transactions_booked_on`, 711 buffers, `0.385 ms` | Mismo plan (PG estima encontrar 51 filas rápido recorriendo por fecha) | — |
| Presupuestos mensual (`AT TIME ZONE`) | `Seq Scan on transactions`, 132 buffers, `0.551 ms` | Sin cambio (`Seq Scan`) | Ninguno (ver nota) |
| Informes `spending` (90 días, `EUR`) | `Seq Scan on transactions`, 132 buffers, `0.628 ms` | Sin cambio (`Seq Scan`) | Ninguno (ver nota) |
| Informes `cashflow` (12 meses, `EUR`) | `Seq Scan on transactions`, 132 buffers, `2.240 ms` | Sin cambio (`Seq Scan`) | Ninguno (ver nota) |
| Cuentas con saldo (`GET /api/accounts`) | `Hash Right Join` + `HashAggregate` sobre 6,700 filas anchas (`width=87`), 133 buffers, `1.135 ms` | `Hash Left Join` con subconsulta agregada (`width=20` → 3 filas), 133 buffers, **`0.583 ms` (1.95× más rápido)** | Ninguno (reescritura de consulta) |

> **Nota sobre presupuestos e informes (`AT TIME ZONE`):** No se añadieron índices específicos para `budgets` ni `reports` porque las consultas filtran sobre `CASE WHEN booked_on = timezone('UTC', created_at)::date THEN timezone(:tz, created_at)::date ELSE booked_on END`. Al depender de un parámetro `:tz` en tiempo de ejecución y ser `timezone(text, timestamptz)` una función `STABLE` (no `IMMUTABLE`), PostgreSQL no puede indexar la expresión ni usar un btree sobre `booked_on` para evitar el `Seq Scan`.

> **Nota sobre la extensión `pg_trgm`:** `CREATE EXTENSION IF NOT EXISTS pg_trgm` habilita la extensión estándar integrada en PostgreSQL (sin dependencias externas de Python/Node). El `downgrade()` de la migración elimina los índices pero conserva la extensión para no romper otros objetos que pudieran depender de ella.

---

## Planes completos — ANTES

### Movimientos — listado general (sin filtros, limit 50)

```text
Limit  (cost=1.28..5.85 rows=51 width=296) (actual time=0.030..0.041 rows=51 loops=1)
  Buffers: shared hit=45
  ->  Incremental Sort  (cost=1.28..601.76 rows=6700 width=296) (actual time=0.030..0.038 rows=51 loops=1)
        Sort Key: booked_on DESC, id DESC
        Presorted Key: booked_on
        Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 33kB  Peak Memory: 33kB
        Buffers: shared hit=45
        ->  Index Scan Backward using ix_transactions_booked_on on transactions  (cost=0.28..383.34 rows=6700 width=296) (actual time=0.003..0.013 rows=53 loops=1)
              Filter: (user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid)
              Buffers: shared hit=36
Planning:
  Buffers: shared hit=36 read=1
Planning Time: 0.060 ms
Execution Time: 0.046 ms
```

### Movimientos — filtro por `account_id` selectiva (`USD Account`, 200 filas, limit 50)

```text
Limit  (cost=2.69..106.02 rows=51 width=296) (actual time=0.129..0.184 rows=51 loops=1)
  Buffers: shared hit=1441
  ->  Incremental Sort  (cost=2.69..407.94 rows=200 width=296) (actual time=0.129..0.182 rows=51 loops=1)
        Sort Key: booked_on DESC, id DESC
        Presorted Key: booked_on
        Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 33kB  Peak Memory: 33kB
        Buffers: shared hit=1441
        ->  Index Scan Backward using ix_transactions_booked_on on transactions  (cost=0.28..400.09 rows=200 width=296) (actual time=0.018..0.176 rows=52 loops=1)
              Filter: ((user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid) AND (account_id = '01a2bd38-bcbb-748c-aa4d-be96ef5b7b67'::uuid))
              Rows Removed by Filter: 2026
              Buffers: shared hit=1441
Planning Time: 0.028 ms
Execution Time: 0.188 ms
```

### Movimientos — búsqueda `q=mercadona` (ILIKE, 0 filas)

```text
Limit  (cost=232.51..232.51 rows=1 width=296) (actual time=1.839..1.839 rows=0 loops=1)
  Buffers: shared hit=132
  ->  Sort  (cost=232.51..232.51 rows=1 width=296) (actual time=1.839..1.839 rows=0 loops=1)
        Sort Key: booked_on DESC, id DESC
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=132
        ->  Seq Scan on transactions  (cost=0.00..232.50 rows=1 width=296) (actual time=1.837..1.837 rows=0 loops=1)
              Filter: (((description)::text ~~* '%mercadona%'::text) AND (user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid))
              Rows Removed by Filter: 6700
              Buffers: shared hit=132
Planning:
  Buffers: shared hit=43
Planning Time: 0.111 ms
Execution Time: 1.842 ms
```

### Movimientos — búsqueda `q=netflix #45` (ILIKE, 6 filas)

```text
Limit  (cost=232.58..232.59 rows=6 width=296) (actual time=1.783..1.784 rows=6 loops=1)
  Buffers: shared hit=132
  ->  Sort  (cost=232.58..232.59 rows=6 width=296) (actual time=1.783..1.783 rows=6 loops=1)
        Sort Key: booked_on DESC, id DESC
        Sort Method: quicksort  Memory: 26kB
        Buffers: shared hit=132
        ->  Seq Scan on transactions  (cost=0.00..232.50 rows=6 width=296) (actual time=1.610..1.781 rows=6 loops=1)
              Filter: (((description)::text ~~* '%netflix #45%'::text) AND (user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid))
              Rows Removed by Filter: 6694
              Buffers: shared hit=132
Planning Time: 0.066 ms
Execution Time: 1.787 ms
```

### Movimientos — filtro `category_id` + rango de fechas (limit 50)

```text
Limit  (cost=1.94..80.86 rows=51 width=296) (actual time=0.025..0.039 rows=51 loops=1)
  Buffers: shared hit=170
  ->  Incremental Sort  (cost=1.94..141.20 rows=90 width=296) (actual time=0.025..0.037 rows=51 loops=1)
        Sort Key: booked_on DESC, id DESC
        Presorted Key: booked_on
        Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 33kB  Peak Memory: 33kB
        Buffers: shared hit=170
        ->  Index Scan Backward using ix_transactions_booked_on on transactions  (cost=0.28..137.40 rows=90 width=296) (actual time=0.002..0.027 rows=53 loops=1)
              Index Cond: ((booked_on >= '2026-09-02'::date) AND (booked_on <= '2026-12-28'::date))
              Filter: ((user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (category_id = '01a2bd38-4dfd-74bc-869c-04c18e1040b9'::uuid))
              Rows Removed by Filter: 189
              Buffers: shared hit=170
Planning:
  Buffers: shared hit=14
Planning Time: 0.045 ms
Execution Time: 0.043 ms
```

### Movimientos — sin categorizar (`category_id IS NULL`, limit 50)

```text
Limit  (cost=2.10..76.57 rows=51 width=296) (actual time=0.201..0.242 rows=51 loops=1)
  Buffers: shared hit=1608
  ->  Incremental Sort  (cost=2.10..393.44 rows=268 width=296) (actual time=0.201..0.241 rows=51 loops=1)
        Sort Key: booked_on DESC, id DESC
        Presorted Key: booked_on
        Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 31kB  Peak Memory: 31kB
        Buffers: shared hit=1608
        ->  Index Scan Backward using ix_transactions_booked_on on transactions  (cost=0.28..383.34 rows=268 width=296) (actual time=0.106..0.229 rows=52 loops=1)
              Filter: ((category_id IS NULL) AND (user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid))
              Rows Removed by Filter: 2265
              Buffers: shared hit=1608
Planning Time: 0.028 ms
Execution Time: 0.247 ms
```

### Presupuestos — gasto mensual por categoría (`AT TIME ZONE`)

```text
GroupAggregate  (cost=421.20..421.82 rows=25 width=68) (actual time=0.533..0.536 rows=12 loops=1)
  Group Key: budgets.id, categories.name
  Buffers: shared hit=137
  ->  Sort  (cost=421.20..421.26 rows=25 width=64) (actual time=0.531..0.532 rows=12 loops=1)
        Sort Key: budgets.id, categories.name
        Sort Method: quicksort  Memory: 26kB
        Buffers: shared hit=137
        ->  Hash Join  (cost=3.68..420.62 rows=25 width=64) (actual time=0.521..0.524 rows=12 loops=1)
              Hash Cond: (budgets.category_id = categories.id)
              Buffers: shared hit=134
              ->  Hash Right Join  (cost=2.23..419.09 rows=25 width=56) (actual time=0.515..0.517 rows=12 loops=1)
                    Hash Cond: (transactions.category_id = budgets.category_id)
                    Buffers: shared hit=133
                    ->  Seq Scan on transactions  (cost=0.00..416.75 rows=34 width=36) (actual time=0.507..0.507 rows=0 loops=1)
                          Filter: ((user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (CASE WHEN (booked_on = (timezone('UTC'::text, created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE booked_on END >= '2026-12-01'::date) AND (CASE WHEN (booked_on = (timezone('UTC'::text, created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE booked_on END < '2027-01-01'::date))
                          Rows Removed by Filter: 6700
                          Buffers: shared hit=132
                    ->  Hash  (cost=2.08..2.08 rows=12 width=68) (actual time=0.006..0.006 rows=12 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 10kB
                          Buffers: shared hit=1
                          ->  Seq Scan on budgets  (cost=0.00..2.08 rows=12 width=68) (actual time=0.002..0.004 rows=12 loops=1)
                                Filter: ((user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (month = '2026-12-01'::date))
                                Rows Removed by Filter: 60
                                Buffers: shared hit=1
              ->  Hash  (cost=1.20..1.20 rows=20 width=24) (actual time=0.004..0.004 rows=20 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 10kB
                    Buffers: shared hit=1
                    ->  Seq Scan on categories  (cost=0.00..1.20 rows=20 width=24) (actual time=0.001..0.002 rows=20 loops=1)
                          Buffers: shared hit=1
Planning:
  Buffers: shared hit=199 read=1
Planning Time: 0.210 ms
Execution Time: 0.551 ms
```

### Informes — `spending` por categoría (90 días, `EUR`)

```text
Sort  (cost=437.93..437.97 rows=18 width=52) (actual time=0.619..0.619 rows=12 loops=1)
  Sort Key: (COALESCE(sum((- transactions.amount_minor)), '0'::bigint)) DESC
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=134
  ->  GroupAggregate  (cost=437.15..437.55 rows=18 width=52) (actual time=0.594..0.617 rows=12 loops=1)
        Group Key: (COALESCE(categories.name, 'Uncategorized'::character varying))
        Buffers: shared hit=134
        ->  Sort  (cost=437.15..437.19 rows=18 width=56) (actual time=0.591..0.598 rows=372 loops=1)
              Sort Key: (COALESCE(categories.name, 'Uncategorized'::character varying))
              Sort Method: quicksort  Memory: 47kB
              Buffers: shared hit=134
              ->  Hash Left Join  (cost=1.45..436.77 rows=18 width=56) (actual time=0.013..0.551 rows=372 loops=1)
                    Hash Cond: (transactions.category_id = categories.id)
                    Buffers: shared hit=134
                    ->  Nested Loop  (cost=0.00..435.26 rows=18 width=40) (actual time=0.008..0.521 rows=372 loops=1)
                          Join Filter: (transactions.account_id = accounts.id)
                          Buffers: shared hit=133
                          ->  Seq Scan on transactions  (cost=0.00..433.50 rows=27 width=52) (actual time=0.007..0.490 rows=372 loops=1)
                                Filter: ((amount_minor < 0) AND (user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (CASE WHEN (booked_on = (timezone('UTC'::text, created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE booked_on END >= '2026-09-02'::date) AND (CASE WHEN (booked_on = (timezone('UTC'::text, created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE booked_on END <= '2026-12-28'::date))
                                Rows Removed by Filter: 6328
                                Buffers: shared hit=132
                          ->  Materialize  (cost=0.00..1.05 rows=2 width=20) (actual time=0.000..0.000 rows=1 loops=372)
                                Buffers: shared hit=1
                                ->  Seq Scan on accounts  (cost=0.00..1.04 rows=2 width=20) (actual time=0.001..0.001 rows=1 loops=1)
                                      Filter: ((currency)::text = 'EUR'::text)
                                      Buffers: shared hit=1
                    ->  Hash  (cost=1.20..1.20 rows=20 width=24) (actual time=0.003..0.003 rows=20 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 10kB
                          Buffers: shared hit=1
                          ->  Seq Scan on categories  (cost=0.00..1.20 rows=20 width=24) (actual time=0.001..0.001 rows=20 loops=1)
                                Buffers: shared hit=1
Planning:
  Buffers: shared hit=82
Planning Time: 0.119 ms
Execution Time: 0.628 ms
```

### Informes — `cashflow` 12 meses (`EUR`)

```text
HashAggregate  (cost=379.84..420.79 rows=1489 width=52) (actual time=2.227..2.232 rows=12 loops=1)
  Group Key: to_char((CASE WHEN (transactions.booked_on = (timezone('UTC'::text, transactions.created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE transactions.booked_on END)::timestamp with time zone, 'YYYY-MM'::text)
  Batches: 1  Memory Usage: 73kB
  Buffers: shared hit=133
  ->  Hash Join  (cost=1.06..357.51 rows=1489 width=40) (actual time=0.040..1.794 rows=5180 loops=1)
        Hash Cond: (transactions.account_id = accounts.id)
        Buffers: shared hit=133
        ->  Seq Scan on transactions  (cost=0.00..316.25 rows=2233 width=32) (actual time=0.001..0.602 rows=5330 loops=1)
              Filter: ((user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (CASE WHEN (booked_on = (timezone('UTC'::text, created_at))::date) THEN (timezone('Europe/Madrid'::text, created_at))::date ELSE booked_on END >= '2025-12-01'::date))
              Rows Removed by Filter: 1370
              Buffers: shared hit=132
        ->  Hash  (cost=1.04..1.04 rows=2 width=20) (actual time=0.001..0.001 rows=2 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 9kB
              Buffers: shared hit=1
              ->  Seq Scan on accounts  (cost=0.00..1.04 rows=2 width=20) (actual time=0.001..0.001 rows=2 loops=1)
                    Filter: ((currency)::text = 'EUR'::text)
                    Rows Removed by Filter: 1
                    Buffers: shared hit=1
Planning:
  Buffers: shared hit=4
Planning Time: 0.047 ms
Execution Time: 2.240 ms
```

---

## Planes completos — DESPUÉS

### Movimientos — listado general (sin filtros, limit 50)

```text
Limit  (cost=0.28..5.03 rows=51 width=296) (actual time=0.008..0.016 rows=51 loops=1)
  Buffers: shared hit=36 read=2
  ->  Index Scan using ix_transactions_user_booked_id_desc on transactions  (cost=0.28..624.47 rows=6700 width=296) (actual time=0.008..0.015 rows=51 loops=1)
        Index Cond: (user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid)
        Buffers: shared hit=36 read=2
Planning:
  Buffers: shared hit=55
Planning Time: 0.049 ms
Execution Time: 0.021 ms
```

### Movimientos — filtro por `account_id` selectiva (`USD Account`, 200 filas, limit 50)

```text
Limit  (cost=0.28..72.01 rows=51 width=296) (actual time=0.007..0.023 rows=51 loops=1)
  Buffers: shared hit=51 read=2
  ->  Index Scan using ix_transactions_account_booked_id_desc on transactions  (cost=0.28..281.55 rows=200 width=296) (actual time=0.007..0.021 rows=51 loops=1)
        Index Cond: (account_id = '01a2bd38-bcbb-748c-aa4d-be96ef5b7b67'::uuid)
        Filter: (user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid)
        Buffers: shared hit=51 read=2
Planning Time: 0.027 ms
Execution Time: 0.026 ms
```

### Movimientos — búsqueda `q=mercadona` (ILIKE, 0 filas)

```text
Limit  (cost=68.82..68.83 rows=1 width=296) (actual time=0.010..0.010 rows=0 loops=1)
  Buffers: shared hit=15
  ->  Sort  (cost=68.82..68.83 rows=1 width=296) (actual time=0.009..0.009 rows=0 loops=1)
        Sort Key: booked_on DESC, id DESC
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=15
        ->  Bitmap Heap Scan on transactions  (cost=64.80..68.81 rows=1 width=296) (actual time=0.007..0.007 rows=0 loops=1)
              Recheck Cond: ((description)::text ~~* '%mercadona%'::text)
              Filter: (user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid)
              Buffers: shared hit=15
              ->  Bitmap Index Scan on ix_transactions_description_trgm  (cost=0.00..64.80 rows=1 width=0) (actual time=0.007..0.007 rows=0 loops=1)
                    Index Cond: ((description)::text ~~* '%mercadona%'::text)
                    Buffers: shared hit=15
Planning:
  Buffers: shared hit=153 read=2
Planning Time: 0.177 ms
Execution Time: 0.022 ms
```

### Movimientos — búsqueda `q=netflix #45` (ILIKE, 6 filas)

```text
Limit  (cost=93.82..93.84 rows=6 width=296) (actual time=0.026..0.027 rows=6 loops=1)
  Buffers: shared hit=20
  ->  Sort  (cost=93.82..93.84 rows=6 width=296) (actual time=0.026..0.026 rows=6 loops=1)
        Sort Key: booked_on DESC, id DESC
        Sort Method: quicksort  Memory: 26kB
        Buffers: shared hit=20
        ->  Bitmap Heap Scan on transactions  (cost=73.49..93.75 rows=6 width=296) (actual time=0.021..0.024 rows=6 loops=1)
              Recheck Cond: ((description)::text ~~* '%netflix #45%'::text)
              Filter: (user_id = '01a2bd38-bcb8-7487-806f-8a0c6e6005b6'::uuid)
              Heap Blocks: exact=3
              Buffers: shared hit=20
              ->  Bitmap Index Scan on ix_transactions_description_trgm  (cost=0.00..73.49 rows=6 width=0) (actual time=0.019..0.019 rows=6 loops=1)
                    Index Cond: ((description)::text ~~* '%netflix #45%'::text)
                    Buffers: shared hit=17
Planning:
  Buffers: shared hit=1
Planning Time: 0.085 ms
Execution Time: 0.035 ms
```

### Movimientos — filtro `category_id` + rango de fechas (limit 50)

```text
Limit  (cost=0.28..72.85 rows=51 width=296) (actual time=0.009..0.019 rows=51 loops=1)
  Buffers: shared hit=26 read=3
  ->  Index Scan using ix_transactions_user_category_booked_id_desc on transactions  (cost=0.28..128.34 rows=90 width=296) (actual time=0.009..0.018 rows=51 loops=1)
        Index Cond: ((user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid) AND (category_id = '01a2bd38-4dfd-74bc-869c-04c18e1040b9'::uuid) AND (booked_on >= '2026-09-02'::date) AND (booked_on <= '2026-12-28'::date))
        Buffers: shared hit=26 read=3
Planning:
  Buffers: shared hit=14
Planning Time: 0.047 ms
Execution Time: 0.023 ms
```

### Movimientos — sin categorizar (`category_id IS NULL`, limit 50)

```text
Limit  (cost=0.27..49.13 rows=51 width=296) (actual time=0.007..0.012 rows=51 loops=1)
  Buffers: shared hit=2 read=2
  ->  Index Scan using ix_transactions_user_uncategorized_booked_id_desc on transactions  (cost=0.27..257.02 rows=268 width=296) (actual time=0.007..0.011 rows=51 loops=1)
        Index Cond: (user_id = '01a2bd38-4df6-74ac-a4e2-b8bd4c3f2907'::uuid)
        Buffers: shared hit=2 read=2
Planning Time: 0.025 ms
Execution Time: 0.015 ms
```

---

## Cuentas con saldo (`GET /api/accounts`) — reescritura con subconsulta agregada

### Antes (`LEFT OUTER JOIN transactions ... GROUP BY accounts.id`)

```text
Limit  (cost=292.82..292.82 rows=3 width=91) (actual time=1.117..1.118 rows=3 loops=1)
  Buffers: shared hit=133
  ->  Sort  (cost=292.82..292.82 rows=3 width=91) (actual time=1.117..1.117 rows=3 loops=1)
        Sort Key: accounts.created_at DESC, accounts.id DESC
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=133
        ->  HashAggregate  (cost=292.75..292.79 rows=3 width=91) (actual time=1.110..1.111 rows=3 loops=1)
              Group Key: accounts.id
              Batches: 1  Memory Usage: 24kB
              Buffers: shared hit=133
              ->  Hash Right Join  (cost=1.08..259.25 rows=6700 width=87) (actual time=0.008..0.784 rows=6700 loops=1)
                    Hash Cond: (transactions.account_id = accounts.id)
                    Buffers: shared hit=133
                    ->  Seq Scan on transactions  (cost=0.00..215.75 rows=6700 width=36) (actual time=0.003..0.273 rows=6700 loops=1)
                          Filter: (user_id = '01a2bd3c-7158-74ae-98e4-8abeb6b73c6a'::uuid)
                          Buffers: shared hit=132
                    ->  Hash  (cost=1.04..1.04 rows=3 width=83) (actual time=0.003..0.003 rows=3 loops=1)
                          Buckets: 1024  Batches: 1  Memory Usage: 9kB
                          Buffers: shared hit=1
                          ->  Seq Scan on accounts  (cost=0.00..1.04 rows=3 width=83) (actual time=0.002..0.002 rows=3 loops=1)
                                Filter: ((archived_at IS NULL) AND (user_id = '01a2bd3c-7158-74ae-98e4-8abeb6b73c6a'::uuid))
                                Buffers: shared hit=1
Planning:
  Buffers: shared hit=263 read=1
Planning Time: 0.243 ms
Execution Time: 1.135 ms
```

### Después (`LEFT OUTER JOIN` sobre subconsulta agregada por `account_id`)

```text
Limit  (cost=250.44..250.44 rows=3 width=91) (actual time=0.573..0.574 rows=3 loops=1)
  Buffers: shared hit=133
  ->  Sort  (cost=250.44..250.44 rows=3 width=91) (actual time=0.573..0.573 rows=3 loops=1)
        Sort Key: accounts.created_at DESC, accounts.id DESC
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=133
        ->  Hash Left Join  (cost=249.35..250.41 rows=3 width=91) (actual time=0.571..0.572 rows=3 loops=1)
              Hash Cond: (accounts.id = anon_1.account_id)
              Buffers: shared hit=133
              ->  Seq Scan on accounts  (cost=0.00..1.04 rows=3 width=83) (actual time=0.002..0.002 rows=3 loops=1)
                    Filter: ((archived_at IS NULL) AND (user_id = '01a2bd3c-7158-74ae-98e4-8abeb6b73c6a'::uuid))
                    Buffers: shared hit=1
              ->  Hash  (cost=249.31..249.31 rows=3 width=24) (actual time=0.568..0.568 rows=3 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 9kB
                    Buffers: shared hit=132
                    ->  Subquery Scan on anon_1  (cost=249.25..249.31 rows=3 width=24) (actual time=0.567..0.567 rows=3 loops=1)
                          Buffers: shared hit=132
                          ->  HashAggregate  (cost=249.25..249.28 rows=3 width=24) (actual time=0.567..0.567 rows=3 loops=1)
                                Group Key: transactions.account_id
                                Batches: 1  Memory Usage: 24kB
                                Buffers: shared hit=132
                                ->  Seq Scan on transactions  (cost=0.00..215.75 rows=6700 width=20) (actual time=0.001..0.229 rows=6700 loops=1)
                                      Filter: (user_id = '01a2bd3c-7158-74ae-98e4-8abeb6b73c6a'::uuid)
                                      Buffers: shared hit=132
Planning Time: 0.061 ms
Execution Time: 0.583 ms
```
