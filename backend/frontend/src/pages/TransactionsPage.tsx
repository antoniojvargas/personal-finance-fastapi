import { useMemo, useRef, useState } from 'react';
import type { FormEvent, UIEvent } from 'react';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Link, useSearchParams } from 'react-router';
import { api, getErrorMessage, isApiError } from '../api/client';
import { queryKeys } from '../api/keys';
import type { components } from '../api/types';
import { Amount, Button, EmptyState, Skeleton } from '../components/ui';

type Transaction = components['schemas']['TransactionOut'];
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

const PAGE_SIZE = 25;
const ROW_HEIGHT = 76;
const MAX_LIST_HEIGHT = 600;
const LOAD_MORE_THRESHOLD = 240;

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
  categoryName: string;
  currency: string;
}

function TransactionRow({ transaction, accountName, categoryName, currency }: TransactionRowProps) {
  const isTransfer = transaction.transfer_id !== null;

  return (
    <div className="grid h-[76px] grid-cols-[5.5rem_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-4 text-sm transition-colors hover:bg-paper-muted/50 md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem] dark:border-border-dark dark:hover:bg-paper-muted-dark/30">
      <time
        dateTime={transaction.booked_on}
        className="whitespace-nowrap text-sm text-ink-muted dark:text-ink-muted-dark"
      >
        {formatDate(transaction.booked_on)}
      </time>

      <div className="min-w-0">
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
        <p className="h-4 truncate text-xs text-ink-muted dark:text-ink-muted-dark">
          <span className="md:hidden">
            {categoryName} · {accountName}
          </span>
          {transaction.notes && <span className="hidden md:inline">{transaction.notes}</span>}
        </p>
      </div>

      <div className="hidden min-w-0 md:block">
        <span className="inline-flex max-w-full items-center rounded-full bg-paper-muted px-2 py-0.5 text-xs text-ink-muted dark:bg-paper-muted-dark dark:text-ink-muted-dark">
          <span className="truncate">{categoryName}</span>
        </span>
      </div>

      <div className="hidden min-w-0 md:block">
        <p className="truncate text-sm text-ink-muted dark:text-ink-muted-dark">{accountName}</p>
      </div>

      <div className="justify-self-end">
        <Amount
          amountMinor={transaction.amount_minor}
          currency={currency}
          className="whitespace-nowrap text-sm"
        />
      </div>
    </div>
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

  const { options: categoryOptions, namesById: categoryNames } = useMemo(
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

  // The virtualizer intentionally returns non-memoizable functions; the React Compiler skips this component.
  // eslint-disable-next-line react-hooks/incompatible-library
  const rowVirtualizer = useVirtualizer({
    count: transactions.length,
    getScrollElement: () => scrollElementRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 5,
  });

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
  const listViewportHeight = Math.min(transactions.length * ROW_HEIGHT, MAX_LIST_HEIGHT);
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
        <Link
          to="/transactions/new"
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-sky px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-sky-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky focus-visible:ring-offset-2 focus-visible:ring-offset-paper dark:focus-visible:ring-offset-paper-dark"
        >
          <svg
            className="h-4 w-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nueva transacción
        </Link>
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
          className="overflow-hidden rounded-xl border border-border bg-paper dark:border-border-dark dark:bg-paper-dark"
          aria-busy="true"
        >
          <div className="grid grid-cols-[5.5rem_minmax(0,1fr)_auto] gap-3 border-b border-border px-4 py-3 md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem] dark:border-border-dark">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-3 w-28" />
            <Skeleton className="h-3 w-16 justify-self-end" />
          </div>
          {[0, 1, 2, 3, 4].map(index => (
            <div
              key={index}
              className="grid h-[76px] grid-cols-[5.5rem_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-4 last:border-b-0 md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem] dark:border-border-dark"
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
              <Link
                to="/transactions/new"
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-sky px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-sky-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky focus-visible:ring-offset-2"
              >
                Nueva transacción
              </Link>
            )
          }
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-border bg-paper dark:border-border-dark dark:bg-paper-dark">
          {isFetching && !isLoadingMore && (
            <div className="h-1 animate-pulse bg-sky" aria-hidden="true" />
          )}

          <div className="grid grid-cols-[5.5rem_minmax(0,1fr)_auto] items-center gap-3 border-b border-border bg-paper-muted/50 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-ink-muted md:grid-cols-[6.5rem_minmax(0,1fr)_10rem_10rem_9rem] dark:border-border-dark dark:bg-paper-muted-dark/40 dark:text-ink-muted-dark">
            <span>Fecha</span>
            <span>Descripción</span>
            <span className="hidden md:block">Categoría</span>
            <span className="hidden md:block">Cuenta</span>
            <span className="justify-self-end">Importe</span>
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
                const categoryName = transaction.category_id
                  ? (categoryNames.get(transaction.category_id) ?? 'Categoría desconocida')
                  : 'Sin categorizar';
                const currency = account?.currency ?? 'EUR';

                return (
                  <div
                    key={transaction.id}
                    role="listitem"
                    data-index={virtualRow.index}
                    className="absolute left-0 top-0 w-full"
                    style={{
                      height: `${ROW_HEIGHT}px`,
                      transform: `translateY(${virtualRow.start}px)`,
                    }}
                  >
                    <TransactionRow
                      transaction={transaction}
                      accountName={accountName}
                      categoryName={categoryName}
                      currency={currency}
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
    </div>
  );
}
