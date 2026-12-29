import { useCallback } from 'react';
import { type InfiniteData, type QueryClient, useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '../api/keys';
import type { components } from '../api/types';
import {
  useRealtime,
  type RealtimeMessage,
  type TransactionEventPayload,
  type TransactionEventType,
} from './useRealtime';

type Transaction = components['schemas']['TransactionOut'];
type TransactionListResponse = components['schemas']['TransactionListResponse'];

const LEDGER_QUERY_KEYS = [
  queryKeys.transactions.root,
  queryKeys.accounts.root,
  queryKeys.categories.root,
  queryKeys.transfers.root,
  queryKeys.budgets.root,
  queryKeys.reports.root,
  queryKeys.imports.root,
] as const;

const TRANSACTION_EVENT_TYPES = new Set<TransactionEventType>([
  'transaction.created',
  'transaction.updated',
  'transaction.deleted',
]);

function isTransactionEventType(value: unknown): value is TransactionEventType {
  return typeof value === 'string' && TRANSACTION_EVENT_TYPES.has(value as TransactionEventType);
}

interface ParsedTransactionEvent {
  eventType: TransactionEventType;
  payload: TransactionEventPayload;
}

/**
 * Extracts transaction.* events from either:
 * - Backend Redis-bridged format: { type: 'ledger_update', payload: { type: 'transaction.*', ... } }
 * - Direct format: { type: 'transaction.*', payload: { ... } }
 */
export function extractTransactionEvent(message: RealtimeMessage): ParsedTransactionEvent | null {
  if (
    message.type === 'transaction.created' ||
    message.type === 'transaction.updated' ||
    message.type === 'transaction.deleted'
  ) {
    const payload = message.payload;
    if (typeof payload.transaction_id === 'string') {
      return { eventType: message.type, payload };
    }
    return null;
  }

  if (message.type === 'ledger_update') {
    const payload = message.payload;
    if (isTransactionEventType(payload.type) && typeof payload.transaction_id === 'string') {
      return {
        eventType: payload.type,
        payload: payload as unknown as TransactionEventPayload,
      };
    }
  }

  return null;
}

/**
 * Invalidates all ledger-related queries in TanStack Query (used on WebSocket reconnect).
 */
export function invalidateLedgerQueries(queryClient: QueryClient): void {
  for (const getQueryKey of LEDGER_QUERY_KEYS) {
    void queryClient.invalidateQueries({ queryKey: getQueryKey() });
  }
}

function patchTransactionInInfinitePages(
  current: InfiniteData<TransactionListResponse> | undefined,
  payload: TransactionEventPayload
): InfiniteData<TransactionListResponse> | undefined {
  if (!current) return current;

  let changed = false;
  const pages = current.pages.map(page => {
    let pageChanged = false;
    const transactions = page.transactions.map(txn => {
      if (txn.id !== payload.transaction_id) return txn;
      pageChanged = true;
      changed = true;
      return {
        ...txn,
        account_id: payload.account_id ?? txn.account_id,
        booked_on: payload.booked_on ?? txn.booked_on,
        amount_minor: payload.amount_minor ?? txn.amount_minor,
        description: payload.description ?? txn.description,
        category_id: payload.category_id !== undefined ? payload.category_id : txn.category_id,
        notes: payload.notes !== undefined ? payload.notes : txn.notes,
      };
    });
    return pageChanged ? { ...page, transactions } : page;
  });

  return changed ? { ...current, pages } : current;
}

function removeTransactionFromInfinitePages(
  current: InfiniteData<TransactionListResponse> | undefined,
  transactionId: string
): InfiniteData<TransactionListResponse> | undefined {
  if (!current) return current;

  let changed = false;
  const pages = current.pages.map(page => {
    const filtered = page.transactions.filter(txn => txn.id !== transactionId);
    if (filtered.length !== page.transactions.length) {
      changed = true;
      return { ...page, transactions: filtered };
    }
    return page;
  });

  return changed ? { ...current, pages } : current;
}

/**
 * Applies a transaction.* WebSocket event to TanStack Query cache so open tabs stay in sync.
 */
export function syncTransactionEventToCache(
  queryClient: QueryClient,
  event: ParsedTransactionEvent
): void {
  const { eventType, payload } = event;

  if (eventType === 'transaction.updated') {
    queryClient.setQueriesData<InfiniteData<TransactionListResponse>>(
      { queryKey: queryKeys.transactions.infiniteAll() },
      current => patchTransactionInInfinitePages(current, payload)
    );

    queryClient.setQueryData<Transaction | undefined>(
      queryKeys.transactions.detail(payload.transaction_id),
      current =>
        current
          ? {
              ...current,
              account_id: payload.account_id ?? current.account_id,
              booked_on: payload.booked_on ?? current.booked_on,
              amount_minor: payload.amount_minor ?? current.amount_minor,
              description: payload.description ?? current.description,
              category_id:
                payload.category_id !== undefined ? payload.category_id : current.category_id,
              notes: payload.notes !== undefined ? payload.notes : current.notes,
            }
          : current
    );
  } else if (eventType === 'transaction.deleted') {
    queryClient.setQueriesData<InfiniteData<TransactionListResponse>>(
      { queryKey: queryKeys.transactions.infiniteAll() },
      current => removeTransactionFromInfinitePages(current, payload.transaction_id)
    );
    queryClient.removeQueries({
      queryKey: queryKeys.transactions.detail(payload.transaction_id),
      exact: true,
    });
  }

  // Invalidate transaction lists, account balances, budgets and reports so all tabs stay consistent
  void queryClient.invalidateQueries({ queryKey: queryKeys.transactions.root() });
  void queryClient.invalidateQueries({ queryKey: queryKeys.accounts.root() });
  void queryClient.invalidateQueries({ queryKey: queryKeys.budgets.root() });
  void queryClient.invalidateQueries({ queryKey: queryKeys.reports.root() });
}

export interface UseLedgerRealtimeSyncOptions {
  enabled?: boolean;
}

/**
 * Connects transaction.* WebSocket events to TanStack Query cache and invalidates
 * all ledger queries whenever the shared WebSocket reconnects.
 */
export function useLedgerRealtimeSync(options: UseLedgerRealtimeSyncOptions = {}) {
  const { enabled = true } = options;
  const queryClient = useQueryClient();

  const handleMessage = useCallback(
    (message: RealtimeMessage) => {
      const event = extractTransactionEvent(message);
      if (!event) return;
      syncTransactionEventToCache(queryClient, event);
    },
    [queryClient]
  );

  const handleReconnect = useCallback(() => {
    invalidateLedgerQueries(queryClient);
  }, [queryClient]);

  return useRealtime({
    enabled,
    onMessage: handleMessage,
    onReconnect: handleReconnect,
  });
}
