import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider, createMemoryRouter } from 'react-router';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import type { components } from '../../../api/types';
import TransactionsPage from '../pages/TransactionsPage';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Account = components['schemas']['AccountOut'];
type CategoryTree = components['schemas']['CategoryTreeOut'];
type Transaction = components['schemas']['TransactionOut'];

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function renderRouter(initialEntry: string) {
  const router = createMemoryRouter(
    [
      { path: '/transactions', element: <TransactionsPage /> },
      { path: '/transactions/new', element: <p>Nueva transacción</p> },
    ],
    { initialEntries: [initialEntry] }
  );
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  const element: ReactElement = (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
  act(() => {
    root.render(element);
  });
  mounted.push({ root, container });
  return { container, router };
}

async function waitFor(assertion: () => void, timeout = 5000): Promise<void> {
  const startedAt = Date.now();
  let lastError: unknown;
  while (Date.now() - startedAt < timeout) {
    try {
      assertion();
      return;
    } catch (error) {
      lastError = error;
      await act(async () => {
        await new Promise(resolve => setTimeout(resolve, 10));
      });
    }
  }
  throw lastError;
}

function setInputValue(input: HTMLInputElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

function setSelectValue(select: HTMLSelectElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
}

async function click(element: HTMLElement): Promise<void> {
  await act(async () => {
    element.click();
  });
}

async function submitForm(form: HTMLFormElement): Promise<void> {
  await act(async () => {
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  });
}

function findButton(container: HTMLElement, label: string): HTMLButtonElement | undefined {
  return Array.from(container.querySelectorAll('button')).find(
    button => button.textContent?.trim() === label
  );
}

function makeAccount(overrides: Partial<Account> = {}): Account {
  const now = new Date().toISOString();
  return {
    id: 'acc-1',
    user_id: 'user-1',
    name: 'Cuenta nómina',
    type: 'checking',
    currency: 'EUR',
    opening_balance_minor: 100000,
    current_balance_minor: 100000,
    archived_at: null,
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

function makeCategory(overrides: Partial<CategoryTree> = {}): CategoryTree {
  const now = new Date().toISOString();
  return {
    id: 'cat-1',
    user_id: 'user-1',
    name: 'Alimentación',
    kind: 'expense',
    parent_id: null,
    children: [],
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

function makeTransaction(overrides: Partial<Transaction> = {}): Transaction {
  const now = new Date().toISOString();
  return {
    id: 'tx-1',
    user_id: 'user-1',
    account_id: 'acc-1',
    booked_on: '2026-01-15',
    amount_minor: -1234,
    description: 'Compra semanal',
    category_id: 'cat-1',
    transfer_id: null,
    import_hash: null,
    notes: null,
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

function referenceDataHandlers() {
  const category = makeCategory({
    children: [
      makeCategory({
        id: 'cat-1',
        name: 'Supermercado',
        parent_id: 'cat-food',
      }),
    ],
    id: 'cat-food',
    name: 'Alimentación',
  });
  const incomeCategory = makeCategory({
    id: 'cat-2',
    name: 'Salario',
    kind: 'income',
  });

  return [
    http.get('http://localhost/api/accounts', () =>
      HttpResponse.json({ accounts: [makeAccount()], next_cursor: null })
    ),
    http.get('http://localhost/api/categories', () =>
      HttpResponse.json([category, incomeCategory])
    ),
  ];
}

let clientHeightSpy: ReturnType<typeof vi.spyOn>;
let clientWidthSpy: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  queryClient.clear();
  // jsdom does not perform layout; the virtualizer reads clientWidth/clientHeight.
  clientHeightSpy = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(320);
  clientWidthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(900);
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
  clientHeightSpy.mockRestore();
  clientWidthSpy.mockRestore();
});

describe('TransactionsPage', () => {
  it('loads filters from the URL and keeps filter changes synchronized', async () => {
    const requests: URLSearchParams[] = [];

    server.use(
      ...referenceDataHandlers(),
      http.get('http://localhost/api/transactions', ({ request }) => {
        const params = new URL(request.url).searchParams;
        requests.push(params);
        return HttpResponse.json({
          transactions: [makeTransaction()],
          next_cursor: null,
        });
      })
    );

    const { container, router } = renderRouter('/transactions?account_id=acc-1');

    await waitFor(() => {
      expect(container.textContent).toContain('Compra semanal');
    });
    expect(requests[0].get('account_id')).toBe('acc-1');
    expect(requests[0].get('limit')).toBe('25');
    expect(container.textContent).toContain('Cuenta nómina');
    expect(container.textContent).toContain('Supermercado');
    expect(container.textContent).toContain('12,34');

    const accountSelect = container.querySelector<HTMLSelectElement>('#account_id')!;
    await waitFor(() => {
      expect(accountSelect.value).toBe('acc-1');
    });

    setSelectValue(container.querySelector<HTMLSelectElement>('#category_id')!, 'cat-1');
    await waitFor(() => {
      expect(new URLSearchParams(router.state.location.search).get('category_id')).toBe('cat-1');
    });

    const uncategorized = container.querySelector<HTMLInputElement>('#uncategorized')!;
    await click(uncategorized);
    await waitFor(() => {
      const params = new URLSearchParams(router.state.location.search);
      expect(params.get('uncategorized')).toBe('true');
      expect(params.get('category_id')).toBeNull();
    });
    await waitFor(() => {
      expect(requests.at(-1)?.get('uncategorized')).toBe('true');
      expect(requests.at(-1)?.get('category_id')).toBeNull();
    });

    setInputValue(container.querySelector<HTMLInputElement>('#from_date')!, '2026-01-01');
    setInputValue(container.querySelector<HTMLInputElement>('#to_date')!, '2026-01-31');
    await waitFor(() => {
      const params = new URLSearchParams(router.state.location.search);
      expect(params.get('from_date')).toBe('2026-01-01');
      expect(params.get('to_date')).toBe('2026-01-31');
    });

    setInputValue(container.querySelector<HTMLInputElement>('#transactions-search')!, 'café');
    await submitForm(
      container.querySelector<HTMLFormElement>('form[aria-label="Filtros de transacciones"]')!
    );
    await waitFor(() => {
      expect(new URLSearchParams(router.state.location.search).get('q')).toBe('café');
    });
    await waitFor(() => {
      expect(requests.at(-1)?.get('q')).toBe('café');
    });

    await click(findButton(container, 'Limpiar filtros')!);
    await waitFor(() => {
      expect(router.state.location.search).toBe('');
    });
    await waitFor(() => {
      const lastRequest = requests.at(-1)!;
      expect(lastRequest.get('account_id')).toBeNull();
      expect(lastRequest.get('category_id')).toBeNull();
      expect(lastRequest.get('uncategorized')).toBeNull();
      expect(lastRequest.get('from_date')).toBeNull();
      expect(lastRequest.get('to_date')).toBeNull();
      expect(lastRequest.get('q')).toBeNull();
    });
    expect(container.querySelector<HTMLInputElement>('#transactions-search')?.value).toBe('');
  });

  it('optimistically updates the inline category and rolls back on error', async () => {
    let releasePatch: (() => void) | undefined;
    const patchGate = new Promise<void>(resolve => {
      releasePatch = resolve;
    });
    let patchBody: Record<string, unknown> | null = null;

    server.use(
      ...referenceDataHandlers(),
      http.get('http://localhost/api/transactions', () =>
        HttpResponse.json({
          transactions: [makeTransaction()],
          next_cursor: null,
        })
      ),
      http.patch('http://localhost/api/transactions/tx-1', async ({ request }) => {
        patchBody = (await request.json()) as Record<string, unknown>;
        await patchGate;
        return HttpResponse.json(
          {
            error: {
              code: 'INTERNAL_ERROR',
              message: 'No se pudo actualizar la categoría',
              details: [],
            },
          },
          { status: 500 }
        );
      })
    );

    const { container } = renderRouter('/transactions');

    await waitFor(() => {
      expect(container.textContent).toContain('Compra semanal');
    });

    const categorySelect = container.querySelector<HTMLSelectElement>(
      'select[aria-label="Categoría de Compra semanal"]'
    )!;
    expect(categorySelect.value).toBe('cat-1');

    setSelectValue(categorySelect, 'cat-2');
    await waitFor(() => {
      expect(categorySelect.value).toBe('cat-2');
    });
    await waitFor(() => {
      expect(patchBody).toEqual({ category_id: 'cat-2' });
    });

    await act(async () => {
      releasePatch?.();
    });

    await waitFor(() => {
      expect(categorySelect.value).toBe('cat-1');
    });
    await waitFor(() => {
      expect(container.textContent).toContain('No se pudo actualizar la categoría');
    });
  });

  it('keeps the inline category after a successful optimistic update', async () => {
    const patchBodies: Array<Record<string, unknown>> = [];

    server.use(
      ...referenceDataHandlers(),
      http.get('http://localhost/api/transactions', () =>
        HttpResponse.json({
          transactions: [makeTransaction()],
          next_cursor: null,
        })
      ),
      http.patch('http://localhost/api/transactions/tx-1', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        patchBodies.push(body);
        return HttpResponse.json(
          makeTransaction({ category_id: (body.category_id as string | null) ?? null })
        );
      })
    );

    const { container } = renderRouter('/transactions');

    await waitFor(() => {
      expect(container.textContent).toContain('Compra semanal');
    });

    const categorySelect = container.querySelector<HTMLSelectElement>(
      'select[aria-label="Categoría de Compra semanal"]'
    )!;
    setSelectValue(categorySelect, 'cat-2');

    await waitFor(() => {
      expect(patchBodies).toEqual([{ category_id: 'cat-2' }]);
    });
    await waitFor(() => {
      expect(categorySelect.value).toBe('cat-2');
    });
  });

  it('opens the create and edit transaction dialogs', async () => {
    const patchedBodies: Array<Record<string, unknown>> = [];

    server.use(
      ...referenceDataHandlers(),
      http.get('http://localhost/api/transactions', () =>
        HttpResponse.json({
          transactions: [makeTransaction()],
          next_cursor: null,
        })
      ),
      http.patch('http://localhost/api/transactions/tx-1', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        patchedBodies.push(body);
        return HttpResponse.json(makeTransaction({ ...body } as Partial<Transaction>));
      })
    );

    const { container } = renderRouter('/transactions');

    await waitFor(() => {
      expect(container.textContent).toContain('Compra semanal');
    });

    await click(findButton(container, 'Nueva transacción')!);
    expect(container.querySelector('dialog[open]')?.textContent).toContain('Nueva transacción');
    await click(findButton(container, 'Cancelar')!);

    const editButton = container.querySelector<HTMLButtonElement>(
      'button[aria-label="Editar Compra semanal"]'
    )!;
    await click(editButton);
    const dialog = container.querySelector('dialog[open]')!;
    expect(dialog.textContent).toContain('Editar transacción');
    const descriptionInput = dialog.querySelector<HTMLInputElement>('#transaction-description')!;
    expect(descriptionInput.value).toBe('Compra semanal');

    setInputValue(descriptionInput, 'Compra semanal editada');
    await submitForm(dialog.querySelector('form')!);

    await waitFor(() => {
      expect(patchedBodies).toHaveLength(1);
    });
    expect(patchedBodies[0].description).toBe('Compra semanal editada');
    await waitFor(() => {
      expect(container.textContent).toContain('Transacción actualizada');
    });
  });

  it('asks for the destination amount only when transfer currencies differ', async () => {
    const transferBodies: Array<Record<string, unknown>> = [];
    const eurAccount = makeAccount({ id: 'acc-1', name: 'Cuenta nómina', currency: 'EUR' });
    const usdAccount = makeAccount({ id: 'acc-2', name: 'Cuenta USD', currency: 'USD' });
    const eurSavings = makeAccount({ id: 'acc-3', name: 'Ahorro EUR', currency: 'EUR' });

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: [eurAccount, usdAccount, eurSavings],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/categories', () => HttpResponse.json([makeCategory()])),
      http.get('http://localhost/api/transactions', () =>
        HttpResponse.json({ transactions: [makeTransaction()], next_cursor: null })
      ),
      http.post('http://localhost/api/transactions/transfer', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        transferBodies.push(body);
        return HttpResponse.json(
          [
            makeTransaction({
              id: 'tx-from',
              account_id: String(body.from_account_id),
              amount_minor: Number(body.from_amount_minor),
              transfer_id: 'transfer-1',
            }),
            makeTransaction({
              id: 'tx-to',
              account_id: String(body.to_account_id),
              amount_minor: Number(body.to_amount_minor),
              transfer_id: 'transfer-1',
            }),
          ],
          { status: 201 }
        );
      })
    );

    const { container } = renderRouter('/transactions');

    await waitFor(() => {
      expect(container.textContent).toContain('Compra semanal');
    });

    await click(findButton(container, 'Nueva transferencia')!);
    let dialog = container.querySelector('dialog[open]')!;
    expect(dialog.querySelector('#transfer-from-account')).toHaveProperty('value', 'acc-1');
    expect(dialog.querySelector('#transfer-to-account')).toHaveProperty('value', 'acc-2');
    expect(dialog.querySelector('#transfer-to-amount')).not.toBeNull();

    setSelectValue(dialog.querySelector<HTMLSelectElement>('#transfer-to-account')!, 'acc-3');
    await waitFor(() => {
      expect(dialog.querySelector('#transfer-to-amount')).toBeNull();
    });

    setSelectValue(dialog.querySelector<HTMLSelectElement>('#transfer-to-account')!, 'acc-2');
    await waitFor(() => {
      expect(dialog.querySelector('#transfer-to-amount')).not.toBeNull();
    });

    setInputValue(dialog.querySelector<HTMLInputElement>('#transfer-from-amount')!, '100');
    setInputValue(dialog.querySelector<HTMLInputElement>('#transfer-to-amount')!, '120');
    setInputValue(dialog.querySelector<HTMLInputElement>('#transfer-description')!, 'Ahorro');
    await submitForm(dialog.querySelector('form')!);

    await waitFor(() => {
      expect(transferBodies).toHaveLength(1);
    });
    expect(transferBodies[0]).toMatchObject({
      from_account_id: 'acc-1',
      to_account_id: 'acc-2',
      from_amount_minor: -10000,
      to_amount_minor: 12000,
      description: 'Ahorro',
    });
    await waitFor(() => {
      expect(container.textContent).toContain('Transferencia creada');
    });

    await click(findButton(container, 'Nueva transferencia')!);
    dialog = container.querySelector('dialog[open]')!;
    setSelectValue(dialog.querySelector<HTMLSelectElement>('#transfer-to-account')!, 'acc-3');
    await waitFor(() => {
      expect(dialog.querySelector('#transfer-to-amount')).toBeNull();
    });
    setInputValue(dialog.querySelector<HTMLInputElement>('#transfer-from-amount')!, '50');
    setInputValue(
      dialog.querySelector<HTMLInputElement>('#transfer-description')!,
      'Ahorro mensual'
    );
    await submitForm(dialog.querySelector('form')!);

    await waitFor(() => {
      expect(transferBodies).toHaveLength(2);
    });
    expect(transferBodies[1]).toMatchObject({
      from_account_id: 'acc-1',
      to_account_id: 'acc-3',
      from_amount_minor: -5000,
      to_amount_minor: 5000,
      description: 'Ahorro mensual',
    });
  });

  it('virtualizes the list and loads the next cursor page on scroll', async () => {
    const cursors: Array<string | null> = [];
    const firstPage = Array.from({ length: 25 }, (_, index) =>
      makeTransaction({
        id: `tx-${index + 1}`,
        description: `Movimiento ${index + 1}`,
      })
    );
    const secondPage = [
      makeTransaction({
        id: 'tx-26',
        description: 'Movimiento 26',
      }),
    ];

    server.use(
      ...referenceDataHandlers(),
      http.get('http://localhost/api/transactions', ({ request }) => {
        const cursor = new URL(request.url).searchParams.get('cursor');
        cursors.push(cursor);
        if (!cursor) {
          return HttpResponse.json({ transactions: firstPage, next_cursor: 'cursor-1' });
        }
        return HttpResponse.json({ transactions: secondPage, next_cursor: null });
      })
    );

    const { container } = renderRouter('/transactions');

    await waitFor(() => {
      expect(container.textContent).toContain('Movimiento 1');
    });
    expect(cursors).toEqual([null]);

    const renderedRows = container.querySelectorAll('[role="listitem"]');
    expect(renderedRows.length).toBeGreaterThan(0);
    expect(renderedRows.length).toBeLessThan(25);

    const list = container.querySelector<HTMLElement>('[aria-label="Lista de transacciones"]')!;
    Object.defineProperty(list, 'scrollHeight', { configurable: true, value: 1900 });
    Object.defineProperty(list, 'clientHeight', { configurable: true, value: 320 });
    Object.defineProperty(list, 'scrollTop', {
      configurable: true,
      writable: true,
      value: 1600,
    });

    await act(async () => {
      list.dispatchEvent(new Event('scroll', { bubbles: true }));
    });

    await waitFor(() => {
      expect(cursors).toEqual([null, 'cursor-1']);
    });
    await waitFor(() => {
      expect(container.textContent).toContain('Has llegado al final · 26 transacciones');
    });

    await act(async () => {
      list.scrollTop = 1976;
      list.dispatchEvent(new Event('scroll', { bubbles: true }));
    });

    await waitFor(() => {
      expect(container.textContent).toContain('Movimiento 26');
    });
  });
});
