import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent, UIEvent } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryKey,
} from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import { useSearchParams } from 'react-router';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import {
  Amount,
  Button,
  CategorySelect,
  Dialog,
  EmptyState,
  MoneyInput,
  Skeleton,
  Toast,
  type ToastVariant,
} from '../../../components/ui';
import { useMediaQuery } from '../../../hooks/useMediaQuery';
import { cn } from '../../../lib/cn';

type Transaction = components['schemas']['TransactionOut'];
type TransactionCreate = components['schemas']['TransactionCreate'];
type TransactionUpdate = components['schemas']['TransactionUpdate'];
type TransferCreate =
  components['schemas']['finance__modules__transactions__router__TransferCreate'];
type TransactionListResponse = components['schemas']['TransactionListResponse'];
type Account = components['schemas']['AccountOut'];
type AccountListResponse = components['schemas']['AccountListResponse'];
type CategoryTree = components['schemas']['CategoryTreeOut'];

interface TransactionFilters {
  account_id?: string;
  category_id?: string;
  from_date?: string;
  to_date?: string;
  q?: string;
  uncategorized?: boolean;
}

interface CategoryOption {
  id: string;
  label: string;
}

type ToastState = {
  variant: ToastVariant;
  title: string;
  message: string;
};

const transactionFormSchema = z
  .object({
    account_id: z.string().min(1, 'Selecciona una cuenta'),
    booked_on: z.string().min(1, 'La fecha es obligatoria'),
    amount_minor: z.number().int('El importe debe ser un número válido').nullable(),
    description: z
      .string()
      .trim()
      .min(1, 'La descripción es obligatoria')
      .max(500, 'La descripción no puede superar los 500 caracteres'),
    category_id: z.string().nullable(),
    notes: z.string().max(2000, 'Las notas no pueden superar los 2000 caracteres').nullable(),
  })
  .refine(values => values.amount_minor !== null, {
    message: 'El importe es obligatorio',
    path: ['amount_minor'],
  });

type TransactionFormValues = z.infer<typeof transactionFormSchema>;

type TransactionFormPayload =
  { id: null; values: TransactionCreate } | { id: string; values: TransactionUpdate };

const transferFormSchema = z
  .object({
    from_account_id: z.string().min(1, 'Selecciona la cuenta origen'),
    to_account_id: z.string().min(1, 'Selecciona la cuenta destino'),
    booked_on: z.string().min(1, 'La fecha es obligatoria'),
    from_amount_minor: z.number().int('El importe debe ser un número válido').nullable(),
    to_amount_minor: z.number().int('El importe debe ser un número válido').nullable(),
    description: z
      .string()
      .trim()
      .min(1, 'La descripción es obligatoria')
      .max(500, 'La descripción no puede superar los 500 caracteres'),
    category_id: z.string().nullable(),
    notes: z.string().max(2000, 'Las notas no pueden superar los 2000 caracteres').nullable(),
  })
  .refine(values => values.from_amount_minor !== null && values.from_amount_minor > 0, {
    message: 'El importe debe ser mayor que cero',
    path: ['from_amount_minor'],
  })
  .refine(values => values.to_amount_minor === null || values.to_amount_minor > 0, {
    message: 'El importe recibido debe ser mayor que cero',
    path: ['to_amount_minor'],
  })
  .refine(
    values =>
      !values.from_account_id ||
      !values.to_account_id ||
      values.from_account_id !== values.to_account_id,
    {
      message: 'La cuenta destino debe ser diferente a la cuenta origen',
      path: ['to_account_id'],
    }
  );

type TransferFormValues = z.infer<typeof transferFormSchema>;

interface CategoryMutationVariables {
  id: string;
  category_id: string | null;
}

interface CategoryMutationContext {
  previous?: InfiniteData<TransactionListResponse>;
  queryKey: QueryKey;
}

const PAGE_SIZE = 25;
const ROW_HEIGHT = 76;
const MOBILE_CARD_HEIGHT = 104;
const MAX_LIST_HEIGHT = 600;
const LOAD_MORE_THRESHOLD = 240;

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function getTransactionFormDefaults(
  transaction: Transaction | null,
  accounts: Account[]
): TransactionFormValues {
  return {
    account_id: transaction?.account_id ?? accounts[0]?.id ?? '',
    booked_on: transaction?.booked_on ?? todayIsoDate(),
    amount_minor: transaction?.amount_minor ?? null,
    description: transaction?.description ?? '',
    category_id: transaction?.category_id ?? null,
    notes: transaction?.notes ?? '',
  };
}

function getTransferFormDefaults(accounts: Account[]): TransferFormValues {
  const activeAccounts = accounts.filter(account => account.archived_at === null);
  const availableAccounts = activeAccounts.length > 0 ? activeAccounts : accounts;

  return {
    from_account_id: availableAccounts[0]?.id ?? '',
    to_account_id: availableAccounts[1]?.id ?? '',
    booked_on: todayIsoDate(),
    from_amount_minor: null,
    to_amount_minor: null,
    description: '',
    category_id: null,
    notes: '',
  };
}

