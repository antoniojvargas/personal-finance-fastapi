import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface AccountSummary {
  id: string;
  name: string;
  type: string;
  balance: number;
  currency: string;
}

interface RecentTransaction {
  id: string;
  date: string;
  description: string;
  amount: number;
  type: 'income' | 'expense' | 'transfer';
  category?: { name: string; color: string };
  account: { name: string };
}

/**
 * Dashboard Page - Main landing page after login.
 * Shows summary stats, accounts overview, and recent transactions.
 */
export default function DashboardPage() {
  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: queryKeys.reports.incomeExpense({
      date_from: new Date().toISOString().slice(0, 7) + '-01',
      date_to: new Date().toISOString().slice(0, 10),
    }),
    queryFn: async () => {
      const response = await fetch(
        '/api/reports/income-expense?date_from=' +
          new Date().toISOString().slice(0, 7) +
          '-01&date_to=' +
          new Date().toISOString().slice(0, 10),
        {
          credentials: 'include',
        }
      );
      if (!response.ok) throw new Error('Failed to fetch stats');
      return response.json();
    },
    staleTime: 30_000,
  });

  const { data: accounts, isLoading: accountsLoading } = useQuery({
    queryKey: queryKeys.accounts.all(),
    queryFn: async () => {
      const response = await api.get('/api/accounts');
      return response as AccountSummary[];
    },
    staleTime: 30_000,
  });

  const { data: recentTransactions, isLoading: txLoading } = useQuery({
    queryKey: queryKeys.transactions.all({ limit: 5 }),
    queryFn: async () => {
      const response = await api.get('/api/transactions', { limit: 5 });
      return response as RecentTransaction[];
    },
    staleTime: 30_000,
  });

  const isLoading = statsLoading || accountsLoading || txLoading;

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
      month: '2-digit',
      year: 'numeric',
    });
  }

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

  const totalBalance = accounts?.reduce((sum, acc) => sum + acc.balance, 0) ?? 0;
  const monthlyIncome =
    stats?.data?.find((d: { type?: string; total?: number }) => d.type === 'income')?.total ?? 0;
  const monthlyExpense =
    stats?.data?.find((d: { type?: string; total?: number }) => d.type === 'expense')?.total ?? 0;
  const netFlow = monthlyIncome - monthlyExpense;

  return (
    <div className="space-y-6">
      {/* Welcome header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Panel de control</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Resumen de tu situación financiera
          </p>
        </div>
        <Link
          to="/transactions"
          className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nueva transacción
        </Link>
      </div>

      {/* Stats cards */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <article className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Balance total</p>
              <p className="text-2xl font-semibold text-ink dark:text-ink-dark mt-1">
                {formatCurrency(totalBalance)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-sky dark:text-sky-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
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
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Ingresos este mes</p>
              <p className="text-2xl font-semibold text-mint dark:text-mint-dark-mode mt-1">
                {formatCurrency(monthlyIncome)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-mint-light dark:bg-mint-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-mint dark:text-mint-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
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
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Gastos este mes</p>
              <p className="text-2xl font-semibold text-coral dark:text-coral-dark-mode mt-1">
                {formatCurrency(monthlyExpense)}
              </p>
            </div>
            <div className="w-12 h-12 rounded-xl bg-coral-light dark:bg-coral-dark/20 flex items-center justify-center">
              <svg
                className="w-6 h-6 text-coral dark:text-coral-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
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
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">Flujo neto</p>
              <p
                className={`text-2xl font-semibold mt-1 ${netFlow >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`}
              >
                {netFlow >= 0 ? '+' : ''}
                {formatCurrency(netFlow)}
              </p>
            </div>
            <div
              className={`w-12 h-12 rounded-xl flex items-center justify-center ${
                netFlow >= 0
                  ? 'bg-mint-light dark:bg-mint-dark/20'
                  : 'bg-coral-light dark:bg-coral-dark/20'
              }`}
            >
              <svg
                className={`w-6 h-6 ${netFlow >= 0 ? 'text-mint dark:text-mint-dark-mode' : 'text-coral dark:text-coral-dark-mode'}`}
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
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
            {accounts?.slice(0, 5).map(account => (
              <Link
                key={account.id}
                to={`/accounts/${account.id}`}
                className="flex items-center justify-between p-4 hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-lg bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
                    <svg
                      className="w-5 h-5 text-sky dark:text-sky-dark-mode"
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={2}
                        d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"
                      />
                    </svg>
                  </div>
                  <div>
                    <p className="font-medium text-ink dark:text-ink-dark">{account.name}</p>
                    <p className="text-xs text-ink-muted dark:text-ink-muted-dark capitalize">
                      {account.type}
                    </p>
                  </div>
                </div>
                <span className="font-mono text-sm text-ink dark:text-ink-dark">
                  {formatCurrency(account.balance, account.currency)}
                </span>
              </Link>
            ))}
            {(!accounts || accounts.length === 0) && (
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
            {recentTransactions?.map(tx => (
              <Link
                key={tx.id}
                to={`/transactions/${tx.id}`}
                className="flex items-center gap-4 p-4 hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30 transition-colors"
              >
                <div
                  className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                    tx.type === 'income'
                      ? 'bg-mint-light dark:bg-mint-dark/20'
                      : tx.type === 'expense'
                        ? 'bg-coral-light dark:bg-coral-dark/20'
                        : 'bg-amber-light dark:bg-amber-dark/20'
                  }`}
                >
                  <span
                    className={`text-lg ${
                      tx.type === 'income'
                        ? 'text-mint'
                        : tx.type === 'expense'
                          ? 'text-coral'
                          : 'text-amber'
                    }`}
                  >
                    {tx.type === 'income' ? '▲' : tx.type === 'expense' ? '▼' : '↔'}
                  </span>
                </div>
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-ink dark:text-ink-dark truncate">
                    {tx.description}
                  </p>
                  <p className="text-xs text-ink-muted dark:text-ink-muted-dark flex items-center gap-2">
                    <span>{formatDate(tx.date)}</span>
                    <span>·</span>
                    <span>{tx.account.name}</span>
                    {tx.category && (
                      <>
                        <span>·</span>
                        <span className="inline-flex items-center gap-1">
                          <span
                            className="w-2 h-2 rounded-full"
                            style={{ backgroundColor: tx.category.color }}
                          />
                          <span>{tx.category.name}</span>
                        </span>
                      </>
                    )}
                  </p>
                </div>
                <span
                  className={`font-mono text-sm ${tx.type === 'income' ? 'text-mint dark:text-mint-dark-mode' : tx.type === 'expense' ? 'text-coral dark:text-coral-dark-mode' : 'text-ink dark:text-ink-dark'}`}
                >
                  {tx.type === 'income' ? '+' : tx.type === 'expense' ? '−' : ''}
                  {formatCurrency(Math.abs(tx.amount))}
                </span>
              </Link>
            ))}
            {(!recentTransactions || recentTransactions.length === 0) && (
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
