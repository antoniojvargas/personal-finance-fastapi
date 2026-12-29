import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider, type InfiniteData } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../api/keys';
import type { components } from '../../api/types';
import { resetRealtimeManager, setRealtimeWebSocketFactory } from '../useRealtime';
import { useLedgerRealtimeSync } from '../useLedgerRealtimeSync';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Transaction = components['schemas']['TransactionOut'];
type TransactionListResponse = components['schemas']['TransactionListResponse'];

class MockSyncWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockSyncWebSocket[] = [];

  readyState = MockSyncWebSocket.CONNECTING;
  onopen: WebSocket['onopen'] = null;
  onmessage: WebSocket['onmessage'] = null;
  onerror: WebSocket['onerror'] = null;
  onclose: WebSocket['onclose'] = null;

  constructor() {
    MockSyncWebSocket.instances.push(this);
  }

  open() {
    this.readyState = MockSyncWebSocket.OPEN;
    this.onopen?.call(this as unknown as WebSocket, new Event('open'));
  }

  emit(data: unknown) {
    this.onmessage?.call(
      this as unknown as WebSocket,
      new MessageEvent('message', { data: JSON.stringify(data) })
    );
  }

  drop() {
    this.readyState = MockSyncWebSocket.CLOSED;
    this.onclose?.call(
      this as unknown as WebSocket,
      new CloseEvent('close', { code: 1006, wasClean: false })
    );
  }

  close() {
    this.readyState = MockSyncWebSocket.CLOSED;
    this.onclose?.call(this as unknown as WebSocket, new CloseEvent('close', { code: 1000 }));
  }
}

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function mount(element: ReactElement) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(element);
  });
  mounted.push({ root, container });
  return container;
}

function SyncHarness() {
  const { status } = useLedgerRealtimeSync();
  return <div data-testid="sync-status">{status}</div>;
}

function makeTransaction(overrides: Partial<Transaction> = {}): Transaction {
  const now = new Date().toISOString();
  return {
    id: 'txn-1',
    user_id: 'user-1',
    account_id: 'acc-1',
    booked_on: '2026-01-15',
    amount_minor: -2500,
    description: 'Café original',
    category_id: 'cat-1',
    transfer_id: null,
    import_hash: null,
    notes: null,
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

let testQueryClient: QueryClient;

beforeEach(() => {
  MockSyncWebSocket.instances = [];
  resetRealtimeManager();
  setRealtimeWebSocketFactory(() => new MockSyncWebSocket() as unknown as WebSocket);
  testQueryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
  resetRealtimeManager();
  testQueryClient.clear();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('useLedgerRealtimeSync', () => {
  it('patches cached infinite transactions on transaction.updated and removes on transaction.deleted', () => {
    const infiniteKey = queryKeys.transactions.infinite({});
    const detailKey = queryKeys.transactions.detail('txn-1');

    testQueryClient.setQueryData<InfiniteData<TransactionListResponse>>(infiniteKey, {
      pageParams: [undefined],
      pages: [
        {
          transactions: [makeTransaction({ id: 'txn-1', description: 'Café original' })],
          next_cursor: null,
        },
      ],
    });
    testQueryClient.setQueryData<Transaction>(
      detailKey,
      makeTransaction({ id: 'txn-1', description: 'Café original' })
    );

    const invalidateSpy = vi.spyOn(testQueryClient, 'invalidateQueries');

    mount(
      <QueryClientProvider client={testQueryClient}>
        <SyncHarness />
      </QueryClientProvider>
    );

    act(() => {
      MockSyncWebSocket.instances[0].open();
    });

    // Backend ledger_update envelope wrapping transaction.updated
    act(() => {
      MockSyncWebSocket.instances[0].emit({
        type: 'ledger_update',
        payload: {
          type: 'transaction.updated',
          transaction_id: 'txn-1',
          account_id: 'acc-1',
          booked_on: '2026-01-15',
          amount_minor: -3200,
          description: 'Café actualizado desde otra pestaña',
          category_id: 'cat-2',
          notes: 'Editado',
        },
      });
    });

    const updatedInfinite =
      testQueryClient.getQueryData<InfiniteData<TransactionListResponse>>(infiniteKey);
    expect(updatedInfinite?.pages[0].transactions[0].description).toBe(
      'Café actualizado desde otra pestaña'
    );
    expect(updatedInfinite?.pages[0].transactions[0].amount_minor).toBe(-3200);
    expect(updatedInfinite?.pages[0].transactions[0].category_id).toBe('cat-2');

    const updatedDetail = testQueryClient.getQueryData<Transaction>(detailKey);
    expect(updatedDetail?.description).toBe('Café actualizado desde otra pestaña');

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.transactions.root() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.accounts.root() });

    // transaction.deleted removes item from cached infinite list immediately
    act(() => {
      MockSyncWebSocket.instances[0].emit({
        type: 'ledger_update',
        payload: {
          type: 'transaction.deleted',
          transaction_id: 'txn-1',
          account_id: 'acc-1',
          booked_on: '2026-01-15',
          amount_minor: -3200,
          description: 'Café actualizado desde otra pestaña',
          category_id: 'cat-2',
          notes: 'Editado',
        },
      });
    });

    const afterDelete =
      testQueryClient.getQueryData<InfiniteData<TransactionListResponse>>(infiniteKey);
    expect(afterDelete?.pages[0].transactions).toHaveLength(0);
    expect(testQueryClient.getQueryData(detailKey)).toBeUndefined();
  });

  it('invalidates transactions and related ledger queries on transaction.created', () => {
    const invalidateSpy = vi.spyOn(testQueryClient, 'invalidateQueries');

    mount(
      <QueryClientProvider client={testQueryClient}>
        <SyncHarness />
      </QueryClientProvider>
    );

    act(() => {
      MockSyncWebSocket.instances[0].open();
    });

    act(() => {
      MockSyncWebSocket.instances[0].emit({
        type: 'transaction.created',
        payload: {
          transaction_id: 'txn-new',
          account_id: 'acc-1',
          booked_on: '2026-01-20',
          amount_minor: 50000,
          description: 'Ingreso desde otra pestaña',
          category_id: 'cat-income',
          notes: null,
        },
      });
    });

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.transactions.root() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.accounts.root() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.budgets.root() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: queryKeys.reports.root() });
  });

  it('invalidates all ledger queries upon WebSocket reconnect (and not on initial connect)', () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(1);
    const invalidateSpy = vi.spyOn(testQueryClient, 'invalidateQueries');

    mount(
      <QueryClientProvider client={testQueryClient}>
        <SyncHarness />
      </QueryClientProvider>
    );

    // Initial connect should NOT invalidate everything
    act(() => {
      MockSyncWebSocket.instances[0].open();
    });
    expect(invalidateSpy).not.toHaveBeenCalled();

    // Drop connection and advance timer to trigger reconnect
    act(() => {
      MockSyncWebSocket.instances[0].drop();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockSyncWebSocket.instances).toHaveLength(2);

    // Second socket opens -> triggers full ledger invalidation
    act(() => {
      MockSyncWebSocket.instances[1].open();
    });

    for (const expectedKey of [
      queryKeys.transactions.root(),
      queryKeys.accounts.root(),
      queryKeys.categories.root(),
      queryKeys.transfers.root(),
      queryKeys.budgets.root(),
      queryKeys.reports.root(),
      queryKeys.imports.root(),
    ]) {
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: expectedKey });
    }
  });
});
