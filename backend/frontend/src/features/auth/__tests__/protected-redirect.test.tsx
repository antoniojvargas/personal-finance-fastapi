import { StrictMode, act } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from 'react-router';
import { http, HttpResponse } from 'msw';
import { afterEach, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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

afterEach(() => {
  queryClient.clear();
});

it('redirects to /login when the protected loader gets a 401', async () => {
  queryClient.clear();
  window.history.replaceState({}, '', '/');

  let meRequests = 0;
  server.use(
    http.get('http://localhost/api/auth/me', () => {
      meRequests += 1;
      return HttpResponse.json(
        { error: { code: 'UNAUTHORIZED', message: 'Not authenticated', details: [] } },
        { status: 401 }
      );
    })
  );

  const { router } = await import('../../../routes');

  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);

  try {
    await act(async () => {
      root.render(
        <StrictMode>
          <QueryClientProvider client={queryClient}>
            <RouterProvider router={router} />
          </QueryClientProvider>
        </StrictMode>
      );
    });

    await waitFor(() => {
      expect(window.location.pathname).toBe('/login');
      expect(container.querySelector('#email')).not.toBeNull();
    });

    expect(container.textContent).toContain('Inicia sesión o crea tu cuenta con tu correo');
    expect(meRequests).toBeGreaterThanOrEqual(1);
  } finally {
    act(() => {
      root.unmount();
    });
    container.remove();
    router.dispose();
    queryClient.clear();
  }
});
