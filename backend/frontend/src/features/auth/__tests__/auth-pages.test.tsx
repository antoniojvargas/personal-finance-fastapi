import { StrictMode, act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, RouterProvider, createMemoryRouter } from 'react-router';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { server } from '../../../api/__mocks__';
import { queryClient } from '../../../api/queryClient';
import LoginPage from '../pages/LoginPage';
import AuthVerifyPage from '../pages/AuthVerifyPage';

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
  window.history.replaceState({}, '', '/');
});

describe('LoginPage', () => {
  it('sends the magic link email and shows the "Revisa tu correo" screen', async () => {
    queryClient.clear();
    const requestBodies: Array<{ email: string }> = [];
    server.use(
      http.post('http://localhost/api/auth/magic-link', async ({ request }) => {
        requestBodies.push((await request.json()) as { email: string });
        return HttpResponse.json({ message: 'Magic link sent' }, { status: 202 });
      })
    );

    const container = render(
      <MemoryRouter initialEntries={['/login']}>
        <LoginPage />
      </MemoryRouter>
    );

    const input = container.querySelector<HTMLInputElement>('#email');
    expect(input).not.toBeNull();
    const valueSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    expect(valueSetter).toBeDefined();

    act(() => {
      valueSetter!.call(input, 'ana@example.com');
      input!.dispatchEvent(new Event('input', { bubbles: true }));
    });

    const form = container.querySelector('form');
    expect(form).not.toBeNull();
    await act(async () => {
      form!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    });

    await waitFor(() => {
      expect(container.textContent).toContain('Revisa tu correo');
    });

    expect(requestBodies).toEqual([{ email: 'ana@example.com' }]);
    expect(container.textContent).toContain('ana@example.com');

    const resendButton = Array.from(container.querySelectorAll('button')).find(button =>
      button.textContent?.includes('Reenviar')
    );
    expect(resendButton).toBeDefined();
    expect(resendButton?.disabled).toBe(true);
    expect(resendButton?.textContent).toMatch(/Reenviar enlace en \d+ s/);
  });
});

describe('AuthVerifyPage', () => {
  it('verifies a valid token once, strips it from the URL and redirects to /', async () => {
    window.history.replaceState({}, '', '/auth/verify?token=valid-token');
    const requests: Array<{ token: string }> = [];
    server.use(
      http.post('http://localhost/api/auth/verify', async ({ request }) => {
        requests.push((await request.json()) as { token: string });
        return HttpResponse.json({ message: 'ok' }, { status: 200 });
      })
    );

    const router = createMemoryRouter(
      [
        { path: '/auth/verify', element: <AuthVerifyPage /> },
        { path: '/', element: <main>Dashboard</main> },
      ],
      { initialEntries: ['/auth/verify?token=valid-token'] }
    );

    const container = render(
      <StrictMode>
        <RouterProvider router={router} />
      </StrictMode>
    );

    await waitFor(() => {
      expect(container.textContent).toContain('Dashboard');
    });

    expect(requests).toEqual([{ token: 'valid-token' }]);
    expect(router.state.location.pathname).toBe('/');
    // history.replaceState removed the token, keeping the verify path
    expect(window.location.pathname).toBe('/auth/verify');
    expect(window.location.search).toBe('');
  });

  it('shows an accessible error when the token is expired or already used', async () => {
    window.history.replaceState({}, '', '/auth/verify?token=expired-token');
    server.use(
      http.post('http://localhost/api/auth/verify', () =>
        HttpResponse.json(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: 'Invalid or expired magic link',
              details: [],
            },
          },
          { status: 401 }
        )
      )
    );

    const router = createMemoryRouter(
      [
        { path: '/auth/verify', element: <AuthVerifyPage /> },
        { path: '/', element: <main>Dashboard</main> },
      ],
      { initialEntries: ['/auth/verify?token=expired-token'] }
    );

    const container = render(
      <StrictMode>
        <RouterProvider router={router} />
      </StrictMode>
    );

    await waitFor(() => {
      expect(container.querySelector('[role="alert"]')).not.toBeNull();
    });

    const alert = container.querySelector('[role="alert"]')!;
    expect(alert.textContent).toContain('Enlace inválido o caducado');
    expect(alert.textContent).toContain('caducado o ya fue utilizado');

    const backLink = alert.querySelector('a');
    expect(backLink?.getAttribute('href')).toBe('/login');
    expect(backLink?.textContent).toContain('Solicitar nuevo enlace');

    expect(router.state.location.pathname).toBe('/auth/verify');
    expect(window.location.pathname).toBe('/auth/verify');
    expect(window.location.search).toBe('');
  });
});
