import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface Transaction {
  id: string;
  date: string;
  description: string;
  amount: number;
  type: 'income' | 'expense' | 'transfer';
  category?: { id: string; name: string; color: string } | null;
  account: { id: string; name: string };
  notes?: string;
}

interface TransactionsResponse {
  data: Transaction[];
  meta: {
    page: number;
    limit: number;
    total: number;
    totalPages: number;
  };
}

interface Filters {
  account_id?: string;
  category_id?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
  page?: number;
  limit?: number;
}

/**
 * Transactions Page - Heavy page with table, filters, pagination.
 * Uses lazy loading for performance.
 */
export default function TransactionsPage() {
  const [filters, setFilters] = useState<Filters>({
    page: 1,
    limit: 20,
  });
  const [search, setSearch] = useState('');

  const { data, isLoading, isFetching } = useQuery({
    queryKey: queryKeys.transactions.all(filters),
    queryFn: async () => {
      const params = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== null && value !== '') {
          params.append(key, String(value));
        }
      });
      const response = await fetch(`/api/transactions?${params.toString()}`, {
        credentials: 'include',
      });
      if (!response.ok) throw new Error('Failed to fetch transactions');
      return response.json() as Promise<TransactionsResponse>;
    },
    staleTime: 30_000,
    placeholderData: (previous) => previous,
  });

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

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFilters((prev) => ({ ...prev, search: search || undefined, page: 1 }));
  }

  function handleFilterChange(key: keyof Filters, value: string | number | undefined) {
    setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
  }

  function handlePageChange(newPage: number) {
    setFilters((prev) => ({ ...prev, page: newPage }));
  }

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-center justify-between">
          <div className="h-8 w-48 bg-ink-muted/20 rounded animate-pulse" />
          <div className="h-10 w-40 bg-ink-muted/20 rounded animate-pulse" />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                {[1, 2, 3, 4, 5, 6].map((i) => (
                  <th key={i} className="h-12 bg-ink-muted/20 animate-pulse" />
                ))}
              </tr>
            </thead>
            <tbody>
              {[1, 2, 3, 4, 5].map((i) => (
                <tr key={i}>
                  {[1, 2, 3, 4, 5, 6].map((j) => (
                    <td key={j} className="h-16 bg-ink-muted/10 animate-pulse" />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const transactions = data?.data ?? [];
  const meta = data?.meta;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Transacciones</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Gestiona tus movimientos financieros
          </p>
        </div>
        <Link
          to="/transactions/new"
          className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nueva transacción
        </Link>
      </div>

      {/* Filters */}
      <form onSubmit={handleSearchSubmit} className="bg-paper-muted/50 rounded-xl p-4 border border-border dark:border-border-dark">
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-5">
          <div className="md:col-span-2">
            <label htmlFor="search" className="sr-only">Buscar</label>
            <div className="relative">
              <svg className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-ink-muted" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
              <input
                type="search"
                id="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Buscar por descripción, notas..."
                className="w-full pl-10 pr-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark placeholder-ink-muted dark:placeholder-ink-muted-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent"
              />
            </div>
          </div>

          <div>
            <label htmlFor="account_id" className="sr-only">Cuenta</label>
            <select
              id="account_id"
              value={filters.account_id || ''}
              onChange={(e) => handleFilterChange('account_id', e.target.value || undefined)}
              className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent"
            >
              <option value="">Todas las cuentas</option>
            </select>
          </div>

          <div>
            <label htmlFor="category_id" className="sr-only">Categoría</label>
            <select
              id="category_id"
              value={filters.category_id || ''}
              onChange={(e) => handleFilterChange('category_id', e.target.value || undefined)}
              className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent"
            >
              <option value="">Todas las categorías</option>
            </select>
          </div>

          <div className="flex gap-2">
            <input
              type="date"
              id="date_from"
              value={filters.date_from || ''}
              onChange={(e) => handleFilterChange('date_from', e.target.value || undefined)}
              className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent"
            />
            <input
              type="date"
              id="date_to"
              value={filters.date_to || ''}
              onChange={(e) => handleFilterChange('date_to', e.target.value || undefined)}
              className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent"
            />
          </div>
        </div>
      </form>

      {/* Table */}
      <div className="bg-paper-muted/50 rounded-xl border border-border dark:border-border-dark overflow-hidden">
        {isFetching && (
          <div className="h-1 bg-sky animate-pulse" aria-hidden="true" />
        )}
        <div className="overflow-x-auto">
          <table className="w-full" role="grid">
            <thead className="bg-paper-muted/30 dark:bg-paper-dark/30">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Fecha</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Descripción</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Categoría</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Cuenta</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Importe</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border dark:divide-border-dark">
              {transactions.map((tx) => (
                <tr key={tx.id} className="hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30 transition-colors">
                  <td className="px-4 py-3 text-sm text-ink dark:text-ink-dark whitespace-nowrap">
                    {formatDate(tx.date)}
                  </td>
                  <td className="px-4 py-3">
                    <Link
                      to={`/transactions/${tx.id}`}
                      className="font-medium text-ink dark:text-ink-dark hover:text-sky dark:hover:text-sky-dark-mode transition-colors truncate block"
                    >
                      {tx.description}
                    </Link>
                    {tx.notes && (
                      <p className="text-xs text-ink-muted dark:text-ink-muted-dark truncate mt-0.5">
                        {tx.notes}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {tx.category ? (
                      <span
                        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium"
                        style={{
                          backgroundColor: `${tx.category.color}20`,
                          color: tx.category.color,
                        }}
                      >
                        <span className="w-2 h-2 rounded-full" style={{ backgroundColor: tx.category.color }} />
                        {tx.category.name}
                      </span>
                    ) : (
                      <span className="text-xs text-ink-muted dark:text-ink-muted-dark">—</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-sm text-ink dark:text-ink-dark">
                    {tx.account.name}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-sm">
                    <span className={`${tx.type === 'income' ? 'text-mint dark:text-mint-dark-mode' : tx.type === 'expense' ? 'text-coral dark:text-coral-dark-mode' : 'text-ink dark:text-ink-dark'}`}>
                      {tx.type === 'income' ? '+' : tx.type === 'expense' ? '−' : ''}{formatCurrency(Math.abs(tx.amount))}
                    </span>
                    <span className={`ml-1 px-1.5 py-0.5 rounded text-xs ${tx.type === 'income' ? 'bg-mint-light text-mint' : tx.type === 'expense' ? 'bg-coral-light text-coral' : 'bg-amber-light text-amber'} dark:bg-opacity-20`}>
                      {tx.type === 'income' ? 'Ingreso' : tx.type === 'expense' ? 'Gasto' : 'Transferencia'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/transactions/${tx.id}`}
                      className="text-sm text-sky hover:underline"
                    >
                      Ver
                    </Link>
                  </td>
                </tr>
              ))}
              {transactions.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-12 text-center text-ink-muted dark:text-ink-muted-dark">
                    <p className="mb-2">No se encontraron transacciones</p>
                    <Link to="/transactions/new" className="text-sky hover:underline">
                      Crear la primera transacción
                    </Link>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {meta && meta.totalPages > 1 && (
          <div className="px-4 py-3 border-t border-border dark:border-border-dark flex items-center justify-between">
            <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
              Mostrando {((meta.page - 1) * meta.limit) + 1} - {Math.min(meta.page * meta.limit, meta.total)} de {meta.total}
            </p>
            <nav className="flex items-center gap-2" aria-label="Paginación">
              <button
                onClick={() => handlePageChange(meta.page - 1)}
                disabled={meta.page === 1}
                className="px-3 py-1.5 rounded-lg border border-border dark:border-border-dark text-sm text-ink dark:text-ink-dark hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50 disabled:opacity-50 disabled:cursor-not-allowed"
                aria-label="Página anterior"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                </svg>
              </button>
              {Array.from({ length: Math.min(meta.totalPages, 5) }, (_, i) => {
                let pageNum: number;
                if (meta.totalPages <= 5) {
                  pageNum = i + 1;
                } else if (meta.page <= 3) {
                  pageNum = i + 1;
                } else if (meta.page >= meta.totalPages - 2) {
                  pageNum = meta.totalPages - 4 + i;
                } else {
                  pageNum = meta.page - 2 + i;
                }
                return (
                  <button
                    key={pageNum}
                    onClick={() => handlePageChange(pageNum)}
                    className={`w-8 h-8 rounded-lg text-sm font-medium ${
                      pageNum === meta.page
                        ? 'bg-sky text-white'
                        : 'text-ink dark:text-ink-dark hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50'
                    }`}
                    aria-label={`Página ${pageNum}`}
                    aria-current={pageNum === meta.page ? 'page' : undefined}
                  >
                    {pageNum}
                  </button>
                );
              })}
              <button
                onClick={() => handlePageChange(meta.page + 1)}
                disabled={meta.page === meta.totalPages}
                className="px-3 py-1.5 rounded-lg border border-border dark:border-border-dark text-sm text-ink dark:text-ink-dark hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50 disabled:opacity-50 disabled:cursor-not-allowed"
                aria-label="Página siguiente"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                </svg>
              </button>
            </nav>
          </div>
        )}
      </div>
    </div>
  );
}