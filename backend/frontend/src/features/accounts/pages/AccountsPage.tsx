import { useState } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import {
  Amount,
  Button,
  Dialog,
  EmptyState,
  MoneyInput,
  Skeleton,
  Toast,
  type ToastVariant,
} from '../../../components/ui';
import { cn } from '../../../lib/cn';

type Account = components['schemas']['AccountOut'];
type AccountCreate = components['schemas']['AccountCreate'];
type AccountUpdate = components['schemas']['AccountUpdate'];
type AccountListResponse = components['schemas']['AccountListResponse'];

const ACCOUNT_TYPES = [
  { value: 'checking', label: 'Cuenta corriente' },
  { value: 'savings', label: 'Cuenta de ahorros' },
  { value: 'credit', label: 'Tarjeta de crédito' },
  { value: 'cash', label: 'Efectivo' },
] as const;

type AccountType = (typeof ACCOUNT_TYPES)[number]['value'];

const CURRENCIES = ['EUR', 'USD', 'GBP', 'MXN', 'COP', 'ARS', 'CLP', 'PEN', 'JPY'] as const;

const accountFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'El nombre es obligatorio')
    .max(100, 'El nombre no puede superar los 100 caracteres'),
  type: z.enum(['checking', 'savings', 'credit', 'cash']),
  currency: z.string().regex(/^[A-Z]{3}$/, 'Selecciona una moneda válida'),
  opening_balance_minor: z.number().int('El saldo debe ser un importe válido').nullable(),
});

type AccountFormValues = z.infer<typeof accountFormSchema>;

type ToastState = {
  variant: ToastVariant;
  title: string;
  message: string;
};

function getAccountTypeLabel(type: string): string {
  return ACCOUNT_TYPES.find(item => item.value === type)?.label ?? type;
}

function getFormDefaults(account: Account | null): AccountFormValues {
  const accountType = ACCOUNT_TYPES.some(item => item.value === account?.type)
    ? (account?.type as AccountType)
    : 'checking';

  return {
    name: account?.name ?? '',
    type: accountType,
    currency: account?.currency ?? 'EUR',
    opening_balance_minor: account?.opening_balance_minor ?? 0,
  };
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('es-ES', { dateStyle: 'medium' }).format(date);
}

function getFieldClassName(hasError: boolean): string {
  return cn(
    'w-full rounded-lg border bg-paper px-4 py-2.5 text-ink placeholder-ink-muted transition-colors focus:outline-none focus:ring-2 dark:bg-paper-dark dark:text-ink-dark dark:placeholder-ink-muted-dark',
    hasError
      ? 'border-coral focus:ring-coral dark:border-coral-dark-mode'
      : 'border-border focus:border-transparent focus:ring-sky dark:border-border-dark'
  );
}

interface AccountFormDialogProps {
  account: Account | null;
  onClose: () => void;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onSubmit: (payload: AccountCreate) => Promise<void>;
}

