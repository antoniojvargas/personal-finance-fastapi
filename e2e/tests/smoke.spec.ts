import { expect, test } from '@playwright/test';

test.describe('E2E smoke', () => {
  test('redirects unauthenticated visitors to /login', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole('heading')).toBeVisible();
  });
});
