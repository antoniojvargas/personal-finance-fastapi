import { expect, test } from '@playwright/test';

test.describe('Smoke suite', { tag: '@smoke' }, () => {
  test('renders login page for unauthenticated visitors', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole('heading', { name: 'Personal Finance' })).toBeVisible();
    await expect(page.getByLabel('Correo electrónico')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Enviar enlace mágico' })).toBeVisible();
  });

  test('responds healthy on GET /api/health', async ({ request }) => {
    const response = await request.get('/api/health');
    expect(response.status()).toBe(200);

    const body = (await response.json()) as {
      status: string;
      checks?: Record<string, string>;
    };
    expect(body.status).toBe('healthy');
  });

  test('rejects WebSocket connection to /api/ws without session cookie', async ({ page }) => {
    await page.goto('/login');

    const result = await page.evaluate(
      () =>
        new Promise<{
          opened: boolean;
          errored: boolean;
          code: number | null;
        }>(resolve => {
          const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
          const ws = new WebSocket(`${protocol}//${window.location.host}/api/ws`);
          let opened = false;
          let errored = false;
          let settled = false;

          const finish = (code: number | null) => {
            if (settled) return;
            settled = true;
            resolve({ opened, errored, code });
          };

          const timeoutId = window.setTimeout(() => {
            ws.close();
            finish(null);
          }, 5000);

          ws.onopen = () => {
            opened = true;
            window.clearTimeout(timeoutId);
            ws.close(1000);
            finish(1000);
          };

          ws.onerror = () => {
            errored = true;
          };

          ws.onclose = event => {
            window.clearTimeout(timeoutId);
            finish(event.code);
          };
        })
    );

    expect(result.opened).toBe(false);
    expect(result.errored || (result.code !== null && result.code !== 1000)).toBe(true);
  });
});