function getFieldClassName(hasError: boolean): string {
  return cn(
    'w-full rounded-lg border bg-paper px-4 py-2.5 text-ink placeholder-ink-muted transition-colors focus:outline-none focus:ring-2 dark:bg-paper-dark dark:text-ink-dark dark:placeholder-ink-muted-dark',
    hasError
      ? 'border-coral focus:ring-coral dark:border-coral-dark-mode'
      : 'border-border focus:border-transparent focus:ring-sky dark:border-border-dark'
  );
}

function replaceTransactionInPages(
  data: InfiniteData<TransactionListResponse> | undefined,
  transactionId: string,
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  update: (transaction: Transaction) => Transaction
): InfiniteData<TransactionListResponse> | undefined {
  if (!data) return data;

  return {
    ...data,
    pages: data.pages.map(page => ({
      ...page,
      transactions: page.transactions.map(transaction =>
        transaction.id === transactionId ? update(transaction) : transaction
      ),
    })),
  };
}

function readFilters(searchParams: URLSearchParams): TransactionFilters {
  const filters: TransactionFilters = {};

  const q = searchParams.get('q')?.trim();
  if (q) filters.q = q;

  const accountId = searchParams.get('account_id');
  if (accountId) filters.account_id = accountId;

  const categoryId = searchParams.get('category_id');
  if (categoryId) filters.category_id = categoryId;

  const fromDate = searchParams.get('from_date');
  if (fromDate) filters.from_date = fromDate;

  const toDate = searchParams.get('to_date');
  if (toDate) filters.to_date = toDate;

  if (searchParams.get('uncategorized') === 'true') filters.uncategorized = true;

  return filters;
}

