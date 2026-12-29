import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import ReportsPage from '../pages/ReportsPage';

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

function renderPage(): HTMLElement {
  return render(
    <QueryClientProvider client={queryClient}>
      <ReportsPage />
    </QueryClientProvider>
  );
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

function setSelectValue(select: HTMLSelectElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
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

describe('ReportsPage', () => {
  it('renders spending horizontal bar charts with textual tables and monthly cashflow separated by currency', async () => {
    server.use(
      http.get('http://localhost/api/reports/spending', () =>
        HttpResponse.json({
          items: [
            { group: 'Comida (EUR)', amount_minor: 45000, count: 8 },
            { group: 'Transporte (EUR)', amount_minor: 15000, count: 4 },
            { group: 'Software (USD)', amount_minor: 10000, count: 2 },
          ],
          total_minor: 70000,
        })
      ),
      http.get('http://localhost/api/reports/cashflow', () =>
        HttpResponse.json({
          months: [
            {
              month: '2026-11',
              income_minor: 250000,
              expense_minor: 120000,
              net_minor: 130000,
              currency: 'EUR',
            },
            {
              month: '2026-11',
              income_minor: 100000,
              expense_minor: 30000,
              net_minor: 70000,
              currency: 'USD',
            },
          ],
        })
      )
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.querySelector('[data-testid="spending-currency-EUR"]')).not.toBeNull();
      expect(container.querySelector('[data-testid="spending-currency-USD"]')).not.toBeNull();
      expect(container.querySelector('[data-testid="cashflow-currency-EUR"]')).not.toBeNull();
      expect(container.querySelector('[data-testid="cashflow-currency-USD"]')).not.toBeNull();
    });

    // Verify textual table alternative for EUR spending
    const eurTable = container.querySelector(
      'table[aria-label="Detalle textual de gasto por categoría en EUR"]'
    );
    expect(eurTable).not.toBeNull();
    expect(eurTable?.textContent).toContain('Comida');
    expect(eurTable?.textContent).toContain('75.0%');
    expect(eurTable?.textContent).toContain('Transporte');
    expect(eurTable?.textContent).toContain('25.0%');
    // USD category must NOT be mixed into the EUR table
    expect(eurTable?.textContent).not.toContain('Software');

    // Verify horizontal bar chart ARIA label (no pie chart)
    const eurChart = container.querySelector(
      '[role="img"][aria-label="Gráfico de barras horizontales de gasto por categoría en EUR"]'
    );
    expect(eurChart).not.toBeNull();

    // Verify USD spending section has its own table
    const usdTable = container.querySelector(
      'table[aria-label="Detalle textual de gasto por categoría en USD"]'
    );
    expect(usdTable?.textContent).toContain('Software');
    expect(usdTable?.textContent).toContain('100.0%');
  });

  it('refetches cashflow report when changing the months window', async () => {
    const requestedMonths: string[] = [];

    server.use(
      http.get('http://localhost/api/reports/spending', () =>
        HttpResponse.json({ items: [], total_minor: 0 })
      ),
      http.get('http://localhost/api/reports/cashflow', ({ request }) => {
        const months = new URL(request.url).searchParams.get('months') ?? '';
        requestedMonths.push(months);
        return HttpResponse.json({ months: [] });
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(requestedMonths).toContain('12');
    });

    const monthsSelect = container.querySelector<HTMLSelectElement>('#reports-months');
    expect(monthsSelect).not.toBeNull();
    setSelectValue(monthsSelect!, '6');

    await waitFor(() => {
      expect(requestedMonths).toContain('6');
    });
  });
});
