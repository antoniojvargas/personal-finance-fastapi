import { expect, test } from '@playwright/test';
import { login } from '../helpers/auth';

test.describe('Realtime multi-tab sync', () => {
  test('shows a transaction created in one tab automatically in a second open tab', async ({
    context,
    page: tabA,
  }) => {
    const uniqueEmail = `e2e-realtime-${Date.now()}@example.com`;
    const accountName = 'Cuenta Realtime E2E';
    const description = 'Café tiempo real E2E';

    // 1. Authenticate in tab A (session cookie is shared across the browser context)
    await login(tabA, uniqueEmail);

    // 2. Create an account so transactions can be recorded
    await tabA.getByRole('link', { name: 'Cuentas' }).click();
    await expect(tabA).toHaveURL(/\/accounts/);

    await tabA.getByRole('button', { name: 'Nueva cuenta' }).click();
    const accountDialog = tabA.getByRole('dialog');
    await accountDialog.getByLabel('Nombre').fill(accountName);
    await accountDialog.getByLabel('Tipo').selectOption('checking');
    await accountDialog.getByLabel('Moneda').selectOption('EUR');
    await accountDialog.getByLabel('Saldo inicial').fill('500,00');
    await accountDialog.getByRole('button', { name: 'Crear cuenta' }).click();
    await expect(accountDialog).toBeHidden();

    // 3. Open /transactions in both tab A and tab B
    await tabA.getByRole('link', { name: 'Transacciones' }).click();
    await expect(tabA).toHaveURL(/\/transactions/);
    await expect(tabA.getByRole('button', { name: 'Nueva transacción' }).first()).toBeVisible();

    const tabB = await context.newPage();
    try {
      await tabB.goto('/transactions');
      await expect(tabB).toHaveURL(/\/transactions/);
      await expect(tabB.getByRole('button', { name: 'Nueva transacción' }).first()).toBeVisible();
      await expect(tabB.getByText(description)).toHaveCount(0);

      // 4. Create a transaction in tab A
      await tabA.getByRole('button', { name: 'Nueva transacción' }).first().click();
      const txnDialog = tabA.getByRole('dialog');
      await expect(txnDialog).toBeVisible();

      await txnDialog.getByLabel('Importe').fill('-42,50');
      await txnDialog.getByLabel('Descripción').fill(description);
      await txnDialog.getByRole('button', { name: 'Crear transacción' }).click();

      await expect(txnDialog).toBeHidden();
      await expect(tabA.getByText(description).first()).toBeVisible();

      // 5. Verify it appears automatically in tab B without reloading
      await expect(tabB.getByText(description).first()).toBeVisible({ timeout: 10_000 });
    } finally {
      await tabB.close();
    }
  });
});
