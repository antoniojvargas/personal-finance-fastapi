import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '@playwright/test';
import { login } from '../helpers/auth';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FIXTURE_CSV_PATH = path.resolve(__dirname, '../fixtures/sample-statement.csv');

async function uploadAndWaitForCompletion(page: Page): Promise<void> {
  await page.locator('#csv-file-input').setInputFiles(FIXTURE_CSV_PATH);
  await expect(page.getByText('sample-statement.csv')).toBeVisible();

  await page.getByRole('button', { name: 'Continuar a vista previa' }).click();
  await expect(page.getByRole('heading', { name: '2. Confirma el mapeo de columnas' })).toBeVisible();
  await expect(page.getByText('Supermercado Fixture')).toBeVisible();

  await page.getByRole('button', { name: 'Confirmar e importar' }).click();
  await expect(page.getByRole('heading', { name: '3. Progreso de la importación' })).toBeVisible();

  const progressBar = page.getByRole('progressbar', { name: 'Progreso de la importación' });
  await expect(progressBar).toHaveAttribute('aria-valuenow', '100', { timeout: 30_000 });
  await expect(page.getByText('Importación finalizada')).toBeVisible();
}

function getMetricValue(page: Page, label: string) {
  return page.getByText(label, { exact: true }).locator('xpath=following-sibling::p');
}

test.describe('CSV import flow', () => {
  test('imports CSV fixture, tracks progress to completion, checks transactions count, and reimports with 0 inserted', async ({
    page,
  }) => {
    const uniqueEmail = `e2e-import-${Date.now()}@example.com`;
    const accountName = 'Cuenta Import E2E';

    // 1. Login via real magic-link email flow
    await login(page, uniqueEmail);

    // 2. Create destination account
    await page.getByRole('link', { name: 'Cuentas' }).click();
    await expect(page).toHaveURL(/\/accounts/);

    await page.getByRole('button', { name: 'Nueva cuenta' }).click();
    const accountDialog = page.getByRole('dialog');
    await accountDialog.getByLabel('Nombre').fill(accountName);
    await accountDialog.getByLabel('Tipo').selectOption('checking');
    await accountDialog.getByLabel('Moneda').selectOption('EUR');
    await accountDialog.getByLabel('Saldo inicial').fill('0,00');
    await accountDialog.getByRole('button', { name: 'Crear cuenta' }).click();
    await expect(accountDialog).toBeHidden();

    // 3. First import of CSV fixture (3 rows)
    await page.getByRole('link', { name: 'Importar' }).click();
    await expect(page).toHaveURL(/\/imports/);

    await uploadAndWaitForCompletion(page);

    await expect(getMetricValue(page, 'Procesadas')).toHaveText('3 / 3');
    await expect(getMetricValue(page, 'Insertadas')).toHaveText('3');
    await expect(getMetricValue(page, 'Duplicadas')).toHaveText('0');
    await expect(getMetricValue(page, 'Errores')).toHaveText('0');

    // 4. Verify the 3 imported movements on /transactions
    await page.getByRole('link', { name: 'Ver transacciones' }).click();
    await expect(page).toHaveURL(/\/transactions/);

    await expect(page.getByText('Nómina Diciembre')).toBeVisible();
    await expect(page.getByText('Supermercado Fixture')).toBeVisible();
    await expect(page.getByText('Metro Mensual')).toBeVisible();

    const txnsResponse = await page.request.get('/api/transactions');
    expect(txnsResponse.status()).toBe(200);
    const txnsBody = (await txnsResponse.json()) as { transactions: unknown[] };
    expect(txnsBody.transactions).toHaveLength(3);

    // 5. Reimport the same CSV fixture and verify 0 inserted and 3 duplicates
    await page.getByRole('link', { name: 'Importar' }).click();
    await expect(page).toHaveURL(/\/imports/);

    await uploadAndWaitForCompletion(page);

    await expect(getMetricValue(page, 'Procesadas')).toHaveText('3 / 3');
    await expect(getMetricValue(page, 'Insertadas')).toHaveText('0');
    await expect(getMetricValue(page, 'Duplicadas')).toHaveText('3');
    await expect(getMetricValue(page, 'Errores')).toHaveText('0');
  });
});
