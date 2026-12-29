import type { QueryKey } from '@tanstack/react-query';

/**
 * Base query key for the application.
 * All query keys should start with this prefix.
 */
export const ROOT_KEY = ['finance'] as const;

/**
 * Creates a query key with the root prefix.
 */
function key(...parts: readonly unknown[]): QueryKey {
  return [...ROOT_KEY, ...parts];
}

/**
 * Query keys factory organized by module.
 * Provides consistent, type-safe query keys across the application.
 */
export const queryKeys = {
  /** Auth-related queries */
  auth: {
    /** Prefix key for all auth queries */
    root: () => key('auth'),
    /** Current user profile */
    me: () => key('auth', 'me'),
    /** User session status */
    session: () => key('auth', 'session'),
  },

  /** Accounts queries */
  accounts: {
    /** Prefix key for all account queries */
    root: () => key('accounts'),
    /** Accounts list, optionally filtered by archive status */
    all: (filters?: { include_archived?: boolean }) =>
      filters ? key('accounts', 'list', filters) : key('accounts', 'list'),
    /** Single account by ID */
    detail: (id: string) => key('accounts', 'detail', id),
    /** Account balance history */
    balanceHistory: (id: string) => key('accounts', 'balance-history', id),
  },

  /** Categories queries */
  categories: {
    /** Prefix key for all category queries */
    root: () => key('categories'),
    /** All categories list (with optional filters) */
    all: (filters?: { type?: string; parent_id?: string }) =>
      key('categories', 'list', filters ?? {}),
    /** Single category by ID */
    detail: (id: string) => key('categories', 'detail', id),
    /** Category tree/hierarchy */
    tree: () => key('categories', 'tree'),
  },

  /** Transactions queries */
  transactions: {
    /** Prefix key for all transaction queries */
    root: () => key('transactions'),
    /** All transactions list (with filters: account, category, date range, etc.) */
    all: (filters?: {
      account_id?: string;
      category_id?: string;
      date_from?: string;
      date_to?: string;
      search?: string;
      page?: number;
      limit?: number;
    }) => key('transactions', 'list', filters ?? {}),
    /** Cursor-based infinite list with API filter params */
    infinite: (filters?: {
      account_id?: string;
      category_id?: string;
      from_date?: string;
      to_date?: string;
      q?: string;
      uncategorized?: boolean;
    }) => key('transactions', 'infinite', filters ?? {}),
    /** Prefix key for every cursor-based infinite list */
    infiniteAll: () => key('transactions', 'infinite'),
    /** Single transaction by ID */
    detail: (id: string) => key('transactions', 'detail', id),
    /** Transaction statistics/summary */
    stats: (filters?: { date_from?: string; date_to?: string }) =>
      key('transactions', 'stats', filters ?? {}),
  },

  /** Budgets queries */
  budgets: {
    /** Prefix key for all budget queries */
    root: () => key('budgets'),
    /** All budgets list */
    all: (filters?: { period?: string; category_id?: string }) =>
      key('budgets', 'list', filters ?? {}),
    /** Single budget by ID */
    detail: (id: string) => key('budgets', 'detail', id),
    /** Budget progress/spending */
    progress: (id: string) => key('budgets', 'progress', id),
  },

  /** Transfers queries */
  transfers: {
    /** Prefix key for all transfer queries */
    root: () => key('transfers'),
    /** All transfers list */
    all: (filters?: {
      account_from?: string;
      account_to?: string;
      date_from?: string;
      date_to?: string;
    }) => key('transfers', 'list', filters ?? {}),
    /** Single transfer by ID */
    detail: (id: string) => key('transfers', 'detail', id),
  },

  /** Reports queries */
  reports: {
    /** Prefix key for all report queries */
    root: () => key('reports'),
    /** Spending report by category or month */
    spending: (filters: {
      from: string;
      to: string;
      group_by?: 'category' | 'month';
      currency?: string;
    }) => key('reports', 'spending', filters),
    /** Income vs expense report */
    incomeExpense: (filters: {
      date_from: string;
      date_to: string;
      group_by?: 'day' | 'week' | 'month' | 'category';
    }) => key('reports', 'income-expense', filters),
    /** Cash flow report */
    cashFlow: (filters: {
      months?: number;
      currency?: string;
      date_from?: string;
      date_to?: string;
    }) => key('reports', 'cash-flow', filters),
    /** Net worth report */
    netWorth: (filters?: { date?: string }) => key('reports', 'net-worth', filters ?? {}),
  },

  /** CSV Imports queries */
  imports: {
    /** Prefix key for all import queries */
    root: () => key('imports'),
    /** All imports list */
    all: () => key('imports', 'list'),
    /** Single import by ID */
    detail: (id: string) => key('imports', 'detail', id),
    /** Import preview (before confirm) */
    preview: (id: string) => key('imports', 'preview', id),
  },

  /** WebSocket / real-time queries */
  realtime: {
    /** Prefix key for all realtime queries */
    root: () => key('realtime'),
    /** Connection status */
    status: () => key('realtime', 'status'),
    /** Pending notifications count */
    notifications: () => key('realtime', 'notifications'),
  },
} as const;

/**
 * Type helper to infer query key types from the factory.
 * Usage: type MyQueryKey = QueryKeyFrom<typeof queryKeys.transactions.all>;
 */
// eslint-disable-next-line no-unused-vars -- parameter name documents generic function signature
export type QueryKeyFrom<T> = T extends (...args: unknown[]) => QueryKey ? ReturnType<T> : never;

/**
 * Helper to invalidate all queries for a module.
 * Usage: queryClient.invalidateQueries({ queryKey: queryKeys.transactions.all() })
 */
export const invalidate = {
  auth: () => queryKeys.auth.me(),
  accounts: () => queryKeys.accounts.all(),
  categories: () => queryKeys.categories.all(),
  transactions: () => queryKeys.transactions.all(),
  budgets: () => queryKeys.budgets.all(),
  transfers: () => queryKeys.transfers.all(),
  reports: () => key('reports'),
  imports: () => queryKeys.imports.all(),
  realtime: () => key('realtime'),
} as const;
