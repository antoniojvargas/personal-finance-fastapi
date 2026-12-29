import type { QueryClient, QueryKey } from '@tanstack/react-query';
import { queryKeys } from '../api/keys';
import type {
  ImportProgressPayload,
  RealtimeMessage,
  TransactionEventPayload,
  TransactionEventType,
} from '../hooks/useRealtime';

export interface ParsedTransactionEvent {
  eventType: TransactionEventType;
  payload: TransactionEventPayload;
}

const TRANSACTION_EVENT_TYPES = new Set<TransactionEventType>([
  'transaction.created',
  'transaction.updated',
  'transaction.deleted',
]);

const TERMINAL_IMPORT_STATUSES = new Set(['done', 'failed']);

const TRANSACTION_INVALIDATION_SCOPES = [
  queryKeys.transactions.root,
  queryKeys.accounts.root,
  queryKeys.budgets.root,
  queryKeys.reports.root,
] as const;

/**
 * Ledger query roots invalidated whenever the shared WebSocket reconnects.
 */
export const LEDGER_RECONNECT_KEYS = [
  queryKeys.transactions.root,
  queryKeys.accounts.root,
  queryKeys.categories.root,
  queryKeys.transfers.root,
  queryKeys.budgets.root,
  queryKeys.reports.root,
  queryKeys.imports.root,
] as const;

function transactionInvalidationKeys(): QueryKey[] {
  return TRANSACTION_INVALIDATION_SCOPES.map(getKey => getKey());
}

/**
 * Declarative map from realtime domain events to the TanStack Query keys they invalidate.
 */
export const REALTIME_INVALIDATION_MAP = {
  'transaction.created': transactionInvalidationKeys,
  'transaction.updated': transactionInvalidationKeys,
  'transaction.deleted': transactionInvalidationKeys,
  import_progress: (payload: ImportProgressPayload): QueryKey[] =>
    TERMINAL_IMPORT_STATUSES.has(payload.status) ? [queryKeys.imports.detail(payload.job_id)] : [],
  notification: (): QueryKey[] => [],
} as const;

function isTransactionEventType(value: unknown): value is TransactionEventType {
  return typeof value === 'string' && TRANSACTION_EVENT_TYPES.has(value as TransactionEventType);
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
 * Resolves the exact list of TanStack Query keys to invalidate for any realtime message.
 */
export function resolveInvalidationKeys(message: RealtimeMessage): QueryKey[] {
  if (message.type === 'import_progress') {
    return REALTIME_INVALIDATION_MAP.import_progress(message.payload);
  }
  if (message.type === 'notification') {
    return REALTIME_INVALIDATION_MAP.notification();
  }

  const transactionEvent = extractTransactionEvent(message);
  if (!transactionEvent) {
    return [];
  }
  return REALTIME_INVALIDATION_MAP[transactionEvent.eventType]();
}

/**
 * Invalidates all TanStack Query keys affected by the given realtime message.
 */
export function invalidateForRealtimeEvent(
  queryClient: Pick<QueryClient, 'invalidateQueries'>,
  message: RealtimeMessage
): void {
  for (const queryKey of resolveInvalidationKeys(message)) {
    void queryClient.invalidateQueries({ queryKey });
  }
}

/**
 * Invalidates all ledger-related queries in TanStack Query (used on WebSocket reconnect).
 */
export function invalidateLedgerQueries(queryClient: Pick<QueryClient, 'invalidateQueries'>): void {
  for (const getQueryKey of LEDGER_RECONNECT_KEYS) {
    void queryClient.invalidateQueries({ queryKey: getQueryKey() });
  }
}