function AccountFormDialog({ account, onClose, onSubmit }: AccountFormDialogProps) {
  const [submitError, setSubmitError] = useState<string | null>(null);
  const isEditing = account !== null;

  const {
    register,
    handleSubmit,
    control,
    formState: { errors, isSubmitting },
  } = useForm<AccountFormValues>({
    resolver: zodResolver(accountFormSchema),
    defaultValues: getFormDefaults(account),
  });

  const currency = useWatch({ control, name: 'currency' }) ?? 'EUR';
  const currencyOptions: readonly string[] = (CURRENCIES as readonly string[]).includes(currency)
    ? CURRENCIES
    : [currency, ...CURRENCIES];

  async function handleFormSubmit(values: AccountFormValues) {
    setSubmitError(null);
    try {
      await onSubmit({
        name: values.name.trim(),
        type: values.type,
        currency: values.currency,
        opening_balance_minor: values.opening_balance_minor ?? 0,
      });
    } catch (err) {
      setSubmitError(
        isApiError(err) ? getErrorMessage(err) : 'No se pudo guardar la cuenta. Inténtalo de nuevo.'
      );
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={isEditing ? 'Editar cuenta' : 'Nueva cuenta'}
      description={
        isEditing
          ? 'Actualiza los datos de la cuenta seleccionada.'
          : 'Añade una cuenta para registrar tus movimientos.'
      }
    >
      <form onSubmit={handleSubmit(handleFormSubmit)} className="space-y-4" noValidate>
        {submitError && (
          <div
            role="alert"
            className="rounded-lg border border-coral bg-coral-light p-3 text-sm text-coral-dark dark:border-coral-dark-mode dark:bg-coral-dark/20 dark:text-coral-dark-mode"
          >
            {submitError}
          </div>
        )}

        <div>
          <label
            htmlFor="account-name"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Nombre
          </label>
          <input
            id="account-name"
            type="text"
            autoComplete="off"
            placeholder="Mi cuenta principal"
            aria-invalid={errors.name ? 'true' : undefined}
            aria-describedby={errors.name ? 'account-name-error' : undefined}
            {...register('name')}
            className={getFieldClassName(Boolean(errors.name))}
          />
          {errors.name?.message && (
            <p
              id="account-name-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.name.message}
            </p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="account-type"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Tipo
            </label>
            <select
              id="account-type"
              aria-invalid={errors.type ? 'true' : undefined}
              aria-describedby={errors.type ? 'account-type-error' : undefined}
              {...register('type')}
              className={getFieldClassName(Boolean(errors.type))}
            >
              {ACCOUNT_TYPES.map(item => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            {errors.type?.message && (
              <p
                id="account-type-error"
                role="alert"
                className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
              >
                {errors.type.message}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="account-currency"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Moneda
            </label>
            <select
              id="account-currency"
              aria-invalid={errors.currency ? 'true' : undefined}
              aria-describedby={errors.currency ? 'account-currency-error' : undefined}
              {...register('currency')}
              className={getFieldClassName(Boolean(errors.currency))}
            >
              {currencyOptions.map(code => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
            {errors.currency?.message && (
              <p
                id="account-currency-error"
                role="alert"
                className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
              >
                {errors.currency.message}
              </p>
            )}
          </div>
        </div>

        <Controller
          control={control}
          name="opening_balance_minor"
          render={({ field, fieldState }) => (
            <MoneyInput
              id="account-opening-balance"
              name={field.name}
              ref={field.ref}
              valueMinor={field.value}
              onChangeMinor={field.onChange}
              onBlur={field.onBlur}
              currency={currency}
              label="Saldo inicial"
              hint="Déjalo vacío si la cuenta empieza en 0."
              error={fieldState.error?.message}
            />
          )}
        />

        <div className="flex flex-col-reverse gap-3 pt-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancelar
          </Button>
          <Button type="submit" isLoading={isSubmitting}>
            {isEditing ? 'Guardar cambios' : 'Crear cuenta'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/**
 * Accounts Page - Lists accounts with their current balance and provides
 * dialogs to create, edit and archive accounts.
 */
export default function AccountsPage() {
  const queryClient = useQueryClient();
  const [showArchived, setShowArchived] = useState(false);
  const [formTarget, setFormTarget] = useState<Account | 'new' | null>(null);
  const [archivingAccount, setArchivingAccount] = useState<Account | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: queryKeys.accounts.all({ include_archived: showArchived }),
    queryFn: () =>
      api.get<AccountListResponse>('/api/accounts', { include_archived: showArchived }),
    staleTime: 30_000,
  });

  const createMutation = useMutation({
    mutationFn: (payload: AccountCreate) => api.post<Account>('/api/accounts', payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() }),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: AccountUpdate }) =>
      api.patch<Account>(`/api/accounts/${id}`, payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() }),
  });

  const archiveMutation = useMutation({
    mutationFn: (id: string) => api.patch<void>(`/api/accounts/${id}/archive`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() }),
  });

  const accounts = data?.accounts ?? [];

  async function handleFormSubmit(payload: AccountCreate) {
    if (formTarget && formTarget !== 'new') {
      await updateMutation.mutateAsync({ id: formTarget.id, payload });
      setFormTarget(null);
      setToast({
        variant: 'success',
        title: 'Cuenta actualizada',
        message: `Los cambios de "${payload.name}" se guardaron correctamente.`,
      });
      return;
    }

    await createMutation.mutateAsync(payload);
    setFormTarget(null);
    setToast({
      variant: 'success',
      title: 'Cuenta creada',
      message: `"${payload.name}" se añadió a tus cuentas.`,
    });
  }

  function openArchiveDialog(account: Account) {
    setArchiveError(null);
    setArchivingAccount(account);
  }

  function closeArchiveDialog() {
    if (archiveMutation.isPending) return;
    setArchivingAccount(null);
    setArchiveError(null);
  }

  async function handleArchive() {
    if (!archivingAccount) return;
    setArchiveError(null);
    try {
      const archivedName = archivingAccount.name;
      await archiveMutation.mutateAsync(archivingAccount.id);
      setArchivingAccount(null);
      setToast({
        variant: 'success',
        title: 'Cuenta archivada',
        message: `"${archivedName}" dejará de aparecer entre las cuentas activas.`,
      });
    } catch (err) {
      setArchiveError(
        isApiError(err)
          ? getErrorMessage(err)
          : 'No se pudo archivar la cuenta. Inténtalo de nuevo.'
      );
    }
  }

  const loadErrorMessage = isError
    ? isApiError(error)
      ? getErrorMessage(error)
      : 'No se pudieron cargar las cuentas.'
    : null;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Cuentas</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Gestiona tus cuentas y consulta su saldo actual
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            aria-pressed={showArchived}
            onClick={() => setShowArchived(current => !current)}
          >
            {showArchived ? 'Ocultar archivadas' : 'Mostrar archivadas'}
          </Button>
          <Button onClick={() => setFormTarget('new')}>
            <svg
              className="h-4 w-4"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M12 4v16m8-8H4"
              />
            </svg>
            Nueva cuenta
          </Button>
        </div>
      </header>

      {isLoading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-busy="true">
          {[0, 1, 2].map(index => (
            <div
              key={index}
              className="rounded-xl border border-border bg-paper p-5 dark:border-border-dark dark:bg-paper-dark"
            >
              <div className="mb-4 flex items-center gap-3">
                <Skeleton variant="circular" className="h-12 w-12" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="w-2/3" />
                  <Skeleton className="h-3 w-1/3" />
                </div>
              </div>
              <Skeleton className="mb-2 h-3 w-24" />
              <Skeleton className="h-8 w-1/2" />
            </div>
          ))}
        </div>
      ) : loadErrorMessage ? (
        <div
          role="alert"
          className="rounded-xl border border-coral bg-coral-light p-6 text-center dark:border-coral-dark-mode dark:bg-coral-dark/20"
        >
          <p className="text-sm text-coral-dark dark:text-coral-dark-mode">{loadErrorMessage}</p>
          <Button variant="secondary" size="sm" className="mt-4" onClick={() => void refetch()}>
            Reintentar
          </Button>
        </div>
      ) : accounts.length === 0 ? (
        <EmptyState
          title={showArchived ? 'No hay cuentas' : 'No hay cuentas aún'}
          description={
            showArchived
              ? 'Crea una cuenta nueva para empezar a registrar tus movimientos.'
              : 'Añade tu primera cuenta para empezar a gestionar tus finanzas.'
          }
          icon={
            <svg
              className="h-6 w-6"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 10h18M5 6h14a2 2 0 012 2v10a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2zm9 8h3"
              />
            </svg>
          }
          action={<Button onClick={() => setFormTarget('new')}>Crear primera cuenta</Button>}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {accounts.map(account => {
            const isArchived = account.archived_at !== null;

            return (
              <article
                key={account.id}
                className={cn(
                  'flex flex-col rounded-xl border border-border bg-paper p-5 shadow-sm dark:border-border-dark dark:bg-paper-dark',
                  isArchived && 'opacity-75'
                )}
              >
                <div className="mb-4 flex items-start justify-between gap-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <div
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-light text-sky dark:bg-sky-dark/20 dark:text-sky-dark-mode"
                      aria-hidden="true"
                    >
                      <svg
                        className="h-5 w-5"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d="M3 10h18M5 6h14a2 2 0 012 2v10a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2zm9 8h3"
                        />
                      </svg>
                    </div>
                    <div className="min-w-0">
                      <h2 className="truncate font-semibold text-ink dark:text-ink-dark">
                        {account.name}
                      </h2>
                      <p className="text-xs text-ink-muted dark:text-ink-muted-dark">
                        {getAccountTypeLabel(account.type)} · {account.currency}
                      </p>
                    </div>
                  </div>
                  <span
                    className={cn(
                      'inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-xs font-medium',
                      isArchived
                        ? 'bg-paper-muted text-ink-muted dark:bg-paper-muted-dark dark:text-ink-muted-dark'
                        : 'bg-mint-light text-mint-dark dark:bg-mint-dark/20 dark:text-mint-dark-mode'
                    )}
                  >
                    {isArchived ? 'Archivada' : 'Activa'}
                  </span>
                </div>

                <div className="mb-4">
                  <p className="text-xs uppercase tracking-wide text-ink-muted dark:text-ink-muted-dark">
                    Saldo actual
                  </p>
                  <Amount
                    amountMinor={account.current_balance_minor}
                    currency={account.currency}
                    className="text-2xl font-semibold"
                  />
                </div>

                <div className="mt-auto flex items-center gap-2 border-t border-border pt-3 dark:border-border-dark">
                  {isArchived ? (
                    <p className="text-xs text-ink-muted dark:text-ink-muted-dark">
                      Archivada el {formatDate(account.archived_at ?? '')}
                    </p>
                  ) : (
                    <>
                      <Button variant="secondary" size="sm" onClick={() => setFormTarget(account)}>
                        Editar
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="text-coral hover:bg-coral-light dark:text-coral-dark-mode dark:hover:bg-coral-dark/20"
                        onClick={() => openArchiveDialog(account)}
                      >
                        Archivar
                      </Button>
                    </>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {formTarget && (
        <AccountFormDialog
          key={formTarget === 'new' ? 'create' : formTarget.id}
          account={formTarget === 'new' ? null : formTarget}
          onClose={() => setFormTarget(null)}
          onSubmit={handleFormSubmit}
        />
      )}

      {archivingAccount && (
        <Dialog
          open
          onClose={closeArchiveDialog}
          title="Archivar cuenta"
          description={`La cuenta "${archivingAccount.name}" conservará su historial, pero dejará de aparecer entre las cuentas activas.`}
          footer={
            <>
              <Button
                variant="secondary"
                onClick={closeArchiveDialog}
                disabled={archiveMutation.isPending}
              >
                Cancelar
              </Button>
              <Button
                variant="danger"
                onClick={handleArchive}
                isLoading={archiveMutation.isPending}
              >
                Archivar cuenta
              </Button>
            </>
          }
        >
          {archiveError && (
            <div
              role="alert"
              className="rounded-lg border border-coral bg-coral-light p-3 text-sm text-coral-dark dark:border-coral-dark-mode dark:bg-coral-dark/20 dark:text-coral-dark-mode"
            >
              {archiveError}
            </div>
          )}
        </Dialog>
      )}

      {toast && (
        <div className="fixed bottom-4 right-4 z-50 w-[calc(100%-2rem)] max-w-sm">
          <Toast variant={toast.variant} title={toast.title} onDismiss={() => setToast(null)}>
            {toast.message}
          </Toast>
        </div>
      )}
    </div>
  );
}
