import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { api } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import { formatMoney } from '../../../lib/money';

type AccountListResponse = components['schemas']['AccountListResponse'];
type TransactionListResponse = components['schemas']['TransactionListResponse'];
type CashflowReportResponse = components['schemas']['CashflowReportResponse'];
type CashflowMonth = components['schemas']['CashflowMonth'];

function formatDate(dateStr: string): string {
  const date = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return dateStr;
  return new Intl.DateTimeFormat('es-ES', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

/**
 * Dashboard Page - Main landing page after login.
 * Shows per-currency summary stats, accounts overview, and recent transactions
 * aligned with the OpenAPI contract (minor units, never mixing currencies).
 */
export default function DashboardPage() {
  const currentMonth = new Date().toISOString().slice(0, 7);

  const { data: cashflowData, isLoading: statsLoading } = useQuery({
    queryKey: queryKeys.reports.cashFlow({ months: 1 }),
    queryFn: () => api.get<CashflowReportResponse>('/api/reports/cashflow', { months: 1 }),
    staleTime: 30_000,
  });

  const { data: accountsData, isLoading: accountsLoading } = useQuery({
    queryKey: queryKeys.accounts.all({ include_archived: false }),
    queryFn: () => api.get<AccountListResponse>('/api/accounts', { include_archived: false }),
    staleTime: 30_000,
  });

  const { data: transactionsData, isLoading: txLoading } = useQuery({
    queryKey: queryKeys.transactions.all({ limit: 5 }),
    queryFn: () => api.get<TransactionListResponse>('/api/transactions', { limit: 5 }),
    staleTime: 30_000,
  });

  const accounts = useMemo(() => accountsData?.accounts ?? [], [accountsData?.accounts]);
  const recentTransactions = useMemo(
    () => transactionsData?.transactions ?? [],
    [transactionsData?.transactions]
  );

  const accountsById = useMemo(() => {
    const map = new Map<string, (typeof accounts)[number]>();
    for (const account of accounts) {
      map.set(account.id, account);
    }
    return map;
  }, [accounts]);

  // Keep balances strictly separated by currency (never sum across currencies)
  const balancesByCurrency = useMemo(() => {
    const totals = new Map<string, number>();
    for (const account of accounts) {
      totals.set(
        account.currency,
        (totals.get(account.currency) ?? 0) + account.current_balance_minor
      );
    }
    return Array.from(totals.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [accounts]);

  const currentMonthCashflow = useMemo<CashflowMonth[]>(() => {
    return (cashflowData?.months ?? []).filter(row => row.month === currentMonth);
  }, [cashflowData?.months, currentMonth]);

  const isLoading = statsLoading || accountsLoading || txLoading;

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map(i => (
            <div
              key={i}
              className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark animate-pulse"
            >
              <div className="h-4 w-3/4 bg-ink-muted/20 rounded mb-2" />
              <div className="h-8 w-1/2 bg-ink-muted/20 rounded" />
            </div>
          ))}
        </div>
        <div className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark animate-pulse">
          <div className="h-6 w-1/4 bg-ink-muted/20 rounded mb-4" />
          <div className="space-y-3">
            {[1, 2, 3].map(i => (
              <div key={i} className="h-12 bg-ink-muted/20 rounded" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Welcome header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Panel de control</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Resumen de tu situación financiera
          </p>
        </div>
        <Link
          to="/transactions"
          className="inline-flex items-center justify-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg
            className="w-4 h-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nueva transacción
        </Link>
      </div>

      {/* Stats cards (separated by currency) */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Balance total</p>
              {balancesByCurrency.length > 0 ? (
                <div className="mt-1 space-y-0.5">
                  {balancesByCurrency.map(([currency, amountMinor]) => (
                    <p
                      key={currency}
                      className="text-2xl font-semibold font-mono tabular-nums text-ink dark:text-ink-dark"
                    >
                      {formatMoney(amountMinor, currency)}
                    </p>
                  ))}
                </div>
              ) : (
                <p className="text-2xl font-semibold font-mono tabular-nums text-ink dark:text-ink-dark mt-1">
                  {formatMoney(0, 'EUR')}
                </p>
              )}
            </div>
            <div className="w-12 h-12 shrink-0 rounded-xl bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-sky dark:text-sky-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Ingresos este mes</p>
              {currentMonthCashflow.length > 0 ? (
                <div className="mt-1 space-y-0.5">
                  {currentMonthCashflow.map(row => (
                    <p
                      key={row.currency}
                      className="text-2xl font-semibold font-mono tabular-nums text-mint dark:text-mint-dark-mode"
                    >
                      {formatMoney(row.income_minor, row.currency)}
                    </p>
                  ))}
                </div>
              ) : (
                <p className="text-2xl font-semibold font-mono tabular-nums text-mint dark:text-mint-dark-mode mt-1">
                  {formatMoney(0, 'EUR')}
                </p>
              )}
            </div>
            <div className="w-12 h-12 shrink-0 rounded-xl bg-mint-light dark:bg-mint-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-mint dark:text-mint-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M5 10l7-7m0 0l7 7m-7-7v18"
                />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Gastos este mes</p>
              {currentMonthCashflow.length > 0 ? (
                <div className="mt-1 space-y-0.5">
                  {currentMonthCashflow.map(row => (
                    <p
                      key={row.currency}
                      className="text-2xl font-semibold font-mono tabular-nums text-coral dark:text-coral-dark-mode"
                    >
                      {formatMoney(row.expense_minor, row.currency)}
                    </p>
                  ))}
                </div>
              ) : (
                <p className="text-2xl font-semibold font-mono tabular-nums text-coral dark:text-coral-dark-mode mt-1">
                  {formatMoney(0, 'EUR')}
                </p>
              )}
            </div>
            <div className="w-12 h-12 shrink-0 rounded-xl bg-coral-light dark:bg-coral-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-coral dark:text-coral-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M19 14l-7 7m0 0l-7-7m7 7V3"
                />
              </svg>
            </div>
          </div>
        </article>

        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Flujo neto</p>
              {currentMonthCashflow.length > 0 ? (
                <div className="mt-1 space-y-0.5">
                  {currentMonthCashflow.map(row => (
                    <p
                      key={row.currency}
                      className={`text-2xl font-semibold font-mono tabular-nums ${
                        row.net_minor >= 0
                          ? 'text-mint dark:text-mint-dark-mode'
                          : 'text-coral dark:text-coral-dark-mode'
                      }`}
                    >
                      {row.net_minor > 0 ? '+' : ''}
                      {formatMoney(row.net_minor, row.currency)}
                    </p>
                  ))}
                </div>
              ) : (
                <p className="text-2xl font-semibold font-mono tabular-nums text-mint dark:text-mint-dark-mode mt-1">
                  {formatMoney(0, 'EUR')}
                </p>
              )}
            </div>
            <div className="w-12 h-12 shrink-0 rounded-xl bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-sky dark:text-sky-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"
                />
              </svg>
            </div>
          </div>
        </article>
      </div>

      {/* Accounts overview + Recent transactions */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Accounts */}
        <section className="lg:col-span-1 bg-paper-muted/50 rounded-xl border border-border dark:border-border-dark overflow-hidden">
          <div className="p-5 border-b border-border dark:border-border-dark flex items-center justify-between">
            <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">Cuentas</h2>
            <Link to="/accounts" className="text-sm text-sky hover:underline">
              Ver todas
            </Link>
          </div>
          <div className="divide-y divide-border dark:divide-border-dark">
            {accounts.slice(0, 5).map(account => (
              <Link
                key={account.id}
                to="/accounts"
                className="flex items-center justify-between gap-3 p-4 hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30 transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-10 h-10 shrink-0 rounded-lg bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
                    <svg
                      className="w-5 h-5 text-sky dark:text-sky-dark-mode"
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                      aria-hidden="true"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={2}
                        d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"
                      />
                    </svg>
                  </div>
                  <div className="min-w-0">
                    <p className="font-medium text-ink dark:text-ink-dark truncate">
                      {account.name}
                    </p>
                    <p className="text-xs text-ink-muted dark:text-ink-muted-dark capitalize">
                      {account.type}
                    </p>
                  </div>
                </div>
                <span className="shrink-0 font-mono text-sm tabular-nums text-ink dark:text-ink-dark">
                  {formatMoney(account.current_balance_minor, account.currency)}
                </span>
              </Link>
            ))}
            {accounts.length === 0 && (
              <div className="p-5 text-center text-ink-muted dark:text-ink-muted-dark">
                <p>No hay cuentas configuradas</p>
                <Link to="/accounts" className="text-sky hover:underline mt-2 inline-block">
                  Añadir primera cuenta
                </Link>
              </div>
            )}
          </div>
        </section>

        {/* Recent transactions */}
        <section className="lg:col-span-2 bg-paper-muted/50 rounded-xl border border-border dark:border-border-dark overflow-hidden">
          <div className="p-5 border-b border-border dark:border-border-dark flex items-center justify-between">
            <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">
              Transacciones recientes
            </h2>
            <Link to="/transactions" className="text-sm text-sky hover:underline">
              Ver todas
            </Link>
          </div>
          <div className="divide-y divide-border dark:divide-border-dark">
            {recentTransactions.map(tx => {
              const account = accountsById.get(tx.account_id);
              const currency = account?.currency ?? 'EUR';
              const isTransfer = tx.transfer_id !== null;
              const isIncome = tx.amount_minor > 0;
              const isExpense = tx.amount_minor < 0;

              return (
                <Link
                  key={tx.id}
                  to="/transactions"
                  className="flex items-center gap-4 p-4 hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30 transition-colors"
                >
                  <div
                    className={`w-10 h-10 shrink-0 rounded-lg flex items-center justify-center ${
                      isTransfer
                        ? 'bg-amber-light dark:bg-amber-dark/20'
                        : isIncome
                          ? 'bg-mint-light dark:bg-mint-dark/20'
                          : 'bg-coral-light dark:bg-coral-dark/20'
                    }`}
                  >
                    <span
                      className={`text-lg ${
                        isTransfer
                          ? 'text-amber dark:text-amber-dark-mode'
                          : isIncome
                            ? 'text-mint dark:text-mint-dark-mode'
                            : 'text-coral dark:text-coral-dark-mode'
                      }`}
                      aria-hidden="true"
                    >
                      {isTransfer ? '↔' : isIncome ? '▲' : '▼'}
                    </span>
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-ink dark:text-ink-dark truncate">
                      {tx.description}
                    </p>
                    <p className="text-xs text-ink-muted dark:text-ink-muted-dark flex items-center gap-2 truncate">
                      <span>{formatDate(tx.booked_on)}</span>
                      {account && (
                        <>
                          <span>·</span>
                          <span className="truncate">{account.name}</span>
                        </>
                      )}
                    </p>
                  </div>
                  <span
                    className={`shrink-0 font-mono text-sm tabular-nums ${
                      isTransfer
                        ? 'text-ink dark:text-ink-dark'
                        : isIncome
                          ? 'text-mint dark:text-mint-dark-mode'
                          : isExpense
                            ? 'text-coral dark:text-coral-dark-mode'
                            : 'text-ink dark:text-ink-dark'
                    }`}
                  >
                    {isIncome && !isTransfer ? '+' : ''}
                    {formatMoney(tx.amount_minor, currency)}
                  </span>
                </Link>
              );
            })}
            {recentTransactions.length === 0 && (
              <div className="p-5 text-center text-ink-muted dark:text-ink-muted-dark">
                <p>No hay transacciones recientes</p>
                <Link to="/transactions" className="text-sky hover:underline mt-2 inline-block">
                  Añadir primera transacción
                </Link>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
