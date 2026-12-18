import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface Account {
  id: string;
  name: string;
  type: string;
  balance: number;
  currency: string;
  institution?: string;
  iban?: string;
  is_active: boolean;
  created_at: string;
}

interface AccountForm {
  name: string;
  type: string;
  balance: number;
  currency: string;
  institution?: string;
  iban?: string;
}

/**
 * Accounts Page - Manage financial accounts.
 */
export default function AccountsPage() {
  const queryClient = useQueryClient();

  const { data: accounts, isLoading } = useQuery({
    queryKey: queryKeys.accounts.all(),
    queryFn: async () => {
      const response = await api.get('/api/accounts');
      return response as Account[];
    },
    staleTime: 30_000,
  });

  const createMutation = useMutation({
    mutationFn: (data: AccountForm) => api.post('/api/accounts', data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.delete(`/api/accounts/${id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });

  const [showForm, setShowForm] = useState(false);
  const [formData, setFormData] = useState<AccountForm>({
    name: '',
    type: 'checking',
    balance: 0,
    currency: 'EUR',
    institution: '',
    iban: '',
  });

  function formatCurrency(amount: number, currency = 'EUR'): string {
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
    }).format(amount);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    createMutation.mutate(formData);
    setShowForm(false);
    setFormData({ name: '', type: 'checking', balance: 0, currency: 'EUR', institution: '', iban: '' });
  }

  async function handleDelete(id: string) {
    if (confirm('¿Estás seguro de que quieres eliminar esta cuenta?')) {
      deleteMutation.mutate(id);
    }
  }

  const accountTypes = [
    { value: 'checking', label: 'Cuenta corriente' },
    { value: 'savings', label: 'Cuenta de ahorros' },
    { value: 'credit', label: 'Tarjeta de crédito' },
    { value: 'investment', label: 'Inversión' },
    { value: 'cash', label: 'Efectivo' },
    { value: 'other', label: 'Otro' },
  ];

  const currencies = ['EUR', 'USD', 'GBP', 'MXN', 'COP', 'ARS', 'CLP', 'PEN'];

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-center justify-between">
          <div className="h-8 w-48 bg-ink-muted/20 rounded animate-pulse" />
          <div className="h-10 w-40 bg-ink-muted/20 rounded animate-pulse" />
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
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Cuentas</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Gestiona tus cuentas bancarias y financieras
          </p>
        </div>
        <button
          onClick={() => setShowForm(true)}
          className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nueva cuenta
        </button>
      </div>

      {/* Accounts Grid */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {accounts?.map((account) => (
          <article
            key={account.id}
            className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark hover:border-sky/50 dark:hover:border-sky-dark/50 transition-colors"
          >
            <div className="flex items-start justify-between mb-4">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-xl bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
                  <svg className="w-6 h-6 text-sky dark:text-sky-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" />
                  </svg>
                </div>
                <div>
                  <h3 className="font-semibold text-ink dark:text-ink-dark">{account.name}</h3>
                  <p className="text-xs text-ink-muted dark:text-ink-muted-dark capitalize">{account.type}</p>
                </div>
              </div>
              <span className={`px-2 py-0.5 rounded text-xs font-medium ${
                account.is_active ? 'bg-mint-light text-mint' : 'bg-ink-muted text-ink-muted'
              } dark:bg-opacity-20`}>
                {account.is_active ? 'Activa' : 'Inactiva'}
              </span>
            </div>

            <div className="mb-4">
              <p className="text-2xl font-mono font-semibold text-ink dark:text-ink-dark">
                {formatCurrency(account.balance, account.currency)}
              </p>
            </div>

            {(account.institution || account.iban) && (
              <div className="text-xs text-ink-muted dark:text-ink-muted-dark space-y-1 mb-4">
                {account.institution && (
                  <p>Institución: <span className="text-ink dark:text-ink-dark">{account.institution}</span></p>
                )}
                {account.iban && (
                  <p>IBAN: <span className="text-ink dark:text-ink-dark font-mono">{account.iban}</span></p>
                )}
              </div>
            )}

            <div className="flex items-center justify-between pt-3 border-t border-border dark:border-border-dark">
              <Link
                to={`/accounts/${account.id}`}
                className="text-sm text-sky hover:underline"
              >
                Ver detalle
              </Link>
              <button
                onClick={() => handleDelete(account.id)}
                disabled={deleteMutation.isPending}
                className="text-sm text-coral hover:underline disabled:opacity-50"
              >
                Eliminar
              </button>
            </div>
          </article>
        ))}

        {(!accounts || accounts.length === 0) && (
          <div className="md:col-span-2 lg:col-span-3 bg-paper-muted/50 rounded-xl p-12 border border-border dark:border-border-dark text-center">
            <svg className="w-16 h-16 mx-auto text-ink-muted/50 mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" />
            </svg>
            <h3 className="text-lg font-semibold text-ink dark:text-ink-dark mb-2">No hay cuentas aún</h3>
            <p className="text-ink-muted dark:text-ink-muted-dark mb-4">Añade tu primera cuenta para empezar a gestionar tus finanzas</p>
            <button
              onClick={() => setShowForm(true)}
              className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
              </svg>
              Añadir cuenta
            </button>
          </div>
        )}
      </div>

      {/* Create Account Modal */}
      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={() => setShowForm(false)}>
          <div className="bg-paper dark:bg-paper-dark rounded-xl p-6 w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-xl font-semibold text-ink dark:text-ink-dark mb-4">Nueva cuenta</h2>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label htmlFor="name" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                  Nombre *
                </label>
                <input
                  type="text"
                  id="name"
                  required
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                  placeholder="Mi cuenta principal"
                />
              </div>

              <div>
                <label htmlFor="type" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                  Tipo *
                </label>
                <select
                  id="type"
                  value={formData.type}
                  onChange={(e) => setFormData({ ...formData, type: e.target.value })}
                  className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                >
                  {accountTypes.map((t) => (
                    <option key={t.value} value={t.value}>{t.label}</option>
                  ))}
                </select>
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <div>
                  <label htmlFor="balance" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                    Balance inicial *
                  </label>
                  <input
                    type="number"
                    id="balance"
                    step="0.01"
                    required
                    value={formData.balance}
                    onChange={(e) => setFormData({ ...formData, balance: parseFloat(e.target.value) || 0 })}
                    className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                  />
                </div>
                <div>
                  <label htmlFor="currency" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                    Moneda *
                  </label>
                  <select
                    id="currency"
                    value={formData.currency}
                    onChange={(e) => setFormData({ ...formData, currency: e.target.value })}
                    className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                  >
                    {currencies.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="institution" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                  Institución
                </label>
                <input
                  type="text"
                  id="institution"
                  value={formData.institution}
                  onChange={(e) => setFormData({ ...formData, institution: e.target.value })}
                  className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                  placeholder="Banco Santander"
                />
              </div>

              <div>
                <label htmlFor="iban" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                  IBAN
                </label>
                <input
                  type="text"
                  id="iban"
                  value={formData.iban}
                  onChange={(e) => setFormData({ ...formData, iban: e.target.value })}
                  className="w-full px-4 py-2.5 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark focus:outline-none focus:ring-2 focus:ring-sky"
                  placeholder="ESXX XXXX XXXX XXXX XXXX"
                />
              </div>

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowForm(false)}
                  className="flex-1 px-4 py-2.5 rounded-lg border border-border dark:border-border-dark text-ink dark:text-ink-dark hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={createMutation.isPending}
                  className="flex-1 px-4 py-2.5 rounded-lg bg-sky text-white hover:bg-sky-dark disabled:opacity-50"
                >
                  {createMutation.isPending ? 'Creando...' : 'Crear cuenta'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    import { useState } from 'react';

  );
}