import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router';
import { QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import DashboardPage from '../pages/DashboardPage';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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

async function waitFor(assertion: () => void, timeout = 3000): Promise<void> {
  const startedAt = Date.now();
  let lastError: unknown;
  while (Date.now() - startedAt < timeout) {
    try {
      assertion();
      return;
    } catch (error) {
      lastError = error;
      await act(async () => {
        await new Promise(resolve => setTimeout(resolve, 15));
      });
    }
  }
  throw lastError;
}

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  while (mounted.length > 0) {
    const entry = mounted.pop()!;
    act(() => {
      entry.root.unmount();
    });
    entry.container.remove();
  }
  queryClient.clear();
});

describe('DashboardPage', () => {
  it('renders accounts, recent transactions and cashflow using real API envelopes without mixing currencies', async () => {
    const currentMonth = new Date().toISOString().slice(0, 7);

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: [
            {
              id: 'acc-eur',
              name: 'Cuenta Principal',
              type: 'checking',
              currency: 'EUR',
              opening_balance_minor: 100000,
              current_balance_minor: 150000,
              archived_at: null,
              created_at: '2026-01-01T00:00:00Z',
              updated_at: '2026-01-01T00:00:00Z',
            },
            {
              id: 'acc-usd',
              name: 'Cuenta USD',
              type: 'savings',
              currency: 'USD',
              opening_balance_minor: 50000,
              current_balance_minor: 80000,
              archived_at: null,
              created_at: '2026-01-01T00:00:00Z',
              updated_at: '2026-01-01T00:00:00Z',
            },
          ],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/transactions', () =>
        HttpResponse.json({
          transactions: [
            {
              id: 'tx-1',
              account_id: 'acc-eur',
              category_id: null,
              booked_on: `${currentMonth}-10`,
              amount_minor: -4550,
              description: 'Supermercado Central',
              notes: null,
              import_hash: null,
              transfer_id: null,
              created_at: `${currentMonth}-10T10:00:00Z`,
              updated_at: `${currentMonth}-10T10:00:00Z`,
            },
          ],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/reports/cashflow', () =>
        HttpResponse.json({
          months: [
            {
              month: currentMonth,
              currency: 'EUR',
              income_minor: 200000,
              expense_minor: 4550,
              net_minor: 195450,
            },
          ],
        })
      )
    );

    const container = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <DashboardPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(container.textContent).toContain('Panel de control');
      expect(container.textContent).toContain('Cuenta Principal');
      expect(container.textContent).toContain('Cuenta USD');
      expect(container.textContent).toContain('Supermercado Central');
    });

    // Separate per-currency totals (1.500,00 EUR and 800,00 USD)
    expect(container.textContent).toMatch(/1500,00\s*€|1\.500,00\s*€/);
    expect(container.textContent).toMatch(/800,00\s*US\$|800,00\s*\$/);
    // Cashflow from /api/reports/cashflow
    expect(container.textContent).toMatch(/2000,00\s*€|2\.000,00\s*€/);
    expect(container.textContent).toMatch(/45,50\s*€/);
  });
});
