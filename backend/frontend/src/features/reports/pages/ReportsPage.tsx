import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import { EmptyState, Skeleton } from '../../../components/ui';
import { useMediaQuery } from '../../../hooks/useMediaQuery';
import { cn } from '../../../lib/cn';
import { formatMoney } from '../../../lib/money';
import {
  transformCashflowByCurrency,
  transformSpendingByCurrency,
  type CurrencyCashflowGroup,
  type CurrencySpendingGroup,
} from '../../../lib/report-transforms';

type SpendingReportResponse = components['schemas']['SpendingReportResponse'];
type CashflowReportResponse = components['schemas']['CashflowReportResponse'];

const CASHFLOW_MONTH_OPTIONS = [3, 6, 12, 24] as const;

function getDefaultDateFrom(): string {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  return start.toISOString().slice(0, 10);
}

function getDefaultDateTo(): string {
  return new Date().toISOString().slice(0, 10);
}

function formatTooltipCurrency(value: unknown, currency: string, compact = false): string {
  const numeric = typeof value === 'number' ? value : Number(value ?? 0);
  if (Number.isNaN(numeric)) return String(value ?? '');
  return new Intl.NumberFormat('es-ES', {
    style: 'currency',
    currency,
    ...(compact ? { notation: 'compact', maximumFractionDigits: 1 } : {}),
  }).format(numeric);
}

