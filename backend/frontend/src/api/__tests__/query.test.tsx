import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { type QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { invalidate, queryKeys, ROOT_KEY } from '../keys';
import { createQueryClient } from '../queryClient';
import { meQueryOptions, useMe } from '../../features/auth/hooks/useMe';
import { useLogout } from '../../features/auth/hooks/useLogout';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function mountWithProviders(element: ReactElement, client: QueryClient, initialEntry = '/') {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[initialEntry]}>{element}</MemoryRouter>
      </QueryClientProvider>
    );
  });
  mounted.push({ root, container });
  return container;
}

function flushOnce(): Promise<void> {
  return act(async () => {
    await new Promise(resolve => setTimeout(resolve, 0));
  });
}

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
  vi.restoreAllMocks();
});

describe('queryKeys and invalidate helpers', () => {
  it('prefixes every module key with ROOT_KEY', () => {
    expect(ROOT_KEY).toEqual(['finance']);
    expect(queryKeys.auth.me()).toEqual(['finance', 'auth', 'me']);
    expect(queryKeys.auth.session()).toEqual(['finance', 'auth', 'session']);
    expect(queryKeys.accounts.all()).toEqual(['finance', 'accounts', 'list']);
    expect(queryKeys.accounts.all({ include_archived: true })).toEqual([
      'finance',
      'accounts',
      'list',
      { include_archived: true },
    ]);
    expect(queryKeys.accounts.detail('acc-1')).toEqual(['finance', 'accounts', 'detail', 'acc-1']);
    expect(queryKeys.categories.all()).toEqual(['finance', 'categories', 'list', {}]);
    expect(queryKeys.categories.tree()).toEqual(['finance', 'categories', 'tree']);
    expect(queryKeys.transactions.infiniteAll()).toEqual(['finance', 'transactions', 'infinite']);
    expect(queryKeys.transactions.infinite({ q: 'coffee' })).toEqual([
      'finance',
      'transactions',
      'infinite',
      { q: 'coffee' },
    ]);
    expect(queryKeys.budgets.all({ period: '2025-01' })).toEqual([
      'finance',
      'budgets',
      'list',
      { period: '2025-01' },
    ]);
    expect(queryKeys.transfers.detail('tr-1')).toEqual(['finance', 'transfers', 'detail', 'tr-1']);
    expect(queryKeys.reports.spending({ from: '2025-01-01', to: '2025-01-31' })).toEqual([
      'finance',
      'reports',
      'spending',
      { from: '2025-01-01', to: '2025-01-31' },
    ]);
    expect(queryKeys.reports.cashFlow({ months: 6, currency: 'EUR' })).toEqual([
      'finance',
      'reports',
      'cash-flow',
      { months: 6, currency: 'EUR' },
    ]);
    expect(queryKeys.imports.all()).toEqual(['finance', 'imports', 'list']);
    expect(queryKeys.imports.detail('job-1')).toEqual(['finance', 'imports', 'detail', 'job-1']);
    expect(queryKeys.realtime.status()).toEqual(['finance', 'realtime', 'status']);
  });

  it('exposes expected invalidate prefixes', () => {
    expect(invalidate.auth()).toEqual(['finance', 'auth', 'me']);
    expect(invalidate.accounts()).toEqual(['finance', 'accounts', 'list']);
    expect(invalidate.categories()).toEqual(['finance', 'categories', 'list', {}]);
    expect(invalidate.transactions()).toEqual(['finance', 'transactions', 'list', {}]);
    expect(invalidate.budgets()).toEqual(['finance', 'budgets', 'list', {}]);
    expect(invalidate.transfers()).toEqual(['finance', 'transfers', 'list', {}]);
    expect(invalidate.reports()).toEqual(['finance', 'reports']);
    expect(invalidate.imports()).toEqual(['finance', 'imports', 'list']);
    expect(invalidate.realtime()).toEqual(['finance', 'realtime']);
  });
});

