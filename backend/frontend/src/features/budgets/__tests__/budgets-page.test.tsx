import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import type { components } from '../../../api/types';
import BudgetsPage from '../pages/BudgetsPage';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Budget = components['schemas']['BudgetOut'];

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
      <BudgetsPage />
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

function setInputValue(input: HTMLInputElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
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

function makeBudget(overrides: Partial<Budget> = {}): Budget {
  const now = new Date().toISOString();
  const limit = overrides.limit_minor ?? 10000;
  const spent = overrides.spent_minor ?? 5000;
  return {
    id: 'budget-1',
    user_id: 'user-1',
    category_id: 'cat-1',
    category_name: 'Comida',
    month: '2026-12-01',
    limit_minor: limit,
    spent_minor: spent,
    remaining_minor: limit - spent,
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

beforeEach(() => {
  queryClient.clear();
  server.use(
    http.get('http://localhost/api/auth/me', () =>
      HttpResponse.json({
        id: 'user-1',
        email: 'user@example.com',
        display_name: 'Antonio',
        base_currency: 'EUR',
        timezone: 'Europe/Madrid',
        created_at: new Date().toISOString(),
      })
    ),
    http.get('http://localhost/api/categories', () =>
      HttpResponse.json([
        {
          id: 'cat-1',
          user_id: 'user-1',
          name: 'Comida',
          kind: 'expense',
          parent_id: null,
          children: [],
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ])
    )
  );
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
});

describe('BudgetsPage', () => {
  it('renders category progress bars with mint (<80%), amber (>=80%) and coral (>100%) thresholds', async () => {
    server.use(
      http.get('http://localhost/api/budgets', () =>
        HttpResponse.json({
          budgets: [
            makeBudget({
              id: 'b-ok',
              category_name: 'Transporte',
              limit_minor: 10000,
              spent_minor: 5000,
            }),
            makeBudget({
              id: 'b-warn',
              category_name: 'Comida',
              limit_minor: 10000,
              spent_minor: 8000,
            }),
            makeBudget({
              id: 'b-over',
              category_name: 'Ocio',
              limit_minor: 10000,
              spent_minor: 12500,
            }),
          ],
        })
      )
    );

    const container = renderPage();

    await waitFor(() => {
      expect(container.textContent).toContain('Transporte');
      expect(container.textContent).toContain('Comida');
      expect(container.textContent).toContain('Ocio');
    });

    const okBar = container.querySelector('[aria-label="Progreso de Transporte"]');
    const warnBar = container.querySelector('[aria-label="Progreso de Comida"]');
    const overBar = container.querySelector('[aria-label="Progreso de Ocio"]');

    expect(okBar?.getAttribute('data-status')).toBe('on_track');
    expect(okBar?.getAttribute('aria-valuenow')).toBe('50');
    expect(okBar?.firstElementChild?.className).toContain('bg-mint');

    expect(warnBar?.getAttribute('data-status')).toBe('warning');
    expect(warnBar?.getAttribute('aria-valuenow')).toBe('80');
    expect(warnBar?.firstElementChild?.className).toContain('bg-amber');
    expect(container.textContent).toContain('Aviso ≥ 80%');

    expect(overBar?.getAttribute('data-status')).toBe('exceeded');
    expect(overBar?.getAttribute('aria-valuenow')).toBe('100');
    expect(overBar?.firstElementChild?.className).toContain('bg-coral');
    expect(container.textContent).toContain('Superado');
  });

  it('fetches budgets for the newly selected month when changing month', async () => {
    const requestedMonths: string[] = [];

    server.use(
      http.get('http://localhost/api/budgets', ({ request }) => {
        const month = new URL(request.url).searchParams.get('month') ?? '';
        requestedMonths.push(month);
        if (month === '2026-06') {
          return HttpResponse.json({
            budgets: [
              makeBudget({
                id: 'b-jun',
                category_name: 'Vacaciones',
                month: '2026-06-01',
                limit_minor: 50000,
                spent_minor: 10000,
              }),
            ],
          });
        }
        return HttpResponse.json({ budgets: [] });
      })
    );

    const container = renderPage();

    await waitFor(() => {
      expect(requestedMonths.length).toBeGreaterThanOrEqual(1);
    });

    const monthInput = container.querySelector<HTMLInputElement>('input[type="month"]');
    expect(monthInput).not.toBeNull();
    setInputValue(monthInput!, '2026-06');

    await waitFor(() => {
      expect(requestedMonths).toContain('2026-06');
      expect(container.textContent).toContain('Vacaciones');
    });

    const nextMonthBtn = container.querySelector<HTMLButtonElement>(
      'button[aria-label="Mes siguiente"]'
    );
    expect(nextMonthBtn).not.toBeNull();
    await click(nextMonthBtn!);

    await waitFor(() => {
      expect(requestedMonths).toContain('2026-07');
    });
  });

  it('edits a category budget limit inline and updates the threshold status', async () => {
    let currentLimit = 10000;
    let patchedLimit: number | null = null;

    server.use(
      http.get('http://localhost/api/budgets', () =>
        HttpResponse.json({
          budgets: [
            makeBudget({
              id: 'b-edit',
              category_name: 'Comida',
              limit_minor: currentLimit,
              spent_minor: 9000, // 90% warning initially
            }),
          ],
        })
      ),
      http.patch('http://localhost/api/budgets/:budget_id', async ({ request }) => {
        const body = (await request.json()) as { limit_minor: number };
        patchedLimit = body.limit_minor;
        currentLimit = body.limit_minor;
        return HttpResponse.json(
          makeBudget({
            id: 'b-edit',
            category_name: 'Comida',
            limit_minor: currentLimit,
            spent_minor: 9000,
          })
        );
      })
    );

    const container = renderPage();

    await waitFor(() => {
      const bar = container.querySelector('[aria-label="Progreso de Comida"]');
      expect(bar?.getAttribute('data-status')).toBe('warning');
    });

    const editBtn = findButton(container, 'Editar límite');
    expect(editBtn).toBeDefined();
    await click(editBtn!);

    const limitInput = container.querySelector<HTMLInputElement>('#budget-limit-b-edit');
    expect(limitInput).not.toBeNull();
    setInputValue(limitInput!, '200,00');

    const form = limitInput!.closest('form');
    expect(form).not.toBeNull();
    await submitForm(form!);

    await waitFor(() => {
      expect(patchedLimit).toBe(20000);
      const bar = container.querySelector('[aria-label="Progreso de Comida"]');
      expect(bar?.getAttribute('data-status')).toBe('on_track');
      expect(bar?.getAttribute('aria-valuenow')).toBe('45');
    });
  });
});
