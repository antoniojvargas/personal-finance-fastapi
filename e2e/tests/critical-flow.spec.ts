import { expect, test } from '@playwright/test';
import { login } from '../helpers/auth';

test.describe('Critical user flow', () => {
  test('logs in via email, creates account, adds and categorizes expense, creates budget and verifies updated progress', async ({
    page,
  }) => {
    const uniqueEmail = `e2e-critical-${Date.now()}@example.com`;
    const accountName = 'Cuenta Principal E2E';
    const expenseDescription = 'Supermercado E2E';

    // 1. Login via real magic-link email flow (Mailpit)
    await login(page, uniqueEmail);

    // 2. Create account on /accounts
    await page.getByRole('link', { name: 'Cuentas' }).click();
    await expect(page).toHaveURL(/\/accounts/);

    await page.getByRole('button', { name: 'Nueva cuenta' }).click();
    const accountDialog = page.getByRole('dialog');
    await expect(accountDialog).toBeVisible();

    await accountDialog.getByLabel('Nombre').fill(accountName);
    await accountDialog.getByLabel('Tipo').selectOption('checking');
    await accountDialog.getByLabel('Moneda').selectOption('EUR');
    await accountDialog.getByLabel('Saldo inicial').fill('1000,00');
    await accountDialog.getByRole('button', { name: 'Crear cuenta' }).click();

    await expect(accountDialog).toBeHidden();
    await expect(page.getByRole('heading', { name: accountName })).toBeVisible();

    // 3. Add an expense on /transactions
    await page.getByRole('link', { name: 'Transacciones' }).click();
    await expect(page).toHaveURL(/\/transactions/);

    await page.getByRole('button', { name: 'Nueva transacción' }).first().click();
    const txnDialog = page.getByRole('dialog');
    await expect(txnDialog).toBeVisible();

    await txnDialog.getByLabel('Importe').fill('-80,00');
    await txnDialog.getByLabel('Descripción').fill(expenseDescription);
    await txnDialog.getByRole('button', { name: 'Crear transacción' }).click();

    await expect(txnDialog).toBeHidden();
    await expect(page.getByText(expenseDescription).first()).toBeVisible();

    // 4. Categorize the expense inline as "Food"
    const categorySelect = page.getByLabel(`Categoría de ${expenseDescription}`);
    await expect(categorySelect).toBeVisible();
    await categorySelect.selectOption({ label: 'Food' });
    await expect(categorySelect.locator('option:checked')).toHaveText('Food');

    // 5. Create a 100 EUR monthly budget for "Food" on /budgets
    await page.getByRole('link', { name: 'Presupuestos' }).click();
    await expect(page).toHaveURL(/\/budgets/);

    await page.getByRole('button', { name: 'Nuevo presupuesto' }).click();
    const budgetDialog = page.getByRole('dialog');
    await expect(budgetDialog).toBeVisible();

    const categoryCombobox = budgetDialog.locator('#new-budget-category');
    await categoryCombobox.click();
    await categoryCombobox.fill('Food');
    await page.getByRole('option', { name: 'Food', exact: true }).click();

    await budgetDialog.locator('#new-budget-limit').fill('100,00');
    await budgetDialog.getByRole('button', { name: 'Crear presupuesto' }).click();

    await expect(budgetDialog).toBeHidden();

    // 6. Verify updated budget progress (80 EUR spent of 100 EUR limit = 80% warning)
    const progressBar = page.getByRole('progressbar', { name: 'Progreso de Food' });
    await expect(progressBar).toBeVisible();
    await expect(progressBar).toHaveAttribute('aria-valuenow', '80');
    await expect(progressBar).toHaveAttribute('data-status', 'warning');
    await expect(page.getByText('80% utilizado')).toBeVisible();
    await expect(page.getByText('Aviso ≥ 80%')).toBeVisible();
  });
});