describe('createQueryClient defaults', () => {
  it('fixes cache, refetch, and mutation defaults', () => {
    const client = createQueryClient();
    const defaults = client.getDefaultOptions();

    expect(defaults.queries?.staleTime).toBe(30_000);
    expect(defaults.queries?.gcTime).toBe(5 * 60 * 1000);
    expect(defaults.queries?.refetchOnWindowFocus).toBe(false);
    expect(defaults.queries?.refetchOnReconnect).toBe(false);
    expect(defaults.queries?.throwOnError).toBe(false);
    expect(defaults.mutations?.retry).toBe(false);
    expect(defaults.mutations?.throwOnError).toBe(false);
  });

  it('retries only 5xx or unknown errors up to 3 attempts and never retries 4xx', () => {
    const client = createQueryClient();
    const retry = client.getDefaultOptions().queries?.retry;
    expect(typeof retry).toBe('function');
    // eslint-disable-next-line no-unused-vars -- parameter names document retry signature
    const retryFn = retry as (failureCount: number, error: unknown) => boolean;

    // ApiError-shaped objects
    expect(retryFn(0, { status: 401 })).toBe(false);
    expect(retryFn(0, { status: 404 })).toBe(false);
    expect(retryFn(0, { status: 422 })).toBe(false);
    expect(retryFn(0, { status: 500 })).toBe(true);
    expect(retryFn(2, { status: 503 })).toBe(true);
    expect(retryFn(3, { status: 503 })).toBe(false);

    // Raw Response instances
    expect(retryFn(0, new Response(null, { status: 429 }))).toBe(false);
    expect(retryFn(0, new Response(null, { status: 502 }))).toBe(true);
    expect(retryFn(3, new Response(null, { status: 502 }))).toBe(false);

    // Network / unknown errors
    expect(retryFn(0, new Error('Network down'))).toBe(true);
    expect(retryFn(2, new Error('Network down'))).toBe(true);
    expect(retryFn(3, new Error('Network down'))).toBe(false);
  });
});

describe('useMe and meQueryOptions', () => {
  it('uses queryKeys.auth.me() and caches profile returned by /api/auth/me', async () => {
    const profile = {
      id: 'user-1',
      email: 'me@example.com',
      display_name: 'Me',
      base_currency: 'EUR',
      timezone: 'Europe/Madrid',
      created_at: '2025-01-01T00:00:00Z',
    };
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response(JSON.stringify(profile), { status: 200 }));

    const client = createQueryClient();
    expect(meQueryOptions.queryKey).toEqual(queryKeys.auth.me());

    function MeConsumer() {
      const { data, isSuccess } = useMe();
      return <span data-testid="email">{isSuccess ? data.email : 'loading'}</span>;
    }

    const container = mountWithProviders(<MeConsumer />, client);
    await vi.waitFor(async () => {
      await flushOnce();
      expect(container.querySelector('[data-testid="email"]')?.textContent).toBe('me@example.com');
    });

    expect(client.getQueryData(queryKeys.auth.me())).toEqual(profile);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(String(fetchSpy.mock.calls[0][0])).toBe('http://localhost/api/auth/me');
  });
});

describe('useLogout', () => {
  it.each([
    {
      label: 'success',
      response: () => new Response(JSON.stringify({ message: 'ok' }), { status: 200 }),
    },
    {
      label: 'failure',
      response: () =>
        new Response(
          JSON.stringify({ error: { code: 'INTERNAL_ERROR', message: 'fail', details: [] } }),
          { status: 500 }
        ),
    },
  ])('clears entire QueryClient cache and redirects to /login on $label', async ({ response }) => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => response());
    const client = createQueryClient();
    client.setQueryData(queryKeys.auth.me(), { id: 'u-1', email: 'a@b.com' });
    client.setQueryData(queryKeys.accounts.all(), [{ id: 'acc-1' }]);

    function LogoutButton() {
      const logout = useLogout();
      return (
        <button type="button" onClick={() => logout.mutate()}>
          Sign out
        </button>
      );
    }

    const container = mountWithProviders(
      <Routes>
        <Route path="/" element={<LogoutButton />} />
        <Route path="/login" element={<span data-testid="login-page">Login</span>} />
      </Routes>,
      client,
      '/'
    );

    const button = container.querySelector('button');
    expect(button).not.toBeNull();
    act(() => {
      button?.click();
    });
    await vi.waitFor(async () => {
      await flushOnce();
      expect(container.querySelector('[data-testid="login-page"]')?.textContent).toBe('Login');
    });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(String(fetchSpy.mock.calls[0][0])).toBe('http://localhost/api/auth/logout');
    expect(client.getQueryCache().getAll()).toHaveLength(0);
  });
});