function flattenCategories(
  categories: CategoryTree[],
  ancestors: string[] = []
): { options: CategoryOption[]; namesById: Map<string, string> } {
  const options: CategoryOption[] = [];
  const namesById = new Map<string, string>();

  for (const category of categories) {
    const path = [...ancestors, category.name];
    namesById.set(category.id, category.name);
    options.push({
      id: category.id,
      label: path.join(' / '),
    });
    if (category.children.length > 0) {
      const nested = flattenCategories(category.children, path);
      options.push(...nested.options);
      nested.namesById.forEach((name, id) => namesById.set(id, name));
    }
  }

  return { options, namesById };
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('es-ES', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

const fieldClassName =
  'w-full rounded-lg border border-border bg-paper px-3 py-2.5 text-sm text-ink placeholder-ink-muted transition-colors focus:border-transparent focus:outline-none focus:ring-2 focus:ring-sky dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark dark:placeholder-ink-muted-dark';

interface TransactionRowProps {
  transaction: Transaction;
  accountName: string;
  categoryOptions: CategoryOption[];
  currency: string;
  isCategorySaving: boolean;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onCategoryChange: (categoryId: string | null) => void;
  onEdit: () => void;
}

function TransactionRow({
  transaction,
  accountName,
  categoryOptions,
  currency,
  isCategorySaving,
  onCategoryChange,
  onEdit,
}: TransactionRowProps) {
  const isTransfer = transaction.transfer_id !== null;

  return (
    <article
      data-testid="transaction-row"
      className="grid h-full grid-cols-[minmax(0,1fr)_auto_auto] grid-rows-[auto_auto] items-center gap-x-2 gap-y-2 rounded-xl border border-border bg-paper px-3.5 py-2.5 text-sm transition-colors hover:bg-paper-muted/50 md:h-[76px] md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem_2rem] md:grid-rows-1 md:gap-3 md:rounded-none md:border-0 md:border-b md:px-4 md:py-0 dark:border-border-dark dark:bg-paper-dark dark:hover:bg-paper-muted-dark/30"
    >
      <div className="col-start-1 row-start-2 flex min-w-0 items-center gap-1.5 text-xs text-ink-muted md:col-start-1 md:row-start-1 md:text-sm dark:text-ink-muted-dark">
        <time dateTime={transaction.booked_on} className="whitespace-nowrap">
          {formatDate(transaction.booked_on)}
        </time>
        <span className="truncate md:hidden">· {accountName}</span>
      </div>

      <div className="col-start-1 row-start-1 min-w-0 md:col-start-2">
        <div className="flex min-w-0 items-center gap-2">
          <p className="truncate font-medium text-ink dark:text-ink-dark">
            {transaction.description}
          </p>
          {isTransfer && (
            <span className="shrink-0 rounded bg-amber-light px-1.5 py-0.5 text-[10px] font-medium text-amber-dark dark:bg-amber-dark/20 dark:text-amber-dark-mode">
              Transferencia
            </span>
          )}
        </div>
        {transaction.notes && (
          <p className="hidden h-4 truncate text-xs text-ink-muted md:block dark:text-ink-muted-dark">
            {transaction.notes}
          </p>
        )}
      </div>

      <div className="col-span-2 col-start-2 row-start-2 min-w-0 justify-self-end md:col-span-1 md:col-start-3 md:row-start-1 md:justify-self-stretch">
        <select
          aria-label={`Categoría de ${transaction.description}`}
          value={transaction.category_id ?? ''}
          onChange={event => onCategoryChange(event.target.value || null)}
          disabled={isCategorySaving}
          className="w-full max-w-[9.5rem] cursor-pointer truncate rounded-full border border-transparent bg-paper-muted px-2 py-0.5 text-xs text-ink-muted transition-colors hover:border-border focus:border-transparent focus:outline-none focus:ring-2 focus:ring-sky disabled:cursor-wait disabled:opacity-60 dark:bg-paper-muted-dark dark:text-ink-muted-dark dark:hover:border-border-dark"
        >
          <option value="">Sin categorizar</option>
          {categoryOptions.map(option => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
        </select>
      </div>

      <div className="hidden min-w-0 md:col-start-4 md:row-start-1 md:block">
        <p className="truncate text-sm text-ink-muted dark:text-ink-muted-dark">{accountName}</p>
      </div>

      <div className="col-start-2 row-start-1 justify-self-end md:col-start-5">
        <Amount
          amountMinor={transaction.amount_minor}
          currency={currency}
          className="whitespace-nowrap text-sm"
        />
      </div>

      <div className="col-start-3 row-start-1 justify-self-end md:col-start-6">
        <Button
          variant="ghost"
          size="sm"
          className="px-2"
          aria-label={`Editar ${transaction.description}`}
          onClick={onEdit}
        >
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
              d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"
            />
          </svg>
        </Button>
      </div>
    </article>
  );
}

interface TransactionFormDialogProps {
  transaction: Transaction | null;
  accounts: Account[];
  categories: CategoryTree[];
  onClose: () => void;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onSubmit: (payload: TransactionFormPayload) => Promise<void>;
}

function TransactionFormDialog({
  transaction,
  accounts,
  categories,
  onClose,
  onSubmit,
}: TransactionFormDialogProps) {
  const [submitError, setSubmitError] = useState<string | null>(null);
  const isEditing = transaction !== null;

  const {
    register,
    handleSubmit,
    control,
    formState: { errors, isSubmitting },
  } = useForm<TransactionFormValues>({
    resolver: zodResolver(transactionFormSchema),
    defaultValues: getTransactionFormDefaults(transaction, accounts),
  });

  const accountId = useWatch({ control, name: 'account_id' });
  const selectedAccount = accounts.find(account => account.id === accountId);
  const currency = selectedAccount?.currency ?? 'EUR';

  async function handleFormSubmit(values: TransactionFormValues) {
    setSubmitError(null);
    const notes = values.notes?.trim() ? values.notes.trim() : null;

    try {
      if (transaction) {
        await onSubmit({
          id: transaction.id,
          values: {
            booked_on: values.booked_on,
            amount_minor: values.amount_minor ?? 0,
            description: values.description.trim(),
            category_id: values.category_id,
            notes,
          },
        });
      } else {
        await onSubmit({
          id: null,
          values: {
            account_id: values.account_id,
            booked_on: values.booked_on,
            amount_minor: values.amount_minor ?? 0,
            description: values.description.trim(),
            category_id: values.category_id,
            notes,
          },
        });
      }
    } catch (err) {
      setSubmitError(
        isApiError(err)
          ? getErrorMessage(err)
          : 'No se pudo guardar la transacción. Inténtalo de nuevo.'
      );
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={isEditing ? 'Editar transacción' : 'Nueva transacción'}
      description={
        isEditing
          ? 'Actualiza los datos del movimiento seleccionado.'
          : 'Registra un ingreso o gasto en una de tus cuentas.'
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
            htmlFor="transaction-account"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Cuenta
          </label>
          <select
            id="transaction-account"
            disabled={isEditing}
            aria-invalid={errors.account_id ? 'true' : undefined}
            aria-describedby={errors.account_id ? 'transaction-account-error' : undefined}
            {...register('account_id')}
            className={getFieldClassName(Boolean(errors.account_id))}
          >
            <option value="">Selecciona una cuenta</option>
            {accounts.map(account => (
              <option key={account.id} value={account.id}>
                {account.name}
                {account.archived_at ? ' (archivada)' : ''}
              </option>
            ))}
          </select>
          {isEditing && (
            <p className="mt-1 text-xs text-ink-muted dark:text-ink-muted-dark">
              La cuenta no se puede cambiar al editar una transacción.
            </p>
          )}
          {errors.account_id?.message && (
            <p
              id="transaction-account-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.account_id.message}
            </p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="transaction-booked-on"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Fecha
            </label>
            <input
              id="transaction-booked-on"
              type="date"
              aria-invalid={errors.booked_on ? 'true' : undefined}
              aria-describedby={errors.booked_on ? 'transaction-booked-on-error' : undefined}
              {...register('booked_on')}
              className={getFieldClassName(Boolean(errors.booked_on))}
            />
            {errors.booked_on?.message && (
              <p
                id="transaction-booked-on-error"
                role="alert"
                className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
              >
                {errors.booked_on.message}
              </p>
            )}
          </div>

          <Controller
            control={control}
            name="amount_minor"
            render={({ field, fieldState }) => (
              <MoneyInput
                id="transaction-amount"
                name={field.name}
                ref={field.ref}
                valueMinor={field.value}
                onChangeMinor={field.onChange}
                onBlur={field.onBlur}
                currency={currency}
                label="Importe"
                hint="Usa un importe negativo para gastos y positivo para ingresos."
                error={fieldState.error?.message}
              />
            )}
          />
        </div>

        <div>
          <label
            htmlFor="transaction-description"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Descripción
          </label>
          <input
            id="transaction-description"
            type="text"
            autoComplete="off"
            placeholder="Compra en el supermercado"
            aria-invalid={errors.description ? 'true' : undefined}
            aria-describedby={errors.description ? 'transaction-description-error' : undefined}
            {...register('description')}
            className={getFieldClassName(Boolean(errors.description))}
          />
          {errors.description?.message && (
            <p
              id="transaction-description-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.description.message}
            </p>
          )}
        </div>

        <Controller
          control={control}
          name="category_id"
          render={({ field, fieldState }) => (
            <CategorySelect
              categories={categories}
              value={field.value}
              onChange={field.onChange}
              name={field.name}
              onBlur={field.onBlur}
              label="Categoría"
              placeholder="Sin categorizar"
              allowClear
              error={fieldState.error?.message}
            />
          )}
        />

        <div>
          <label
            htmlFor="transaction-notes"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Notas
          </label>
          <textarea
            id="transaction-notes"
            rows={3}
            placeholder="Información adicional (opcional)"
            aria-invalid={errors.notes ? 'true' : undefined}
            aria-describedby={errors.notes ? 'transaction-notes-error' : undefined}
            {...register('notes')}
            className={getFieldClassName(Boolean(errors.notes))}
          />
          {errors.notes?.message && (
            <p
              id="transaction-notes-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.notes.message}
            </p>
          )}
        </div>

        <div className="flex flex-col-reverse gap-3 pt-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancelar
          </Button>
          <Button type="submit" isLoading={isSubmitting}>
            {isEditing ? 'Guardar cambios' : 'Crear transacción'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

interface TransferFormDialogProps {
  accounts: Account[];
  categories: CategoryTree[];
  onClose: () => void;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onSubmit: (payload: TransferCreate) => Promise<void>;
}

function TransferFormDialog({ accounts, categories, onClose, onSubmit }: TransferFormDialogProps) {
  const [submitError, setSubmitError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    control,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<TransferFormValues>({
    resolver: zodResolver(transferFormSchema),
    defaultValues: getTransferFormDefaults(accounts),
  });

  const fromAccountId = useWatch({ control, name: 'from_account_id' }) ?? '';
  const toAccountId = useWatch({ control, name: 'to_account_id' }) ?? '';
  const fromAccount = accounts.find(account => account.id === fromAccountId);
  const toAccount = accounts.find(account => account.id === toAccountId);
  const fromCurrency = fromAccount?.currency ?? 'EUR';
  const toCurrency = toAccount?.currency ?? 'EUR';
  const currenciesDiffer = Boolean(
    fromAccount && toAccount && fromAccount.currency !== toAccount.currency
  );

  async function handleFormSubmit(values: TransferFormValues) {
    setSubmitError(null);
    const fromAmount = values.from_amount_minor ?? 0;
    const toAmount = currenciesDiffer ? values.to_amount_minor : fromAmount;

    if (currenciesDiffer && (toAmount === null || toAmount <= 0)) {
      setError('to_amount_minor', {
        type: 'manual',
        message:
          toAmount === null
            ? 'El importe recibido es obligatorio'
            : 'El importe recibido debe ser mayor que cero',
      });
      return;
    }

    const notes = values.notes?.trim() ? values.notes.trim() : null;

    try {
      await onSubmit({
        from_account_id: values.from_account_id,
        to_account_id: values.to_account_id,
        booked_on: values.booked_on,
        from_amount_minor: -fromAmount,
        to_amount_minor: toAmount ?? fromAmount,
        description: values.description.trim(),
        category_id: values.category_id,
        notes,
      });
    } catch (err) {
      setSubmitError(
        isApiError(err)
          ? getErrorMessage(err)
          : 'No se pudo crear la transferencia. Inténtalo de nuevo.'
      );
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="Nueva transferencia"
      description="Mueve dinero entre dos de tus cuentas."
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

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="transfer-from-account"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Cuenta origen
            </label>
            <select
              id="transfer-from-account"
              aria-invalid={errors.from_account_id ? 'true' : undefined}
              aria-describedby={errors.from_account_id ? 'transfer-from-account-error' : undefined}
              {...register('from_account_id')}
              className={getFieldClassName(Boolean(errors.from_account_id))}
            >
              <option value="">Selecciona una cuenta</option>
              {accounts.map(account => (
                <option key={account.id} value={account.id}>
                  {account.name} ({account.currency}){account.archived_at ? ' · archivada' : ''}
                </option>
              ))}
            </select>
            {errors.from_account_id?.message && (
              <p
                id="transfer-from-account-error"
                role="alert"
                className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
              >
                {errors.from_account_id.message}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="transfer-to-account"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Cuenta destino
            </label>
            <select
              id="transfer-to-account"
              aria-invalid={errors.to_account_id ? 'true' : undefined}
              aria-describedby={errors.to_account_id ? 'transfer-to-account-error' : undefined}
              {...register('to_account_id')}
              className={getFieldClassName(Boolean(errors.to_account_id))}
            >
              <option value="">Selecciona una cuenta</option>
              {accounts.map(account => (
                <option key={account.id} value={account.id}>
                  {account.name} ({account.currency}){account.archived_at ? ' · archivada' : ''}
                </option>
              ))}
            </select>
            {errors.to_account_id?.message && (
              <p
                id="transfer-to-account-error"
                role="alert"
                className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
              >
                {errors.to_account_id.message}
              </p>
            )}
          </div>
        </div>

        <div>
          <label
            htmlFor="transfer-booked-on"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Fecha
          </label>
          <input
            id="transfer-booked-on"
            type="date"
            aria-invalid={errors.booked_on ? 'true' : undefined}
            aria-describedby={errors.booked_on ? 'transfer-booked-on-error' : undefined}
            {...register('booked_on')}
            className={getFieldClassName(Boolean(errors.booked_on))}
          />
          {errors.booked_on?.message && (
            <p
              id="transfer-booked-on-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.booked_on.message}
            </p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Controller
            control={control}
            name="from_amount_minor"
            render={({ field, fieldState }) => (
              <MoneyInput
                id="transfer-from-amount"
                name={field.name}
                ref={field.ref}
                valueMinor={field.value}
                onChangeMinor={field.onChange}
                onBlur={field.onBlur}
                currency={fromCurrency}
                label={`Importe a transferir (${fromCurrency})`}
                hint="Introduce un importe positivo."
                allowNegative={false}
                error={fieldState.error?.message}
              />
            )}
          />

          {currenciesDiffer && (
            <Controller
              control={control}
              name="to_amount_minor"
              render={({ field, fieldState }) => (
                <MoneyInput
                  id="transfer-to-amount"
                  name={field.name}
                  ref={field.ref}
                  valueMinor={field.value}
                  onChangeMinor={field.onChange}
                  onBlur={field.onBlur}
                  currency={toCurrency}
                  label={`Importe recibido (${toCurrency})`}
                  hint={`Cantidad que llegará a la cuenta destino en ${toCurrency}.`}
                  allowNegative={false}
                  error={fieldState.error?.message}
                />
              )}
            />
          )}
        </div>

        {fromAccount && toAccount && !currenciesDiffer && (
          <p className="text-xs text-ink-muted dark:text-ink-muted-dark">
            Ambas cuentas usan {fromCurrency}; se usará el mismo importe en la cuenta destino.
          </p>
        )}

        <div>
          <label
            htmlFor="transfer-description"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Descripción
          </label>
          <input
            id="transfer-description"
            type="text"
            autoComplete="off"
            placeholder="Ahorro mensual"
            aria-invalid={errors.description ? 'true' : undefined}
            aria-describedby={errors.description ? 'transfer-description-error' : undefined}
            {...register('description')}
            className={getFieldClassName(Boolean(errors.description))}
          />
          {errors.description?.message && (
            <p
              id="transfer-description-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.description.message}
            </p>
          )}
        </div>

        <Controller
          control={control}
          name="category_id"
          render={({ field, fieldState }) => (
            <CategorySelect
              categories={categories}
              value={field.value}
              onChange={field.onChange}
              name={field.name}
              onBlur={field.onBlur}
              label="Categoría"
              placeholder="Sin categorizar"
              allowClear
              error={fieldState.error?.message}
            />
          )}
        />

        <div>
          <label
            htmlFor="transfer-notes"
            className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
          >
            Notas
          </label>
          <textarea
            id="transfer-notes"
            rows={2}
            placeholder="Información adicional (opcional)"
            aria-invalid={errors.notes ? 'true' : undefined}
            aria-describedby={errors.notes ? 'transfer-notes-error' : undefined}
            {...register('notes')}
            className={getFieldClassName(Boolean(errors.notes))}
          />
          {errors.notes?.message && (
            <p
              id="transfer-notes-error"
              role="alert"
              className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
            >
              {errors.notes.message}
            </p>
          )}
        </div>

        <div className="flex flex-col-reverse gap-3 pt-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancelar
          </Button>
          <Button type="submit" isLoading={isSubmitting}>
            Crear transferencia
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/**
 * Transactions Page - Cursor-based infinite list with virtualized rows and
 * filters synchronized to the URL query string.
 */
export default function TransactionsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const searchParamsString = searchParams.toString();
  const filters = useMemo(
    () => readFilters(new URLSearchParams(searchParamsString)),
    [searchParamsString]
  );
  const hasActiveFilters = Object.keys(filters).length > 0;

  const scrollElementRef = useRef<HTMLDivElement>(null);
  const [scrollError, setScrollError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const [formTarget, setFormTarget] = useState<Transaction | 'new' | null>(null);
  const [transferDialogOpen, setTransferDialogOpen] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);

  const { data: accountsData } = useQuery({
    queryKey: queryKeys.accounts.all({ include_archived: true }),
    queryFn: () => api.get<AccountListResponse>('/api/accounts', { include_archived: true }),
    staleTime: 60_000,
  });

  const { data: categoriesData } = useQuery({
    queryKey: queryKeys.categories.tree(),
    queryFn: () => api.get<CategoryTree[]>('/api/categories'),
    staleTime: 60_000,
  });

  const { options: categoryOptions } = useMemo(
    () => flattenCategories(categoriesData ?? []),
    [categoriesData]
  );

  const accountsById = useMemo(() => {
    const map = new Map<string, Account>();
    for (const account of accountsData?.accounts ?? []) {
      map.set(account.id, account);
    }
    return map;
  }, [accountsData]);

  const {
    data,
    isLoading,
    isError,
    error,
    refetch,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    isFetching,
  } = useInfiniteQuery({
    queryKey: queryKeys.transactions.infinite(filters),
    queryFn: ({ pageParam }) =>
      api.get<TransactionListResponse>('/api/transactions', {
        ...filters,
        limit: PAGE_SIZE,
        cursor: pageParam ?? undefined,
      }),
    initialPageParam: null as string | null,
    getNextPageParam: lastPage => lastPage.next_cursor ?? null,
    staleTime: 30_000,
  });

  const transactions = useMemo(() => data?.pages.flatMap(page => page.transactions) ?? [], [data]);

  const createMutation = useMutation({
    mutationFn: (payload: TransactionCreate) => api.post<Transaction>('/api/transactions', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.transactions.infiniteAll() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: TransactionUpdate }) =>
      api.patch<Transaction>(`/api/transactions/${id}`, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.transactions.infiniteAll() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });

  const transferMutation = useMutation({
    mutationFn: (payload: TransferCreate) =>
      api.post<Transaction[]>('/api/transactions/transfer', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.transactions.infiniteAll() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });

  const categoryMutation = useMutation<
    Transaction,
    unknown,
    CategoryMutationVariables,
    CategoryMutationContext
  >({
    mutationFn: ({ id, category_id }) =>
      api.patch<Transaction>(`/api/transactions/${id}`, { category_id }),
    onMutate: async ({ id, category_id }) => {
      const queryKey = queryKeys.transactions.infinite(filters);
      await queryClient.cancelQueries({ queryKey });
      const previous = queryClient.getQueryData<InfiniteData<TransactionListResponse>>(queryKey);

      queryClient.setQueryData<InfiniteData<TransactionListResponse>>(queryKey, current =>
        replaceTransactionInPages(current, id, transaction => ({ ...transaction, category_id }))
      );

      return { previous, queryKey };
    },
    onError: (mutationError, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(context.queryKey, context.previous);
      }
      setToast({
        variant: 'error',
        title: 'No se pudo actualizar la categoría',
        message: isApiError(mutationError)
          ? getErrorMessage(mutationError)
          : 'El cambio se ha revertido. Inténtalo de nuevo.',
      });
    },
    onSuccess: updated => {
      const queryKey = queryKeys.transactions.infinite(filters);
      queryClient.setQueryData<InfiniteData<TransactionListResponse>>(queryKey, current =>
        replaceTransactionInPages(current, updated.id, () => updated)
      );
    },
  });

  const isMobile = useMediaQuery('(max-width: 767px)');
  const rowHeight = isMobile ? MOBILE_CARD_HEIGHT : ROW_HEIGHT;

  // The virtualizer intentionally returns non-memoizable functions; the React Compiler skips this component.
  // eslint-disable-next-line react-hooks/incompatible-library
  const rowVirtualizer = useVirtualizer({
    count: transactions.length,
    getScrollElement: () => scrollElementRef.current,
    estimateSize: () => rowHeight,
    overscan: 5,
  });

  useEffect(() => {
    rowVirtualizer.measure();
  }, [rowHeight, rowVirtualizer]);

  function updateFilters(updates: Record<string, string | null | undefined>) {
    setSearchParams(
      previous => {
        const next = new URLSearchParams(previous);
        for (const [key, value] of Object.entries(updates)) {
          if (value === null || value === undefined || value === '') {
            next.delete(key);
          } else {
            next.set(key, value);
          }
        }
        return next;
      },
      { replace: true }
    );
  }

  function handleSearchSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const q = String(formData.get('q') ?? '').trim();
    updateFilters({ q: q || null });
  }

  function handleCategoryChange(value: string) {
    updateFilters({
      category_id: value || null,
      ...(value ? { uncategorized: null } : {}),
    });
  }

  function handleUncategorizedChange(checked: boolean) {
    updateFilters({
      uncategorized: checked ? 'true' : null,
      ...(checked ? { category_id: null } : {}),
    });
  }

  function clearFilters() {
    updateFilters({
      q: null,
      account_id: null,
      category_id: null,
      from_date: null,
      to_date: null,
      uncategorized: null,
    });
  }

  async function handleFormSubmit(payload: TransactionFormPayload) {
    if (payload.id !== null) {
      await updateMutation.mutateAsync({ id: payload.id, payload: payload.values });
      setFormTarget(null);
      setToast({
        variant: 'success',
        title: 'Transacción actualizada',
        message: 'Los cambios se guardaron correctamente.',
      });
      return;
    }

    await createMutation.mutateAsync(payload.values);
    setFormTarget(null);
    setToast({
      variant: 'success',
      title: 'Transacción creada',
      message: 'El movimiento se añadió correctamente.',
    });
  }

  async function handleTransferSubmit(payload: TransferCreate) {
    await transferMutation.mutateAsync(payload);
    setTransferDialogOpen(false);
    setToast({
      variant: 'success',
      title: 'Transferencia creada',
      message: 'El traspaso entre cuentas se registró correctamente.',
    });
  }

  function handleInlineCategoryChange(transaction: Transaction, categoryId: string | null) {
    if (transaction.category_id === categoryId) return;
    categoryMutation.mutate({ id: transaction.id, category_id: categoryId });
  }

  function handleListScroll(event: UIEvent<HTMLDivElement>) {
    const element = event.currentTarget;
    if (!hasNextPage || isFetchingNextPage) return;
    const distanceToBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
    if (distanceToBottom < LOAD_MORE_THRESHOLD) {
      void fetchNextPage();
    }
  }

  async function handleLoadMore() {
    setScrollError(null);
    try {
      await fetchNextPage();
    } catch (err) {
      setScrollError(
        isApiError(err)
          ? getErrorMessage(err)
          : 'No se pudieron cargar más transacciones. Inténtalo de nuevo.'
      );
    }
  }

  const loadErrorMessage = isError
    ? isApiError(error)
      ? getErrorMessage(error)
      : 'No se pudieron cargar las transacciones.'
    : null;
  const nextPageErrorMessage = isFetchNextPageError
    ? isApiError(error)
      ? getErrorMessage(error)
      : 'No se pudieron cargar más transacciones.'
    : scrollError;
  const listViewportHeight = Math.min(transactions.length * rowHeight, MAX_LIST_HEIGHT);
  const virtualRows = rowVirtualizer.getVirtualItems();
  const isLoadingMore = isFetchingNextPage;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Transacciones</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Consulta y filtra tus movimientos financieros
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" onClick={() => setTransferDialogOpen(true)}>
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
                d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4"
              />
            </svg>
            Nueva transferencia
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
            Nueva transacción
          </Button>
        </div>
      </header>

      <form
        onSubmit={handleSearchSubmit}
        className="rounded-xl border border-border bg-paper-muted/50 p-4 dark:border-border-dark dark:bg-paper-muted-dark/40"
        aria-label="Filtros de transacciones"
      >
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-6">
          <div className="md:col-span-2">
            <label
              htmlFor="transactions-search"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Buscar
            </label>
            <div className="flex gap-2">
              <input
                key={filters.q ?? ''}
                id="transactions-search"
                name="q"
                type="search"
                defaultValue={filters.q ?? ''}
                placeholder="Descripción..."
                className={fieldClassName}
              />
              <Button type="submit" variant="secondary">
                Buscar
              </Button>
            </div>
          </div>

          <div>
            <label
              htmlFor="account_id"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Cuenta
            </label>
            <select
              id="account_id"
              value={filters.account_id ?? ''}
              onChange={event => updateFilters({ account_id: event.target.value || null })}
              className={fieldClassName}
            >
              <option value="">Todas las cuentas</option>
              {(accountsData?.accounts ?? []).map(account => (
                <option key={account.id} value={account.id}>
                  {account.name}
                  {account.archived_at ? ' (archivada)' : ''}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="category_id"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Categoría
            </label>
            <select
              id="category_id"
              value={filters.category_id ?? ''}
              onChange={event => handleCategoryChange(event.target.value)}
              className={fieldClassName}
            >
              <option value="">Todas las categorías</option>
              {categoryOptions.map(option => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="from_date"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Desde
            </label>
            <input
              id="from_date"
              type="date"
              value={filters.from_date ?? ''}
              max={filters.to_date}
              onChange={event => updateFilters({ from_date: event.target.value || null })}
              className={fieldClassName}
            />
          </div>

          <div>
            <label
              htmlFor="to_date"
              className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Hasta
            </label>
            <input
              id="to_date"
              type="date"
              value={filters.to_date ?? ''}
              min={filters.from_date}
              onChange={event => updateFilters({ to_date: event.target.value || null })}
              className={fieldClassName}
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-sm text-ink dark:text-ink-dark">
            <input
              id="uncategorized"
              type="checkbox"
              checked={Boolean(filters.uncategorized)}
              onChange={event => handleUncategorizedChange(event.target.checked)}
              className="h-4 w-4 rounded border-border text-sky focus:ring-2 focus:ring-sky dark:border-border-dark"
            />
            Solo sin categorizar
          </label>

          {hasActiveFilters && (
            <Button variant="ghost" size="sm" onClick={clearFilters}>
              Limpiar filtros
            </Button>
          )}
        </div>
      </form>

      {isLoading ? (
        <div
          className="space-y-2.5 md:space-y-0 md:overflow-hidden md:rounded-xl md:border md:border-border md:bg-paper dark:md:border-border-dark dark:md:bg-paper-dark"
          aria-busy="true"
        >
          <div className="hidden gap-3 border-b border-border px-4 py-3 md:grid md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem_2rem] dark:border-border-dark">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-3 w-28" />
            <Skeleton className="h-3 w-16 justify-self-end" />
          </div>
          {[0, 1, 2, 3, 4].map(index => (
            <div
              key={index}
              className="grid h-[94px] grid-cols-[minmax(0,1fr)_auto] items-center gap-3 rounded-xl border border-border bg-paper px-3.5 py-2.5 md:h-[76px] md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem_2rem] md:rounded-none md:border-0 md:border-b md:px-4 md:py-0 md:last:border-b-0 dark:border-border-dark dark:bg-paper-dark"
            >
              <Skeleton className="h-3 w-20" />
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-4 w-20 justify-self-end" />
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
      ) : transactions.length === 0 ? (
        <EmptyState
          title="No hay transacciones"
          description={
            hasActiveFilters
              ? 'No hay movimientos que coincidan con los filtros seleccionados.'
              : 'Añade tu primera transacción para empezar a llevar el control de tus movimientos.'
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
                d="M4 6h16M4 12h16M4 18h10"
              />
            </svg>
          }
          action={
            hasActiveFilters ? (
              <Button variant="secondary" onClick={clearFilters}>
                Limpiar filtros
              </Button>
            ) : (
              <Button onClick={() => setFormTarget('new')}>Nueva transacción</Button>
            )
          }
        />
      ) : (
        <div className="md:overflow-hidden md:rounded-xl md:border md:border-border md:bg-paper dark:md:border-border-dark dark:md:bg-paper-dark">
          {isFetching && !isLoadingMore && (
            <div className="h-1 animate-pulse bg-sky" aria-hidden="true" />
          )}

          <div
            data-testid="transactions-table-header"
            className="hidden items-center gap-3 border-b border-border bg-paper-muted/50 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-ink-muted md:grid md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem_2rem] dark:border-border-dark dark:bg-paper-muted-dark/40 dark:text-ink-muted-dark"
          >
            <span>Fecha</span>
            <span>Descripción</span>
            <span>Categoría</span>
            <span>Cuenta</span>
            <span className="justify-self-end">Importe</span>
            <span className="sr-only">Acciones</span>
          </div>

          <div
            ref={scrollElementRef}
            role="region"
            aria-label="Lista de transacciones"
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- scrollable region must be keyboard focusable
            tabIndex={0}
            onScroll={handleListScroll}
            style={{ height: `${listViewportHeight}px` }}
            className="overflow-y-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky"
          >
            <div
              role="list"
              className="relative w-full"
              style={{ height: `${rowVirtualizer.getTotalSize()}px` }}
            >
              {virtualRows.map(virtualRow => {
                const transaction = transactions[virtualRow.index];
                if (!transaction) return null;
                const account = accountsById.get(transaction.account_id);
                const accountName = account?.name ?? 'Cuenta desconocida';
                const currency = account?.currency ?? 'EUR';

                return (
                  <div
                    key={transaction.id}
                    role="listitem"
                    data-index={virtualRow.index}
                    className="absolute left-0 top-0 w-full pb-2.5 md:pb-0"
                    style={{
                      height: `${rowHeight}px`,
                      transform: `translateY(${virtualRow.start}px)`,
                    }}
                  >
                    <TransactionRow
                      transaction={transaction}
                      accountName={accountName}
                      categoryOptions={categoryOptions}
                      currency={currency}
                      isCategorySaving={
                        categoryMutation.isPending &&
                        categoryMutation.variables?.id === transaction.id
                      }
                      onCategoryChange={categoryId =>
                        handleInlineCategoryChange(transaction, categoryId)
                      }
                      onEdit={() => setFormTarget(transaction)}
                    />
                  </div>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col items-center gap-2 border-t border-border px-4 py-3 dark:border-border-dark">
            {isLoadingMore && (
              <p role="status" className="text-sm text-ink-muted dark:text-ink-muted-dark">
                Cargando más transacciones…
              </p>
            )}

            {nextPageErrorMessage && (
              <p role="alert" className="text-sm text-coral dark:text-coral-dark-mode">
                {nextPageErrorMessage}
              </p>
            )}

            {hasNextPage && !isLoadingMore && (
              <Button variant="secondary" size="sm" onClick={() => void handleLoadMore()}>
                Cargar más
              </Button>
            )}

            {!hasNextPage && (
              <p className="text-xs text-ink-muted dark:text-ink-muted-dark">
                Has llegado al final · {transactions.length} transacciones
              </p>
            )}
          </div>
        </div>
      )}

      {formTarget && (
        <TransactionFormDialog
          key={formTarget === 'new' ? 'create' : formTarget.id}
          transaction={formTarget === 'new' ? null : formTarget}
          accounts={accountsData?.accounts ?? []}
          categories={categoriesData ?? []}
          onClose={() => setFormTarget(null)}
          onSubmit={handleFormSubmit}
        />
      )}

      {transferDialogOpen && (
        <TransferFormDialog
          accounts={accountsData?.accounts ?? []}
          categories={categoriesData ?? []}
          onClose={() => setTransferDialogOpen(false)}
          onSubmit={handleTransferSubmit}
        />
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
