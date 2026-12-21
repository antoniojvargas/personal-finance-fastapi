import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { login } from '../helpers/auth';

const WCAG_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

async function expectNoA11yViolations(page: Page, pageName: string): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  const formatted = results.violations.map(violation => ({
    id: violation.id,
    impact: violation.impact,
    help: violation.help,
    helpUrl: violation.helpUrl,
    nodes: violation.nodes.map(node => ({
      target: node.target,
      summary: node.failureSummary,
    })),
  }));

  expect.soft(
    formatted,
    `Accessibility violations on ${pageName}:\n${JSON.stringify(formatted, null, 2)}`
  ).toEqual([]);
}

test.describe('Accessibility audit (@axe-core/playwright)', () => {
  test('has no WCAG 2.0/2.1 A/AA violations on login, transactions, imports and reports', async ({
    page,
  }) => {
    // 1. Login page (unauthenticated)
    await page.goto('/login');
    await expect(page.getByRole('button', { name: 'Enviar enlace mágico' })).toBeVisible();
    await expectNoA11yViolations(page, '/login');

    // 2. Authenticate and seed data so tables/charts render real content
    const uniqueEmail = `e2e-a11y-${Date.now()}@example.com`;
    await login(page, uniqueEmail);

    await page.getByRole('link', { name: 'Cuentas' }).click();
    await expect(page).toHaveURL(/\/accounts/);
    await page.getByRole('button', { name: 'Nueva cuenta' }).click();
    const accountDialog = page.getByRole('dialog');
    await accountDialog.getByLabel('Nombre').fill('Cuenta A11y');
    await accountDialog.getByLabel('Tipo').selectOption('checking');
    await accountDialog.getByLabel('Moneda').selectOption('EUR');
    await accountDialog.getByLabel('Saldo inicial').fill('1000,00');
    await accountDialog.getByRole('button', { name: 'Crear cuenta' }).click();
    await expect(accountDialog).toBeHidden();

    // 3. Transactions page (/transactions) with a real expense row
    await page.getByRole('link', { name: 'Transacciones' }).click();
    await expect(page).toHaveURL(/\/transactions/);
    await page.getByRole('button', { name: 'Nueva transacción' }).first().click();
    const txnDialog = page.getByRole('dialog');
    await txnDialog.getByLabel('Descripción').fill('Compra A11y');
    await txnDialog.getByLabel('Importe').fill('-45,00');
    await txnDialog.getByRole('button', { name: 'Crear transacción' }).click();
    await expect(txnDialog).toBeHidden();
    await expect(page.getByText('Compra A11y').first()).toBeVisible();

    await expectNoA11yViolations(page, '/transactions');

    // 4. Imports page (/imports)
    await page.getByRole('link', { name: 'Importar' }).click();
    await expect(page).toHaveURL(/\/imports/);
    await expect(page.getByRole('heading', { name: 'Importar CSV' })).toBeVisible();
    await expectNoA11yViolations(page, '/imports');

    // 5. Reports page (/reports) with real chart and table data
    await page.getByRole('link', { name: 'Reportes' }).click();
    await expect(page).toHaveURL(/\/reports/);
    await expect(page.getByRole('heading', { name: 'Reportes' })).toBeVisible();
    await expectNoA11yViolations(page, '/reports');
  });
});
