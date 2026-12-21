import { expect, test } from '@playwright/test';
import { login } from '../helpers/auth';

test.describe('Responsive layout at 360px', () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test('renders transactions as cards and keeps reports readable without horizontal overflow', async ({
    page,
  }) => {
    const uniqueEmail = `e2e-mobile-${Date.now()}@example.com`;
    const accountName = 'Cuenta Móvil';
    const description = 'Supermercado Barrio Central';

    await login(page, uniqueEmail);

    // Seed account
    await page.getByRole('button', { name: 'Abrir menú' }).click();
    await page.getByRole('link', { name: 'Cuentas' }).click();
    await expect(page).toHaveURL(/\/accounts/);

    await page.getByRole('button', { name: 'Nueva cuenta' }).click();
    const accountDialog = page.getByRole('dialog');
    await accountDialog.getByLabel('Nombre').fill(accountName);
    await accountDialog.getByLabel('Tipo').selectOption('checking');
    await accountDialog.getByLabel('Moneda').selectOption('EUR');
    await accountDialog.getByLabel('Saldo inicial').fill('500,00');
    await accountDialog.getByRole('button', { name: 'Crear cuenta' }).click();
    await expect(accountDialog).toBeHidden();

    // Seed transaction and verify card layout on /transactions
    await page.getByRole('button', { name: 'Abrir menú' }).click();
    await page.getByRole('link', { name: 'Transacciones' }).click();
    await expect(page).toHaveURL(/\/transactions/);

    await page.getByRole('button', { name: 'Nueva transacción' }).first().click();
    const txnDialog = page.getByRole('dialog');
    await txnDialog.getByLabel('Descripción').fill(description);
    await txnDialog.getByLabel('Importe').fill('-64,50');
    await txnDialog.getByRole('button', { name: 'Crear transacción' }).click();
    await expect(txnDialog).toBeHidden();

    await expect(page.getByTestId('transactions-table-header')).toBeHidden();
    const card = page.getByTestId('transaction-row').first();
    await expect(card).toBeVisible();
    await expect(card.getByText(description)).toBeVisible();
    await expect(card.getByLabel(`Categoría de ${description}`)).toBeVisible();

    const txnOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    expect(txnOverflow, 'Horizontal overflow on /transactions at 360px').toBeLessThanOrEqual(0);

    // Verify /reports charts and tables fit without page-level horizontal overflow
    await page.getByRole('button', { name: 'Abrir menú' }).click();
    await page.getByRole('link', { name: 'Reportes' }).click();
    await expect(page).toHaveURL(/\/reports/);
    await expect(page.getByRole('heading', { name: 'Reportes' })).toBeVisible();
    await expect(page.getByTestId('spending-currency-EUR')).toBeVisible();
    await expect(page.getByTestId('cashflow-currency-EUR')).toBeVisible();

    const reportsOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    expect(reportsOverflow, 'Horizontal overflow on /reports at 360px').toBeLessThanOrEqual(0);
  });
});
