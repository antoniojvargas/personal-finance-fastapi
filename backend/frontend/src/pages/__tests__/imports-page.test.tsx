import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { server } from '../../api/__mocks__';
import { ROOT_KEY } from '../../api/keys';
import { queryClient } from '../../api/queryClient';
import type { components } from '../../api/types';
import { resetRealtimeManager, setRealtimeWebSocketFactory } from '../../hooks/useRealtime';
import ImportsPage from '../ImportsPage';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type ImportStatusResponse = components['schemas']['ImportStatusResponse'];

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

function renderPage(): HTMLElement {
  return render(
    <QueryClientProvider client={queryClient}>
      <ImportsPage />
    </QueryClientProvider>
  );
}

async function waitFor(assertion: () => void, timeout = 2000): Promise<void> {
  const startedAt = Date.now();
  let lastError: unknown;
  while (Date.now() - startedAt < timeout) {
    try {
      assertion();
      return;
    } catch (error) {
      lastError = error;
      await act(async () => {
        await new Promise(resolve => setTimeout(resolve, 20));
      });
    }
  }
  throw lastError;
}

function setSelectValue(select: HTMLSelectElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
}

function selectCsvFile(input: HTMLInputElement, file: File): void {
  Object.defineProperty(input, 'files', {
    configurable: true,
    value: [file],
  });
  act(() => {
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
}

function findButton(container: HTMLElement, label: string): HTMLButtonElement | undefined {
  return Array.from(container.querySelectorAll('button')).find(
    button => button.textContent?.trim() === label
  );
}

async function click(element: HTMLElement): Promise<void> {
  await act(async () => {
    element.click();
  });
}

function makeJob(overrides: Partial<ImportStatusResponse> = {}): ImportStatusResponse {
  const now = new Date().toISOString();
  return {
    id: 'job-1',
    user_id: 'user-1',
    account_id: '1',
    status: 'done',
    total: 2,
    processed: 2,
    inserted: 2,
    duplicates: 0,
    errors: {},
    mapping: { date: 'Fecha', description: 'Concepto', amount: 'Importe' },
    file_path: '/tmp/extracto.csv',
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

class SilentDisconnectedWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  readyState = SilentDisconnectedWebSocket.CLOSED;
  onopen: WebSocket['onopen'] = null;
  onmessage: WebSocket['onmessage'] = null;
  onerror: WebSocket['onerror'] = null;
  onclose: WebSocket['onclose'] = null;
  close() {
    this.readyState = SilentDisconnectedWebSocket.CLOSED;
  }
}

beforeEach(() => {
  queryClient.clear();
  resetRealtimeManager();
  setRealtimeWebSocketFactory(() => new SilentDisconnectedWebSocket() as unknown as WebSocket);
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
  resetRealtimeManager();
  vi.restoreAllMocks();
});

describe('ImportsPage', () => {
  it('completes the 3-step wizard: upload, confirm mapping on preview, and track live progress', async () => {
    let submittedAccountId: string | null = null;
    let submittedMapping: Record<string, string> | null = null;
    let pollCount = 0;

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: [
            {
              id: '1',
              user_id: 'user-1',
              name: 'Checking',
              type: 'checking',
              currency: 'EUR',
              opening_balance_minor: 100000,
              current_balance_minor: 100000,
              archived_at: null,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/imports', () => HttpResponse.json([])),
      http.post('http://localhost/api/imports/preview', () =>
        HttpResponse.json({
          headers: ['Fecha', 'Concepto', 'Importe', 'Cat'],
          rows: [
            ['2026-01-10', 'Nómina', '2500.00', 'Salario'],
            ['2026-01-11', 'Supermercado', '-45.50', 'Comida'],
          ],
          suggested_mapping: {
            date: 'Fecha',
            description: 'Concepto',
            amount: 'Importe',
          },
        })
      ),
      http.post('http://localhost/api/imports', async ({ request }) => {
        const formData = await request.formData();
        submittedAccountId = String(formData.get('account_id'));
        submittedMapping = JSON.parse(String(formData.get('mapping'))) as Record<string, string>;
        return HttpResponse.json({ import_id: 'job-live-1', status: 'pending' }, { status: 202 });
      }),
      http.get('http://localhost/api/imports/:job_id', ({ params }) => {
        pollCount += 1;
        if (pollCount === 1) {
          return HttpResponse.json(
            makeJob({
              id: String(params.job_id),
              status: 'running',
              total: 2,
              processed: 1,
              inserted: 1,
              duplicates: 0,
            })
          );
        }
        return HttpResponse.json(
          makeJob({
            id: String(params.job_id),
            status: 'done',
            total: 2,
            processed: 2,
            inserted: 1,
            duplicates: 1,
          })
        );
      })
    );

    const container = renderPage();

    // Step 1: Select file and request preview
    const fileInput = container.querySelector<HTMLInputElement>('#csv-file-input');
    expect(fileInput).not.toBeNull();
    const csvFile = new File(['Fecha,Concepto,Importe,Cat\n2026-01-10,Nómina,2500.00,Salario'], 'enero.csv', {
      type: 'text/csv',
    });
    selectCsvFile(fileInput!, csvFile);

    await waitFor(() => {
      expect(container.textContent).toContain('enero.csv');
    });

    const continueButton = findButton(container, 'Continuar a vista previa');
    expect(continueButton).toBeDefined();
    await click(continueButton!);

    // Step 2: Preview table and mapping selectors
    await waitFor(() => {
      expect(container.textContent).toContain('2. Confirma el mapeo de columnas');
      expect(container.textContent).toContain('Supermercado');
    });

    // Assign optional category column and confirm badge updates on preview table
    const categorySelect = container.querySelector<HTMLSelectElement>('#map-category');
    expect(categorySelect).not.toBeNull();
    setSelectValue(categorySelect!, 'Cat');

    await waitFor(() => {
      const headers = Array.from(container.querySelectorAll('thead th'));
      const catHeader = headers.find(th => th.textContent?.includes('Cat'));
      expect(catHeader?.textContent).toContain('Categoría');
    });

    const confirmButton = findButton(container, 'Confirmar e importar');
    expect(confirmButton).toBeDefined();
    await click(confirmButton!);

    // Step 3: Live progress transitions from running (50%) to done (100%)
    await waitFor(() => {
      expect(container.textContent).toContain('3. Progreso de la importación');
      const progressBar = container.querySelector('[role="progressbar"]');
      expect(progressBar?.getAttribute('aria-valuenow')).toBe('50');
    });

    expect(submittedAccountId).toBe('1');
    expect(submittedMapping).toEqual({
      date: 'Fecha',
      description: 'Concepto',
      amount: 'Importe',
      category: 'Cat',
    });

    await waitFor(() => {
      const progressBar = container.querySelector('[role="progressbar"]');
      expect(progressBar?.getAttribute('aria-valuenow')).toBe('100');
      expect(container.textContent).toContain('Completado');
      expect(container.textContent).toContain('Importación finalizada');
    }, 3000);
  });

  it('validates required and duplicate column mappings before submitting', async () => {
    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: [
            {
              id: '1',
              user_id: 'user-1',
              name: 'Checking',
              type: 'checking',
              currency: 'EUR',
              opening_balance_minor: 100000,
              current_balance_minor: 100000,
              archived_at: null,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/imports', () => HttpResponse.json([])),
      http.post('http://localhost/api/imports/preview', () =>
        HttpResponse.json({
          headers: ['Fecha', 'Concepto', 'Importe'],
          rows: [['2026-01-10', 'Cafe', '-3.50']],
          suggested_mapping: { date: 'Fecha', description: 'Concepto', amount: 'Importe' },
        })
      )
    );

    const container = renderPage();

    const fileInput = container.querySelector<HTMLInputElement>('#csv-file-input');
    selectCsvFile(
      fileInput!,
      new File(['Fecha,Concepto,Importe\n2026-01-10,Cafe,-3.50'], 'cafe.csv', { type: 'text/csv' })
    );

    await click(findButton(container, 'Continuar a vista previa')!);

    await waitFor(() => {
      expect(container.textContent).toContain('2. Confirma el mapeo de columnas');
    });

    // Clear required date mapping
    const dateSelect = container.querySelector<HTMLSelectElement>('#map-date')!;
    setSelectValue(dateSelect, '');
    await click(findButton(container, 'Confirmar e importar')!);

    await waitFor(() => {
      expect(container.querySelector('[role="alert"]')?.textContent).toContain(
        'Debes asignar una columna para la fecha.'
      );
    });

    // Assign duplicate column (same column for date and amount)
    setSelectValue(dateSelect, 'Importe');
    await click(findButton(container, 'Confirmar e importar')!);

    await waitFor(() => {
      expect(container.querySelector('[role="alert"]')?.textContent).toContain(
        'La columna "Importe" está asignada'
      );
    });
  });

  it('supports separate debit/credit columns and displays row errors when inspecting history', async () => {
    let submittedMapping: Record<string, string> | null = null;

    server.use(
      http.get('http://localhost/api/accounts', () =>
        HttpResponse.json({
          accounts: [
            {
              id: '1',
              user_id: 'user-1',
              name: 'Checking',
              type: 'checking',
              currency: 'EUR',
              opening_balance_minor: 100000,
              current_balance_minor: 100000,
              archived_at: null,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          next_cursor: null,
        })
      ),
      http.get('http://localhost/api/imports', () =>
        HttpResponse.json([
          makeJob({
            id: 'job-err-1',
            status: 'failed',
            total: 3,
            processed: 3,
            inserted: 0,
            duplicates: 0,
            errors: {
              row_1: 'Invalid date format: bad-date',
              row_2: 'Missing amount in column',
            },
            file_path: '/tmp/fallido.csv',
          }),
        ])
      ),
      http.get('http://localhost/api/imports/job-err-1', () =>
        HttpResponse.json(
          makeJob({
            id: 'job-err-1',
            status: 'failed',
            total: 3,
            processed: 3,
            inserted: 0,
            duplicates: 0,
            errors: {
              row_1: 'Invalid date format: bad-date',
              row_2: 'Missing amount in column',
            },
            file_path: '/tmp/fallido.csv',
          })
        )
      ),
      http.get('http://localhost/api/imports/job-split-1', () =>
        HttpResponse.json(
          makeJob({
            id: 'job-split-1',
            status: 'done',
            total: 1,
            processed: 1,
            inserted: 1,
            duplicates: 0,
            file_path: '/tmp/split.csv',
          })
        )
      ),
      http.post('http://localhost/api/imports/preview', () =>
        HttpResponse.json({
          headers: ['Fecha', 'Concepto', 'Cargo', 'Abono'],
          rows: [['2026-01-12', 'Pago', '25.00', '']],
          suggested_mapping: {
            date: 'Fecha',
            description: 'Concepto',
            debit: 'Cargo',
            credit: 'Abono',
          },
        })
      ),
      http.post('http://localhost/api/imports', async ({ request }) => {
        const formData = await request.formData();
        submittedMapping = JSON.parse(String(formData.get('mapping'))) as Record<string, string>;
        return HttpResponse.json({ import_id: 'job-split-1', status: 'pending' }, { status: 202 });
      })
    );

    const container = renderPage();

    // First inspect failed job from history
    await waitFor(() => {
      expect(container.textContent).toContain('fallido.csv');
      expect(container.textContent).toContain('2 errores');
    });

    await click(findButton(container, 'Ver progreso')!);

    await waitFor(() => {
      expect(container.textContent).toContain('Detalle de errores (2)');
      expect(container.textContent).toContain('row_1:');
      expect(container.textContent).toContain('Invalid date format: bad-date');
    });

    // Reset wizard and upload split debit/credit CSV
    await click(findButton(container, 'Importar otro archivo')!);

    const fileInput = container.querySelector<HTMLInputElement>('#csv-file-input')!;
    selectCsvFile(
      fileInput,
      new File(['Fecha,Concepto,Cargo,Abono\n2026-01-12,Pago,25.00,'], 'split.csv', {
        type: 'text/csv',
      })
    );

    await click(findButton(container, 'Continuar a vista previa')!);

    await waitFor(() => {
      expect(container.querySelector<HTMLSelectElement>('#map-debit')?.value).toBe('Cargo');
      expect(container.querySelector<HTMLSelectElement>('#map-credit')?.value).toBe('Abono');
    });

    await click(findButton(container, 'Confirmar e importar')!);

    await waitFor(() => {
      expect(submittedMapping).toEqual({
        date: 'Fecha',
        description: 'Concepto',
        debit: 'Cargo',
        credit: 'Abono',
      });
    });
  });

  it('updates progress bar aria-valuenow via WebSocket and invalidates transactions queries on completion', async () => {
    class MockImportWebSocket {
      static CONNECTING = 0;
      static OPEN = 1;
      static CLOSING = 2;
      static CLOSED = 3;
      static latest: MockImportWebSocket | null = null;

      readyState = MockImportWebSocket.CONNECTING;
      onopen: WebSocket['onopen'] = null;
      onmessage: WebSocket['onmessage'] = null;
      onerror: WebSocket['onerror'] = null;
      onclose: WebSocket['onclose'] = null;

      constructor() {
        MockImportWebSocket.latest = this;
      }

      open() {
        this.readyState = MockImportWebSocket.OPEN;
        this.onopen?.call(this as unknown as WebSocket, new Event('open'));
      }

      emit(payload: unknown) {
        this.onmessage?.call(
          this as unknown as WebSocket,
          new MessageEvent('message', { data: JSON.stringify(payload) })
        );
      }

      close() {
        this.readyState = MockImportWebSocket.CLOSED;
        this.onclose?.call(this as unknown as WebSocket, new CloseEvent('close', { code: 1000 }));
      }
    }

    setRealtimeWebSocketFactory(() => new MockImportWebSocket() as unknown as WebSocket);

    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');

      server.use(
        http.get('http://localhost/api/accounts', () =>
          HttpResponse.json({
            accounts: [
              {
                id: '1',
                user_id: 'user-1',
                name: 'Checking',
                type: 'checking',
                currency: 'EUR',
                opening_balance_minor: 100000,
                current_balance_minor: 100000,
                archived_at: null,
                created_at: new Date().toISOString(),
                updated_at: new Date().toISOString(),
              },
            ],
            next_cursor: null,
          })
        ),
        http.get('http://localhost/api/imports', () => HttpResponse.json([])),
        http.post('http://localhost/api/imports/preview', () =>
          HttpResponse.json({
            headers: ['Fecha', 'Concepto', 'Importe'],
            rows: [['2026-01-10', 'Salario', '1500.00']],
            suggested_mapping: { date: 'Fecha', description: 'Concepto', amount: 'Importe' },
          })
        ),
        http.post('http://localhost/api/imports', () =>
          HttpResponse.json({ import_id: 'job-ws-1', status: 'pending' }, { status: 202 })
        ),
        http.get('http://localhost/api/imports/job-ws-1', () =>
          HttpResponse.json(
            makeJob({
              id: 'job-ws-1',
              status: 'pending',
              total: 10,
              processed: 0,
              inserted: 0,
              duplicates: 0,
            })
          )
        )
      );

      const container = renderPage();

      const fileInput = container.querySelector<HTMLInputElement>('#csv-file-input')!;
      selectCsvFile(
        fileInput,
        new File(['Fecha,Concepto,Importe\n2026-01-10,Salario,1500.00'], 'ws.csv', {
          type: 'text/csv',
        })
      );

      await click(findButton(container, 'Continuar a vista previa')!);
      await waitFor(() => {
        expect(container.textContent).toContain('2. Confirma el mapeo de columnas');
      });

      await click(findButton(container, 'Confirmar e importar')!);
      await waitFor(() => {
        expect(container.textContent).toContain('3. Progreso de la importación');
        expect(MockImportWebSocket.latest).not.toBeNull();
      });

      act(() => {
        MockImportWebSocket.latest!.open();
      });

      await waitFor(() => {
        expect(container.textContent).toContain('En vivo');
      });

      act(() => {
        MockImportWebSocket.latest!.emit({
          type: 'import_progress',
          payload: {
            job_id: 'job-ws-1',
            status: 'running',
            total: 10,
            processed: 4,
            inserted: 4,
            duplicates: 0,
            errors_count: 0,
          },
        });
      });

      await waitFor(() => {
        const progressBar = container.querySelector('[role="progressbar"]');
        expect(progressBar?.getAttribute('aria-valuenow')).toBe('40');
        expect(container.textContent).toContain('4 / 10');
      });

      act(() => {
        MockImportWebSocket.latest!.emit({
          type: 'import_progress',
          payload: {
            job_id: 'job-ws-1',
            status: 'done',
            total: 10,
            processed: 10,
            inserted: 9,
            duplicates: 1,
            errors_count: 0,
          },
        });
      });

      await waitFor(() => {
        const progressBar = container.querySelector('[role="progressbar"]');
        expect(progressBar?.getAttribute('aria-valuenow')).toBe('100');
        expect(container.textContent).toContain('Completado');
      });

      expect(invalidateSpy).toHaveBeenCalledWith({
        queryKey: [...ROOT_KEY, 'transactions'],
      });
  });
});