function SpendingCurrencySection({
  group,
  isCompact,
}: {
  group: CurrencySpendingGroup;
  isCompact: boolean;
}) {
  const chartHeight = Math.max(220, group.items.length * 44);

  return (
    <div
      data-testid={`spending-currency-${group.currency}`}
      className="space-y-4 rounded-xl border border-border bg-paper p-4 sm:p-5 dark:border-border-dark dark:bg-paper-dark"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-ink dark:text-ink-dark">
            Gasto por categoría
          </h3>
          <span className="inline-flex rounded-full bg-sky-light px-2.5 py-0.5 text-xs font-semibold text-sky dark:bg-sky-dark/20 dark:text-sky-dark-mode">
            {group.currency}
          </span>
        </div>
        <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
          Total:{' '}
          <span className="font-mono font-semibold tabular-nums text-coral dark:text-coral-dark-mode">
            {formatMoney(group.totalMinor, group.currency)}
          </span>
        </p>
      </div>

      {/* Horizontal bar chart (never a pie chart) */}
      <div
        role="img"
        aria-label={`Gráfico de barras horizontales de gasto por categoría en ${group.currency}`}
        className="w-full"
        style={{ height: chartHeight }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            layout="vertical"
            data={group.items}
            margin={{
              top: 8,
              right: isCompact ? 12 : 24,
              left: isCompact ? 0 : 16,
              bottom: 8,
            }}
          >
            <CartesianGrid strokeDasharray="3 3" horizontal={false} opacity={0.3} />
            <XAxis
              type="number"
              tickCount={isCompact ? 3 : undefined}
              tickFormatter={value => formatTooltipCurrency(value, group.currency, isCompact)}
              tick={{ fontSize: isCompact ? 11 : 12 }}
            />
            <YAxis
              type="category"
              dataKey="category"
              width={isCompact ? 82 : 120}
              tick={{ fontSize: isCompact ? 11 : 12 }}
            />
            <Tooltip formatter={value => [formatTooltipCurrency(value, group.currency), 'Gasto']} />
            <Bar
              dataKey="amountMajor"
              name="Gasto"
              fill="var(--color-coral, #c81e1e)"
              radius={[0, 4, 4, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Textual table alternative */}
      <div className="overflow-x-auto rounded-lg border border-border dark:border-border-dark">
        <table
          className="w-full text-xs sm:text-sm"
          aria-label={`Detalle textual de gasto por categoría en ${group.currency}`}
        >
          <thead className="bg-paper-muted/40 dark:bg-paper-dark/60">
            <tr>
              <th className="px-2.5 py-2 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Categoría
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Movs.
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Importe ({group.currency})
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                % total
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border dark:divide-border-dark">
            {group.items.map(item => (
              <tr key={`${group.currency}-${item.category}`}>
                <td className="px-2.5 py-2 font-medium text-ink sm:px-4 sm:py-2.5 dark:text-ink-dark">
                  {item.category}
                </td>
                <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                  {item.count}
                </td>
                <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-ink sm:px-4 sm:py-2.5 dark:text-ink-dark">
                  {formatMoney(item.amountMinor, group.currency)}
                </td>
                <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                  {item.sharePercent.toFixed(1)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CashflowCurrencySection({
  group,
  isCompact,
}: {
  group: CurrencyCashflowGroup;
  isCompact: boolean;
}) {
  return (
    <div
      data-testid={`cashflow-currency-${group.currency}`}
      className="space-y-4 rounded-xl border border-border bg-paper p-4 sm:p-5 dark:border-border-dark dark:bg-paper-dark"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-ink dark:text-ink-dark">
            Flujo de caja mensual
          </h3>
          <span className="inline-flex rounded-full bg-sky-light px-2.5 py-0.5 text-xs font-semibold text-sky dark:bg-sky-dark/20 dark:text-sky-dark-mode">
            {group.currency}
          </span>
        </div>
      </div>

      {/* Per-currency summary */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-border bg-paper-muted/30 p-3 dark:border-border-dark dark:bg-paper-dark/40">
          <p className="text-xs text-ink-muted dark:text-ink-muted-dark">Ingresos</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-mint dark:text-mint-dark-mode">
            {formatMoney(group.totalIncomeMinor, group.currency)}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-paper-muted/30 p-3 dark:border-border-dark dark:bg-paper-dark/40">
          <p className="text-xs text-ink-muted dark:text-ink-muted-dark">Gastos</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-coral dark:text-coral-dark-mode">
            {formatMoney(group.totalExpenseMinor, group.currency)}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-paper-muted/30 p-3 dark:border-border-dark dark:bg-paper-dark/40">
          <p className="text-xs text-ink-muted dark:text-ink-muted-dark">Flujo neto</p>
          <p
            className={cn(
              'mt-1 font-mono text-lg font-semibold tabular-nums',
              group.totalNetMinor >= 0
                ? 'text-mint dark:text-mint-dark-mode'
                : 'text-coral dark:text-coral-dark-mode'
            )}
          >
            {formatMoney(group.totalNetMinor, group.currency)}
          </p>
        </div>
      </div>

      {/* ComposedChart: Income & Expense bars + Net line */}
      <div
        role="img"
        aria-label={`Gráfico de flujo de caja mensual en ${group.currency}`}
        className="h-72 w-full"
      >
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={group.months}
            margin={{
              top: 12,
              right: isCompact ? 8 : 20,
              left: isCompact ? 0 : 12,
              bottom: 8,
            }}
          >
            <CartesianGrid strokeDasharray="3 3" vertical={false} opacity={0.3} />
            <XAxis
              dataKey="monthLabel"
              interval={isCompact ? 'preserveStartEnd' : 0}
              minTickGap={isCompact ? 16 : 5}
              tick={{ fontSize: isCompact ? 11 : 12 }}
            />
            <YAxis
              width={isCompact ? 54 : 80}
              tickFormatter={value => formatTooltipCurrency(value, group.currency, isCompact)}
              tick={{ fontSize: isCompact ? 11 : 12 }}
            />
            <Tooltip
              formatter={(value, name) => [
                formatTooltipCurrency(value, group.currency),
                String(name),
              ]}
            />
            <Legend />
            <Bar
              dataKey="incomeMajor"
              name="Ingresos"
              fill="var(--color-mint, #047857)"
              radius={[4, 4, 0, 0]}
            />
            <Bar
              dataKey="expenseMajor"
              name="Gastos"
              fill="var(--color-coral, #c81e1e)"
              radius={[4, 4, 0, 0]}
            />
            <Line
              type="monotone"
              dataKey="netMajor"
              name="Neto"
              stroke="var(--color-sky, #0369a1)"
              strokeWidth={2.5}
              dot={{ r: 3 }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* Textual table alternative for cashflow */}
      <div className="overflow-x-auto rounded-lg border border-border dark:border-border-dark">
        <table
          className="w-full text-xs sm:text-sm"
          aria-label={`Detalle mensual de flujo de caja en ${group.currency}`}
        >
          <thead className="bg-paper-muted/40 dark:bg-paper-dark/60">
            <tr>
              <th className="px-2.5 py-2 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Mes
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Ingresos
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Gastos
              </th>
              <th className="whitespace-nowrap px-2.5 py-2 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted sm:px-4 sm:py-2.5 dark:text-ink-muted-dark">
                Neto
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border dark:divide-border-dark">
            {group.months.map(row => (
              <tr key={`${group.currency}-${row.month}`}>
                <td className="whitespace-nowrap px-2.5 py-2 font-medium text-ink sm:px-4 sm:py-2.5 dark:text-ink-dark">
                  {row.month}
                </td>
                <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-mint sm:px-4 sm:py-2.5 dark:text-mint-dark-mode">
                  {formatMoney(row.incomeMinor, group.currency)}
                </td>
                <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono tabular-nums text-coral sm:px-4 sm:py-2.5 dark:text-coral-dark-mode">
                  {formatMoney(row.expenseMinor, group.currency)}
                </td>
                <td
                  className={cn(
                    'whitespace-nowrap px-2.5 py-2 text-right font-mono font-semibold tabular-nums sm:px-4 sm:py-2.5',
                    row.netMinor >= 0
                      ? 'text-mint dark:text-mint-dark-mode'
                      : 'text-coral dark:text-coral-dark-mode'
                  )}
                >
                  {formatMoney(row.netMinor, group.currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/**
 * Reports Page - Spending by category (horizontal bars + textual table) and
 * monthly cashflow (income/expense bars + net line), separated by currency.
 */
export default function ReportsPage() {
  const isCompact = useMediaQuery('(max-width: 639px)');
  const [dateFrom, setDateFrom] = useState<string>(getDefaultDateFrom);
  const [dateTo, setDateTo] = useState<string>(getDefaultDateTo);
  const [months, setMonths] = useState<number>(12);
  const [currencyFilter, setCurrencyFilter] = useState<string>('');

  const spendingQuery = useQuery({
    queryKey: queryKeys.reports.spending({
      from: dateFrom,
      to: dateTo,
      group_by: 'category',
      currency: currencyFilter || undefined,
    }),
    queryFn: () =>
      api.get<SpendingReportResponse>('/api/reports/spending', {
        from: dateFrom,
        to: dateTo,
        group_by: 'category',
        ...(currencyFilter ? { currency: currencyFilter } : {}),
      }),
    staleTime: 30_000,
  });

  const cashflowQuery = useQuery({
    queryKey: queryKeys.reports.cashFlow({
      months,
      currency: currencyFilter || undefined,
    }),
    queryFn: () =>
      api.get<CashflowReportResponse>('/api/reports/cashflow', {
        months,
        ...(currencyFilter ? { currency: currencyFilter } : {}),
      }),
    staleTime: 30_000,
  });

  const spendingGroups = useMemo(
    () => transformSpendingByCurrency(spendingQuery.data?.items ?? []),
    [spendingQuery.data?.items]
  );

  const cashflowGroups = useMemo(
    () => transformCashflowByCurrency(cashflowQuery.data?.months ?? []),
    [cashflowQuery.data?.months]
  );

  const availableCurrencies = useMemo(() => {
    const set = new Set<string>();
    for (const g of spendingGroups) set.add(g.currency);
    for (const g of cashflowGroups) set.add(g.currency);
    if (currencyFilter) set.add(currencyFilter);
    return Array.from(set).sort();
  }, [spendingGroups, cashflowGroups, currencyFilter]);

  return (
    <div className="space-y-8">
      {/* Header & Filters */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Reportes</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Gasto por categoría y flujo de caja mensual, separados por moneda.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:flex sm:flex-wrap sm:items-end">
          <div>
            <label
              htmlFor="reports-from"
              className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
            >
              Desde
            </label>
            <input
              id="reports-from"
              type="date"
              value={dateFrom}
              max={dateTo}
              onChange={event => setDateFrom(event.target.value)}
              className="w-full rounded-lg border border-border bg-paper px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sky sm:w-auto dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark"
            />
          </div>

          <div>
            <label
              htmlFor="reports-to"
              className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
            >
              Hasta
            </label>
            <input
              id="reports-to"
              type="date"
              value={dateTo}
              min={dateFrom}
              onChange={event => setDateTo(event.target.value)}
              className="w-full rounded-lg border border-border bg-paper px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sky sm:w-auto dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark"
            />
          </div>

          <div>
            <label
              htmlFor="reports-months"
              className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
            >
              Meses flujo de caja
            </label>
            <select
              id="reports-months"
              value={months}
              onChange={event => setMonths(Number(event.target.value))}
              className="w-full rounded-lg border border-border bg-paper px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sky sm:w-auto dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark"
            >
              {CASHFLOW_MONTH_OPTIONS.map(option => (
                <option key={option} value={option}>
                  Últimos {option} meses
                </option>
              ))}
            </select>
          </div>

          {availableCurrencies.length > 1 && (
            <div>
              <label
                htmlFor="reports-currency"
                className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
              >
                Moneda
              </label>
              <select
                id="reports-currency"
                value={currencyFilter}
                onChange={event => setCurrencyFilter(event.target.value)}
                className="w-full rounded-lg border border-border bg-paper px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sky sm:w-auto dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark"
              >
                <option value="">Todas las monedas</option>
                {availableCurrencies.map(code => (
                  <option key={code} value={code}>
                    {code}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {/* Spending by category */}
      <section className="space-y-4">
        <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">Gasto por categoría</h2>

        {spendingQuery.isLoading ? (
          <div
            className="rounded-xl border border-border bg-paper p-5 dark:border-border-dark dark:bg-paper-dark"
            aria-busy="true"
          >
            <Skeleton variant="rectangular" className="mb-4 h-56 w-full" />
            <Skeleton variant="text" className="h-8 w-full" />
          </div>
        ) : spendingQuery.isError ? (
          <div role="alert" className="rounded-xl border border-coral/30 bg-coral-light/10 p-5">
            <p className="text-sm text-coral dark:text-coral-dark-mode">
              {isApiError(spendingQuery.error)
                ? getErrorMessage(spendingQuery.error)
                : 'No se pudo cargar el reporte de gastos por categoría.'}
            </p>
          </div>
        ) : spendingGroups.length === 0 ? (
          <EmptyState
            title="Sin gastos en el período"
            description="No se encontraron gastos registrados en el rango de fechas seleccionado."
          />
        ) : (
          <div className="space-y-6">
            {spendingGroups.map(group => (
              <SpendingCurrencySection key={group.currency} group={group} isCompact={isCompact} />
            ))}
          </div>
        )}
      </section>

      {/* Monthly Cashflow */}
      <section className="space-y-4">
        <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">Flujo de caja mensual</h2>

        {cashflowQuery.isLoading ? (
          <div
            className="rounded-xl border border-border bg-paper p-5 dark:border-border-dark dark:bg-paper-dark"
            aria-busy="true"
          >
            <Skeleton variant="rectangular" className="mb-4 h-64 w-full" />
            <Skeleton variant="text" className="h-8 w-full" />
          </div>
        ) : cashflowQuery.isError ? (
          <div role="alert" className="rounded-xl border border-coral/30 bg-coral-light/10 p-5">
            <p className="text-sm text-coral dark:text-coral-dark-mode">
              {isApiError(cashflowQuery.error)
                ? getErrorMessage(cashflowQuery.error)
                : 'No se pudo cargar el flujo de caja mensual.'}
            </p>
          </div>
        ) : cashflowGroups.length === 0 ? (
          <EmptyState
            title="Sin datos de flujo de caja"
            description="Aún no hay movimientos registrados para calcular el flujo de caja mensual."
          />
        ) : (
          <div className="space-y-6">
            {cashflowGroups.map(group => (
              <CashflowCurrencySection key={group.currency} group={group} isCompact={isCompact} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
