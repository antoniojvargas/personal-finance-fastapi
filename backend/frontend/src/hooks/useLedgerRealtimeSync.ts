import { useCallback } from 'react';
import { type InfiniteData, type QueryClient, useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '../api/keys';
import type { components } from '../api/types';
import {
  extractTransactionEvent,
  invalidateForRealtimeEvent,
  invalidateLedgerQueries,
  type ParsedTransactionEvent,
} from '../realtime/handlers';
import { useRealtime, type RealtimeMessage, type TransactionEventPayload } from './useRealtime';

export { extractTransactionEvent, invalidateLedgerQueries };

type Transaction = components['schemas']['TransactionOut'];
type TransactionListResponse = components['schemas']['TransactionListResponse'];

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

  invalidateForRealtimeEvent(queryClient, { type: eventType, payload });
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
