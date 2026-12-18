import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface Budget {
  id: string;
  name: string;
  period: 'monthly' | 'quarterly' | 'yearly';
  amount: number;
  currency: string;
  category_id?: string;
  category?: { name: string; color: string } | null;
  spent: number;
  start_date: string;
  end_date: string;
  created_at: string;
}

interface BudgetProgress {
  budget_id: string;
  spent: number;
  remaining: number;
  percentage: number;
  status: 'on_track' | 'warning' | 'exceeded';
}

/**
 * Budgets Page - Budget tracking and management.
 */
export default function BudgetsPage() {
  const { data: budgets, isLoading } = useQuery({
    queryKey: queryKeys.budgets.all(),
    queryFn: async () => {
      const response = await api.get('/api/budgets');
      return response as Budget[];
    },
    staleTime: 30_000,
  });

  const { data: progress } = useQuery({
    queryKey: queryKeys.budgets.all(),
    queryFn: async () => {
      const response = await api.get('/api/budgets/progress');
      return response as BudgetProgress[];
    },
    staleTime: 30_000,
    enabled: !!budgets?.length,
  });

  function formatCurrency(amount: number, currency = 'EUR'): string {
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
    }).format(amount);
  }

  function getProgress(budgetId: string): BudgetProgress | undefined {
    return progress?.find((p) => p.budget_id === budgetId);
  }

  function getStatusColor(status: string) {
    switch (status) {
      case 'on_track': return 'text-mint dark:text-mint-dark-mode';
      case 'warning': return 'text-amber dark:text-amber-dark-mode';
      case 'exceeded': return 'text-coral dark:text-coral-dark-mode';
      default: return 'text-ink-muted dark:text-ink-muted-dark';
    }
  }

  function getStatusBg(status: string) {
    switch (status) {
      case 'on_track': return 'bg-mint-light dark:bg-mint-dark/20';
      case 'warning': return 'bg-amber-light dark:bg-amber-dark/20';
      case 'exceeded': return 'bg-coral-light dark:bg-coral-dark/20';
      default: return 'bg-ink-muted dark:bg-ink-muted-dark/20';
    }
  }

  function getStatusLabel(status: string) {
    switch (status) {
      case 'on_track': return 'En presupuesto';
      case 'warning': return 'Cerca del límite';
      case 'exceeded': return 'Superado';
      default: return 'Desconocido';
    }
  }

  function getStatusIcon(status: string) {
    switch (status) {
      case 'on_track': return '✓';
      case 'warning': return '⚠';
      case 'exceeded': return '✕';
      default: return '?';
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-center justify-between">
          <div className="h-8 w-48 bg-ink-muted/20 rounded animate-pulse" />
        </div>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark animate-pulse">
              <div className="h-4 w-3/4 bg-ink-muted/20 rounded mb-2" />
              <div className="h-8 w-1/2 bg-ink-muted/20 rounded" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Presupuestos</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Controla tus límites de gasto por categoría
          </p>
        </div>
        <Link
          to="/budgets/new"
          className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nuevo presupuesto
        </Link>
      </div>

      {/* Budgets Grid */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {budgets?.map((budget) => {
          const prog = getProgress(budget.id);
          const percentage = prog?.percentage ?? 0;
          const status = prog?.status ?? 'on_track';

          return (
            <article
              key={budget.id}
              className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark"
            >
              <div className="flex items-start justify-between mb-4">
                <div>
                  <h3 className="font-semibold text-ink dark:text-ink-dark">{budget.name}</h3>
                  <p className="text-xs text-ink-muted dark:text-ink-muted-dark capitalize">{budget.period}</p>
                </div>
                <span className={`px-2 py-0.5 rounded text-xs font-medium ${getStatusBg(status)} ${getStatusColor(status)}`}>
                  {getStatusIcon(status)} {getStatusLabel(status)}
                </span>
              </div>

              <div className="mb-4">
                <div className="flex items-center justify-between text-sm mb-2">
                  <span className="text-ink-muted dark:text-ink-muted-dark">Gastado</span>
                  <span className="font-mono font-semibold text-ink dark:text-ink-dark">
                    {formatCurrency(prog?.spent ?? 0, budget.currency)}
                  </span>
                </div>
                <div className="h-2 bg-ink-muted/10 dark:bg-ink-muted-dark/10 rounded-full overflow-hidden">
                  <div
                    className="h-full rounded-full transition-all duration-500"
                    style={{
                      width: `${Math.min(percentage, 100)}%`,
                      backgroundColor: status === 'exceeded' ? 'var(--color-coral)' : status === 'warning' ? 'var(--color-amber)' : 'var(--color-mint)',
                    }}
                  />
                </div>
                <div className="flex justify-between text-xs text-ink-muted dark:text-ink-muted-dark mt-1">
                  <span>0%</span>
                  <span>{Math.round(percentage)}%</span>
                  <span>100%</span>
                </div>
              </div>

              <div className="flex items-center justify-between text-sm">
                <span className="text-ink-muted dark:text-ink-muted-dark">
                  Límite: <span className="font-mono text-ink dark:text-ink-dark">{formatCurrency(budget.amount, budget.currency)}</span>
                </span>
                {budget.category && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs"
                    style={{ backgroundColor: `${budget.category.color}20`, color: budget.category.color }}>
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: budget.category.color }} />
                    {budget.category.name}
                  </span>
                )}
              </div>

              <div className="mt-4 pt-3 border-t border-border dark:border-border-dark">
                <Link
                  to={`/budgets/${budget.id}`}
                  className="text-sm text-sky hover:underline"
                >
                  Ver detalle
                </Link>
              </div>
            </article>
          );
        })}

        {(!budgets || budgets.length === 0) && (
          <div className="md:col-span-2 lg:col-span-3 bg-paper-muted/50 rounded-xl p-12 border border-border dark:border-border-dark text-center">
            <svg className="w-16 h-16 mx-auto text-ink-muted/50 mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
            </svg>
            <h3 className="text-lg font-semibold text-ink dark:text-ink-dark mb-2">No hay presupuestos</h3>
            <p className="text-ink-muted dark:text-ink-muted-dark mb-4">Crea tu primer presupuesto para controlar tus gastos</p>
            <Link
              to="/budgets/new"
              className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
              </svg>
              Crear presupuesto
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}