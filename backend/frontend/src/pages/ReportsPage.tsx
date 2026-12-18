import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface IncomeExpenseData {
  period: string;
  income: number;
  expense: number;
  net: number;
}

interface CashFlowData {
  date: string;
  income: number;
  expense: number;
  balance: number;
}

interface NetWorthData {
  date: string;
  assets: number;
  liabilities: number;
  net_worth: number;
}

/**
 * Reports Page - Financial reports and analytics.
 */
export default function ReportsPage() {
  const [dateFrom, setDateFrom] = useState(() => {
    const d = new Date();
    d.setDate(1);
    return d.toISOString().slice(0, 10);
  });
  const [dateTo, setDateTo] = useState(() => new Date().toISOString().slice(0, 10));
  const [groupBy, setGroupBy] = useState<'day' | 'week' | 'month' | 'category'>('month');

  const { data: incomeExpense, isLoading: ieLoading } = useQuery({
    queryKey: queryKeys.reports.incomeExpense({ date_from: dateFrom, date_to: dateTo, group_by: groupBy }),
    queryFn: async () => {
      const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo, group_by: groupBy });
      const response = await fetch(`/api/reports/income-expense?${params}`, { credentials: 'include' });
      if (!response.ok) throw new Error('Failed to fetch');
      return response.json() as Promise<IncomeExpenseData[]>;
    },
    staleTime: 30_000,
  });

  const { data: cashFlow, isLoading: cfLoading } = useQuery({
    queryKey: queryKeys.reports.cashFlow({ date_from: dateFrom, date_to: dateTo }),
    queryFn: async () => {
      const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo });
      const response = await fetch(`/api/reports/cash-flow?${params}`, { credentials: 'include' });
      if (!response.ok) throw new Error('Failed to fetch');
      return response.json() as Promise<CashFlowData[]>;
    },
    staleTime: 30_000,
  });

  const { data: netWorth, isLoading: nwLoading } = useQuery({
    queryKey: queryKeys.reports.netWorth({ date: dateTo }),
    queryFn: async () => {
      const params = new URLSearchParams({ date: dateTo });
      const response = await fetch(`/api/reports/net-worth?${params}`, { credentials: 'include' });
      if (!response.ok) throw new Error('Failed to fetch');
      return response.json() as Promise<NetWorthData[]>;
    },
    staleTime: 30_000,
  });

  const isLoading = ieLoading || cfLoading || nwLoading;

  function formatCurrency(amount: number, currency = 'EUR'): string {
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
    }).format(amount);
  }

  function formatDate(dateStr: string): string {
    return new Date(dateStr).toLocaleDateString('es-ES', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    });
  }

  // Simple chart rendering using divs
  function renderBarChart(data: IncomeExpenseData[]) {
    const maxValue = Math.max(...data.map(d => Math.max(d.income, d.expense)), 1);
    return (
      <div className="space-y-3" role="img" aria-label="Gráfico de ingresos vs gastos">
        {data.map((d) => (
          <div key={d.period} className="space-y-1">
            <div className="flex items-center gap-2 text-sm">
              <span className="w-24 text-ink-muted dark:text-ink-muted-dark">{d.period}</span>
              <div className="flex-1 h-6 bg-ink-muted/10 dark:bg-ink-muted-dark/10 rounded overflow-hidden relative">
                {d.income > 0 && (
                  <div
                    className="h-full bg-mint dark:bg-mint-dark-mode rounded-l"
                    style={{ width: `${(d.income / maxValue) * 100}%` }}
                    title={`Ingresos: ${formatCurrency(d.income)}`}
                  />
                )}
                {d.expense > 0 && (
                  <div
                    className="h-full bg-coral dark:bg-coral-dark-mode rounded-r"
                    style={{ width: `${(d.expense / maxValue) * 100}%` }}
                    title={`Gastos: ${formatCurrency(d.expense)}`}
                  />
                )}
              </div>
            </div>
            <div className="flex gap-4 text-xs ml-24">
              <span className="text-mint dark:text-mint-dark-mode">+ {formatCurrency(d.income)}</span>
              <span className="text-coral dark:text-coral-dark-mode">− {formatCurrency(d.expense)}</span>
              <span className={d.net >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}>
                {d.net >= 0 ? '+' : ''}{formatCurrency(d.net)}
              </span>
            </div>
          </div>
        ))}
      </div>
    );
  }

  function renderCashFlowChart(data: CashFlowData[]) {
    if (!data.length) return null;
    const maxBalance = Math.max(...data.map(d => Math.abs(d.balance)), 1);
    return (
      <div className="space-y-2" role="img" aria-label="Gráfico de flujo de caja">
        {data.slice(-12).map((d) => (
          <div key={d.date} className="flex items-center gap-2">
            <span className="w-20 text-xs text-ink-muted dark:text-ink-muted-dark">{formatDate(d.date)}</span>
            <div className="flex-1 h-4 bg-ink-muted/10 dark:bg-ink-muted-dark/10 rounded overflow-hidden relative">
              <div
                className={`h-full rounded ${d.balance >= 0 ? 'bg-mint dark:bg-mint-dark-mode' : 'bg-coral dark:bg-coral-dark-mode'}`}
                style={{ width: `${(Math.abs(d.balance) / maxBalance) * 100}%` }}
                title={`${formatDate(d.date)}: ${formatCurrency(d.balance)}`}
              />
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-center justify-between">
          <div className="h-8 w-48 bg-ink-muted/20 rounded animate-pulse" />
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark animate-pulse">
              <div className="h-4 w-3/4 bg-ink-muted/20 rounded mb-4" />
              <div className="space-y-3">
                {[1, 2, 3, 4].map((j) => (
                  <div key={j} className="h-8 bg-ink-muted/20 rounded" />
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  const totalIncome = incomeExpense?.reduce((sum, d) => sum + d.income, 0) ?? 0;
  const totalExpense = incomeExpense?.reduce((sum, d) => sum + d.expense, 0) ?? 0;
  const netFlow = totalIncome - totalExpense;
  const latestNetWorth = netWorth?.[netWorth.length - 1]?.net_worth ?? 0;

  return (
    <div className="space-y-6">
      {/* Header with filters */}
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Reportes</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Análisis de tu situación financiera
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-4 w-full sm:w-auto">
          <div className="flex items-center gap-2">
            <label htmlFor="date_from" className="text-sm text-ink-muted dark:text-ink-muted-dark">Desde</label>
            <input
              type="date"
              id="date_from"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              max={dateTo}
              className="px-3 py-2 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
            />
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="date_to" className="text-sm text-ink-muted dark:text-ink-muted-dark">Hasta</label>
            <input
              type="date"
              id="date_to"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              min={dateFrom}
              max={new Date().toISOString().slice(0, 10)}
              className="px-3 py-2 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
            />
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="group_by" className="text-sm text-ink-muted dark:text-ink-muted-dark">Agrupar por</label>
            <select
              id="group_by"
              value={groupBy}
              onChange={(e) => setGroupBy(e.target.value as 'day' | 'week' | 'month' | 'category')}
              className="px-3 py-2 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
            >
              <option value="month">Mes</option>
              <option value="week">Semana</option>
              <option value="day">Día</option>
              <option value="category">Categoría</option>
            </select>
          </div>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid gap-4 md:grid-cols-4">
        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Ingresos totales</p>
              <p className="text-2xl font-semibold text-mint dark:text-mint-dark-mode mt-1">
                {formatCurrency(totalIncome)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-mint-light dark:bg-mint-dark/20 flex items-center justify-center">
              <svg className="w-6 h-6 text-mint dark:text-mint-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 10l7-7m0 0l7 7m-7-7v18" />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Gastos totales</p>
              <p className="text-2xl font-semibold text-coral dark:text-coral-dark-mode mt-1">
                {formatCurrency(totalExpense)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-coral-light dark:bg-coral-dark/20 flex items-center justify-center">
              <svg className="w-6 h-6 text-coral dark:text-coral-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 14l-7 7m0 0l-7-7m7 7V3" />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Flujo neto</p>
              <p className={`text-2xl font-semibold mt-1 ${netFlow >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`}>
                {netFlow >= 0 ? '+' : ''}{formatCurrency(netFlow)}
              </p>
            </div>
            <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${netFlow >= 0 ? 'bg-mint-light dark:bg-mint-dark/20' : 'bg-coral-light dark:bg-coral-dark/20'}`}>
              <svg className={`w-6 h-6 ${netFlow >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Patrimonio neto</p>
              <p className={`text-2xl font-semibold mt-1 ${latestNetWorth >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`}>
                {formatCurrency(latestNetWorth)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
              <svg className="w-6 h-6 text-sky dark:text-sky-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            </div>
          </div>
        </article>
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Income vs Expense */}
        <section className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <h2 className="text-lg font-semibold text-ink dark:text-ink-dark mb-4">Ingresos vs Gastos</h2>
          {incomeExpense?.length ? (
            renderBarChart(incomeExpense)
          ) : (
            <div className="text-center py-12 text-ink-muted dark:text-ink-muted-dark">
              <p>No hay datos para el período seleccionado</p>
            </div>
          )}
        </section>

        {/* Cash Flow */}
        <section className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <h2 className="text-lg font-semibold text-ink dark:text-ink-dark mb-4">Flujo de caja</h2>
          {cashFlow?.length ? (
            renderCashFlowChart(cashFlow)
          ) : (
            <div className="text-center py-12 text-ink-muted dark:text-ink-muted-dark">
              <p>No hay datos de flujo de caja</p>
            </div>
          )}
        </section>
      </div>

      {/* Net Worth Trend */}
      <section className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
        <h2 className="text-lg font-semibold text-ink dark:text-ink-dark mb-4">Evolución del patrimonio neto</h2>
        {netWorth?.length ? (
          <div className="overflow-x-auto">
            <table className="w-full" role="grid">
              <thead className="bg-paper-muted/30 dark:bg-paper-dark/30">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Fecha</th>
                  <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Activos</th>
                  <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Pasivos</th>
                  <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Patrimonio neto</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border dark:divide-border-dark">
                {netWorth.slice().reverse().map((d) => (
                  <tr key={d.date} className="hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30">
                    <td className="px-4 py-3 text-ink dark:text-ink-dark">{formatDate(d.date)}</td>
                    <td className="px-4 py-3 text-right font-mono text-mint dark:text-mint-dark-mode">{formatCurrency(d.assets)}</td>
                    <td className="px-4 py-3 text-right font-mono text-coral dark:text-coral-dark-mode">{formatCurrency(d.liabilities)}</td>
                    <td className={`px-4 py-3 text-right font-mono font-semibold ${d.net_worth >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`}>
                      {formatCurrency(d.net_worth)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-center py-12 text-ink-muted dark:text-ink-muted-dark">
            <p>No hay datos de patrimonio neto</p>
          </div>
        )}
      </section>
    </div>
  );
}