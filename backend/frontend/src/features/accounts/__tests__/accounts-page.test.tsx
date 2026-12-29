import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import type { components } from '../../../api/types';
import AccountsPage from '../pages/AccountsPage';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Account = components['schemas']['AccountOut'];
type AccountCreate = components['schemas']['AccountCreate'];
type AccountUpdate = components['schemas']['AccountUpdate'];

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function render(element: ReactElement): HTMLElement {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(element);
  });
  mounted.push({ root, container });
  return container;
}

function renderPage(): HTMLElement {
  return render(
    <QueryClientProvider client={queryClient}>
      <AccountsPage />
    </QueryClientProvider>
  );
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

function findButton(container: HTMLElement, label: string): HTMLButtonElement | undefined {
  return Array.from(container.querySelectorAll('button')).find(
    button => button.textContent?.trim() === label
  );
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

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
});

describe('AccountsPage', () => {
  it('lists accounts with their current balance and can show archived accounts', async () => {
    let includeArchived: string | null = null;
    const activeAccount = makeAccount({ current_balance_minor: 123456 });
    const archivedAccount = makeAccount({
      id: 'acc-2',
      name: 'Ahorro antiguo',
      type: 'savings',
      current_balance_minor: -2500,
      archived_at: '2026-01-15T10:00:00.000Z',
    });

    server.use(
      http.get('http://localhost/api/accounts', ({ request }) => {
        includeArchived = new URL(request.url).searchParams.get('include_archived');
        return HttpResponse.json({
          accounts: includeArchived === 'true' ? [activeAccount, archivedAccount] : [activeAccount],
          next_cursor: null,
        });
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.textContent).toContain('Cuenta nómina');
    });
    expect(container.textContent).toContain('1234,56');
    expect(container.textContent).toContain('Activa');
    expect(container.textContent).not.toContain('Ahorro antiguo');
    expect(includeArchived).toBe('false');

    await click(findButton(container, 'Mostrar archivadas')!);

    await waitFor(() => {
      expect(container.textContent).toContain('Ahorro antiguo');
    });
    expect(includeArchived).toBe('true');
    expect(container.textContent).toContain('Archivada');
  });

  it('creates an account and submits the opening balance in integer minor units', async () => {
    let accounts: Account[] = [];
    const createBodies: AccountCreate[] = [];

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({ accounts, next_cursor: null })
      ),
      http.post('http://localhost/api/accounts', async ({ request }) => {
        const body = (await request.json()) as AccountCreate;
        createBodies.push(body);
        const created = makeAccount({
          id: 'acc-new',
          name: body.name,
          type: body.type,
          currency: body.currency,
          opening_balance_minor: body.opening_balance_minor,
          current_balance_minor: body.opening_balance_minor,
        });
        accounts = [created];
        return HttpResponse.json(created, { status: 201 });
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.textContent).toContain('No hay cuentas aún');
    });

    await click(findButton(container, 'Nueva cuenta')!);

    await waitFor(() => {
      expect(container.querySelector('#account-name')).not.toBeNull();
    });

    setInputValue(container.querySelector<HTMLInputElement>('#account-name')!, 'Ahorro viaje');
    setSelectValue(container.querySelector<HTMLSelectElement>('#account-type')!, 'savings');
    setSelectValue(container.querySelector<HTMLSelectElement>('#account-currency')!, 'USD');

    const balanceInput = container.querySelector<HTMLInputElement>('#account-opening-balance')!;
    act(() => balanceInput.focus());
    setInputValue(balanceInput, '1234,56');

    await submitForm(container.querySelector('dialog form')!);

    await waitFor(() => {
      expect(createBodies).toHaveLength(1);
    });
    expect(createBodies[0]).toEqual({
      name: 'Ahorro viaje',
      type: 'savings',
      currency: 'USD',
      opening_balance_minor: 123456,
    });

    await waitFor(() => {
      expect(container.textContent).toContain('Cuenta creada');
      expect(container.textContent).toContain('Ahorro viaje');
    });
  });

  it('edits an account and sends only the updated fields', async () => {
    let account = makeAccount({ name: 'Nómina' });
    let updateBody: AccountUpdate | null = null;

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({ accounts: [account], next_cursor: null })
      ),
      http.patch('http://localhost/api/accounts/acc-1', async ({ request }) => {
        const body = (await request.json()) as AccountUpdate;
        updateBody = body;
        account = {
          ...account,
          name: body.name ?? account.name,
          type: body.type ?? account.type,
          currency: body.currency ?? account.currency,
          opening_balance_minor: body.opening_balance_minor ?? account.opening_balance_minor,
          current_balance_minor: body.opening_balance_minor ?? account.current_balance_minor,
          updated_at: new Date().toISOString(),
        };
        return HttpResponse.json(account);
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.textContent).toContain('Nómina');
    });

    await click(findButton(container, 'Editar')!);

    await waitFor(() => {
      expect(container.querySelector<HTMLInputElement>('#account-name')?.value).toBe('Nómina');
    });

    setInputValue(container.querySelector<HTMLInputElement>('#account-name')!, 'Nómina enero');
    const balanceInput = container.querySelector<HTMLInputElement>('#account-opening-balance')!;
    act(() => balanceInput.focus());
    setInputValue(balanceInput, '2500,50');

    await submitForm(container.querySelector('dialog form')!);

    await waitFor(() => {
      expect(updateBody).not.toBeNull();
    });
    expect(updateBody).toEqual({
      name: 'Nómina enero',
      type: 'checking',
      currency: 'EUR',
      opening_balance_minor: 250050,
    });

    await waitFor(() => {
      expect(container.textContent).toContain('Cuenta actualizada');
      expect(container.textContent).toContain('Nómina enero');
    });
  });

  it('archives an account after confirmation and hides it from the active list', async () => {
    let account = makeAccount({ name: 'Nómina' });
    let archivedId: string | null = null;

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: account.archived_at ? [] : [account],
          next_cursor: null,
        })
      ),
      http.patch('http://localhost/api/accounts/:account_id/archive', ({ params }) => {
        archivedId = String(params.account_id);
        account = { ...account, archived_at: new Date().toISOString() };
        return new HttpResponse(null, { status: 204 });
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.textContent).toContain('Nómina');
    });

    await click(findButton(container, 'Archivar')!);

    await waitFor(() => {
      expect(container.querySelector('dialog')?.textContent).toContain('Archivar cuenta');
    });

    await click(findButton(container, 'Archivar cuenta')!);

    await waitFor(() => {
      expect(archivedId).toBe('acc-1');
    });
    await waitFor(() => {
      expect(container.textContent).toContain('Cuenta archivada');
      expect(container.textContent).toContain('No hay cuentas aún');
    });
  });
});
