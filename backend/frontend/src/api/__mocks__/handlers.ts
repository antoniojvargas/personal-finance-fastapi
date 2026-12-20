import { http, HttpResponse, delay } from 'msw';

/**
 * MSW handlers for mocking the API in tests.
 * These mirror the backend's OpenAPI schema (paths).
 */

const mockUsers = new Map<
  string,
  { id: string; email: string; display_name: string; base_currency: string; timezone: string }
>();

export const handlers = [
  // Test handler to verify matching
  http.get('/api/test', async () => {
    return HttpResponse.json({ matched: true });
  }),

  // Auth: magic link
  http.post('/api/auth/magic-link', async ({ request }) => {
    await delay(100);
    const body = (await request.json()) as { email: string };
    const email = body.email.toLowerCase();

    if (!mockUsers.has(email)) {
      mockUsers.set(email, {
        id: crypto.randomUUID(),
        email,
        display_name: email.split('@')[0],
        base_currency: 'EUR',
        timezone: 'Europe/Madrid',
      });
    }

    return HttpResponse.json({}, { status: 202 });
  }),

  // Auth: verify magic link
  http.post('/api/auth/verify', async ({ request }) => {
    await delay(100);
    await request.json();

    // In real app, token would be validated. For tests, accept any token.
    const user = Array.from(mockUsers.values())[0];
    if (!user) {
      return HttpResponse.json(
        { error: { code: 'UNAUTHORIZED', message: 'Invalid or expired magic link', details: [] } },
        { status: 401 }
      );
    }

    // Set session cookie
    const headers = new Headers();
    headers.append('Set-Cookie', `session=test-session-${user.id}; HttpOnly; Path=/; SameSite=Lax`);

    return HttpResponse.json({}, { status: 200, headers });
  }),

  // Auth: me
  http.get('/api/auth/me', async ({ request }) => {
    await delay(50);
    const cookie = request.headers.get('cookie');
    const sessionMatch = cookie?.match(/session=test-session-([^;]+)/);
    const userId = sessionMatch?.[1];

    if (!userId) {
      return HttpResponse.json(
        { error: { code: 'UNAUTHORIZED', message: 'Not authenticated', details: [] } },
        { status: 401 }
      );
    }

    const user = Array.from(mockUsers.values()).find(u => u.id === userId);
    if (!user) {
      return HttpResponse.json(
        { error: { code: 'UNAUTHORIZED', message: 'User not found', details: [] } },
        { status: 401 }
      );
    }

    return HttpResponse.json({
      id: user.id,
      email: user.email,
      display_name: user.display_name,
      base_currency: user.base_currency,
      timezone: user.timezone,
      created_at: new Date().toISOString(),
    });
  }),

  // Auth: logout
  http.post('/api/auth/logout', async () => {
    await delay(50);
    const headers = new Headers();
    headers.append('Set-Cookie', 'session=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0');
    return HttpResponse.json({}, { status: 200, headers });
  }),

  // Auth: logout all
  http.post('/api/auth/logout-all', async () => {
    await delay(50);
    const headers = new Headers();
    headers.append('Set-Cookie', 'session=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0');
    return HttpResponse.json({}, { status: 200, headers });
  }),

  // Accounts: list
  http.get('/api/accounts', async ({ request }) => {
    await delay(50);
    const url = new URL(request.url);
    const includeArchived = url.searchParams.get('include_archived') === 'true';
    const now = new Date().toISOString();
    const active = {
      id: '1',
      user_id: 'user-1',
      name: 'Checking',
      type: 'checking',
      currency: 'EUR',
      opening_balance_minor: 100000,
      current_balance_minor: 100000,
      archived_at: null,
      created_at: now,
      updated_at: now,
    };
    const archived = {
      ...active,
      id: '2',
      name: 'Old savings',
      type: 'savings',
      archived_at: now,
    };

    return HttpResponse.json({
      accounts: includeArchived ? [active, archived] : [active],
      next_cursor: null,
    });
  }),

  // Accounts: create
  http.post('/api/accounts', async ({ request }) => {
    await delay(100);
    const body = (await request.json()) as {
      name: string;
      type: string;
      currency: string;
      opening_balance_minor: number;
    };
    const now = new Date().toISOString();
    return HttpResponse.json(
      {
        id: crypto.randomUUID(),
        user_id: 'user-1',
        ...body,
        current_balance_minor: body.opening_balance_minor,
        archived_at: null,
        created_at: now,
        updated_at: now,
      },
      { status: 201 }
    );
  }),

  // Accounts: get
  http.get('/api/accounts/:account_id', async ({ params }) => {
    await delay(50);
    const now = new Date().toISOString();
    return HttpResponse.json({
      id: params.account_id,
      user_id: 'user-1',
      name: 'Checking',
      type: 'checking',
      currency: 'EUR',
      opening_balance_minor: 100000,
      current_balance_minor: 100000,
      archived_at: null,
      created_at: now,
      updated_at: now,
    });
  }),

  // Accounts: update
  http.patch('/api/accounts/:account_id', async ({ params, request }) => {
    await delay(100);
    const body = (await request.json()) as {
      name?: string;
      type?: string;
      currency?: string;
      opening_balance_minor?: number;
    };
    const now = new Date().toISOString();
    return HttpResponse.json({
      id: params.account_id,
      user_id: 'user-1',
      name: body.name ?? 'Checking',
      type: body.type ?? 'checking',
      currency: body.currency ?? 'EUR',
      opening_balance_minor: body.opening_balance_minor ?? 100000,
      current_balance_minor: body.opening_balance_minor ?? 100000,
      archived_at: null,
      created_at: now,
      updated_at: now,
    });
  }),

  // Accounts: delete
  http.delete('/api/accounts/:account_id', async () => {
    await delay(100);
    return new HttpResponse(null, { status: 204 });
  }),

  // Accounts: archive
  http.patch('/api/accounts/:account_id/archive', async () => {
    await delay(100);
    return new HttpResponse(null, { status: 204 });
  }),

  // Categories: list
  http.get('/api/categories', async () => {
    await delay(50);
    const now = new Date().toISOString();
    return HttpResponse.json([
      {
        id: '1',
        user_id: 'user-1',
        name: 'Food',
        kind: 'expense',
        parent_id: null,
        children: [],
        created_at: now,
        updated_at: now,
      },
      {
        id: '2',
        user_id: 'user-1',
        name: 'Salary',
        kind: 'income',
        parent_id: null,
        children: [],
        created_at: now,
        updated_at: now,
      },
    ]);
  }),

  // Transactions: list
  http.get('/api/transactions', async ({ request }) => {
    await delay(50);
    const url = new URL(request.url);
    const limit = Number(url.searchParams.get('limit')) || 50;

    return HttpResponse.json({
      transactions: Array.from({ length: Math.min(limit, 3) }, (_, i) => ({
        id: crypto.randomUUID(),
        user_id: 'user-1',
        account_id: '1',
        booked_on: new Date().toISOString().split('T')[0],
        amount_minor: (i % 2 === 0 ? 1 : -1) * (1000 + i * 100),
        description: `Transaction ${i + 1}`,
        category_id: i % 2 === 0 ? '2' : '1',
        transfer_id: null,
        import_hash: null,
        notes: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      })),
      next_cursor: limit > 3 ? 'next-cursor' : null,
    });
  }),

  // Transactions: create
  http.post('/api/transactions', async ({ request }) => {
    await delay(100);
    const body = (await request.json()) as Record<string, unknown>;
    const now = new Date().toISOString();
    return HttpResponse.json(
      {
        id: crypto.randomUUID(),
        user_id: 'user-1',
        account_id: '1',
        booked_on: new Date().toISOString().split('T')[0],
        amount_minor: 0,
        description: 'Test transaction',
        category_id: null,
        transfer_id: null,
        import_hash: null,
        notes: null,
        created_at: now,
        updated_at: now,
        ...body,
      },
      { status: 201 }
    );
  }),

  // Transactions: update
  http.patch('/api/transactions/:txn_id', async ({ params, request }) => {
    await delay(100);
    const body = (await request.json()) as Record<string, unknown>;
    const now = new Date().toISOString();
    return HttpResponse.json({
      user_id: 'user-1',
      account_id: '1',
      booked_on: new Date().toISOString().split('T')[0],
      amount_minor: 1000,
      description: 'Test transaction',
      category_id: null,
      transfer_id: null,
      import_hash: null,
      notes: null,
      created_at: now,
      updated_at: now,
      ...body,
      id: params.txn_id,
    });
  }),

  // Transactions: create transfer
  http.post('/api/transactions/transfer', async ({ request }) => {
    await delay(100);
    const body = (await request.json()) as Record<string, unknown>;
    const now = new Date().toISOString();
    const transferId = crypto.randomUUID();
    const bookedOn =
      typeof body.booked_on === 'string' ? body.booked_on : new Date().toISOString().split('T')[0];
    const base = {
      user_id: 'user-1',
      booked_on: bookedOn,
      description: body.description ?? 'Transferencia',
      category_id: body.category_id ?? null,
      import_hash: null,
      notes: body.notes ?? null,
      created_at: now,
      updated_at: now,
    };

    return HttpResponse.json(
      [
        {
          ...base,
          id: crypto.randomUUID(),
          account_id: body.from_account_id ?? '1',
          amount_minor: body.from_amount_minor ?? 0,
          transfer_id: transferId,
        },
        {
          ...base,
          id: crypto.randomUUID(),
          account_id: body.to_account_id ?? '2',
          amount_minor: body.to_amount_minor ?? 0,
          transfer_id: transferId,
        },
      ],
      { status: 201 }
    );
  }),

  // Transactions: get
  http.get('/api/transactions/:txn_id', async ({ params }) => {
    await delay(50);
    return HttpResponse.json({
      id: params.txn_id,
      user_id: 'user-1',
      account_id: '1',
      booked_on: new Date().toISOString().split('T')[0],
      amount_minor: 1000,
      description: 'Test transaction',
      category_id: '1',
      transfer_id: null,
      import_hash: null,
      notes: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
  }),

  // Transfers: list
  http.get('/api/transfers', async () => {
    await delay(50);
    return HttpResponse.json({
      transfers: [
        {
          transfer_id: crypto.randomUUID(),
          booked_on: new Date().toISOString().split('T')[0],
          description: 'Transfer to savings',
          category_id: null,
          notes: null,
          from_transaction: {
            id: '1',
            account_id: '1',
            account_name: 'Checking',
            account_currency: 'EUR',
            amount_minor: -50000,
            booked_on: new Date().toISOString().split('T')[0],
          },
          to_transaction: {
            id: '2',
            account_id: '2',
            account_name: 'Savings',
            account_currency: 'EUR',
            amount_minor: 50000,
            booked_on: new Date().toISOString().split('T')[0],
          },
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      next_cursor: null,
    });
  }),

  // Budgets: list by month
  http.get('/api/budgets', async ({ request }) => {
    await delay(50);
    const url = new URL(request.url);
    const month = url.searchParams.get('month') ?? '2026-01';
    const now = new Date().toISOString();
    return HttpResponse.json({
      budgets: [
        {
          id: 'budget-1',
          user_id: 'user-1',
          category_id: '1',
          category_name: 'Food',
          month: `${month}-01`,
          limit_minor: 50000,
          spent_minor: 25000,
          remaining_minor: 25000,
          created_at: now,
          updated_at: now,
        },
      ],
    });
  }),

  // Budgets: create
  http.post('/api/budgets', async ({ request }) => {
    await delay(100);
    const body = (await request.json()) as {
      category_id: string;
      month: string;
      limit_minor: number;
    };
    const now = new Date().toISOString();
    return HttpResponse.json(
      {
        id: crypto.randomUUID(),
        user_id: 'user-1',
        category_id: body.category_id,
        category_name: 'Food',
        month: `${body.month}-01`,
        limit_minor: body.limit_minor,
        spent_minor: 0,
        remaining_minor: body.limit_minor,
        created_at: now,
        updated_at: now,
      },
      { status: 201 }
    );
  }),

  // Budgets: update limit
  http.patch('/api/budgets/:budget_id', async ({ params, request }) => {
    await delay(100);
    const body = (await request.json()) as { limit_minor?: number };
    const limitMinor = body.limit_minor ?? 50000;
    const now = new Date().toISOString();
    return HttpResponse.json({
      id: params.budget_id,
      user_id: 'user-1',
      category_id: '1',
      category_name: 'Food',
      month: '2026-01-01',
      limit_minor: limitMinor,
      spent_minor: 0,
      remaining_minor: limitMinor,
      created_at: now,
      updated_at: now,
    });
  }),

  // Budgets: delete
  http.delete('/api/budgets/:budget_id', async () => {
    await delay(100);
    return new HttpResponse(null, { status: 204 });
  }),

  // Imports: list
  http.get('/api/imports', async () => {
    await delay(50);
    return HttpResponse.json([]);
  }),

  // Imports: create
  http.post('/api/imports', async () => {
    await delay(100);
    return HttpResponse.json(
      { import_id: crypto.randomUUID(), status: 'pending' },
      { status: 202 }
    );
  }),

  // Imports: preview
  http.post('/api/imports/preview', async () => {
    await delay(100);
    return HttpResponse.json({
      headers: ['Fecha', 'Concepto', 'Importe'],
      rows: [
        ['2024-01-15', 'Salario', '1500.00'],
        ['2024-01-16', 'Supermercado', '-50.25'],
      ],
      suggested_mapping: { date: 'Fecha', description: 'Concepto', amount: 'Importe' },
    });
  }),

  // Imports: get status
  http.get('/api/imports/:job_id', async ({ params }) => {
    await delay(50);
    const now = new Date().toISOString();
    return HttpResponse.json({
      id: params.job_id,
      user_id: 'user-1',
      account_id: '1',
      status: 'done',
      total: 2,
      processed: 2,
      inserted: 2,
      duplicates: 0,
      errors: {},
      mapping: { date: 'Fecha', description: 'Concepto', amount: 'Importe' },
      file_path: '/tmp/import.csv',
      created_at: now,
      updated_at: now,
    });
  }),

  // Reports: spending
  http.get('/api/reports/spending', async () => {
    await delay(50);
    return HttpResponse.json({
      items: [
        { group: 'Comida (EUR)', amount_minor: 45000, count: 8 },
        { group: 'Transporte (EUR)', amount_minor: 15000, count: 4 },
      ],
      total_minor: 60000,
    });
  }),

  // Reports: cashflow
  http.get('/api/reports/cashflow', async () => {
    await delay(50);
    return HttpResponse.json({
      months: [
        {
          month: '2026-11',
          income_minor: 250000,
          expense_minor: 120000,
          net_minor: 130000,
          currency: 'EUR',
        },
        {
          month: '2026-12',
          income_minor: 260000,
          expense_minor: 140000,
          net_minor: 120000,
          currency: 'EUR',
        },
      ],
    });
  }),

  // Health check
  http.get('/api/health', async () => {
    return HttpResponse.json({ status: 'healthy', checks: { database: 'ok', redis: 'ok' } });
  }),

  // Fallback handler for unmatched requests - return 404 instead of falling through to network
  http.all('*', async () => {
    return HttpResponse.json({ error: 'No handler for this request' }, { status: 404 });
  }),
];

/**
 * Reset mock data between tests.
 */
export function resetMocks() {
  mockUsers.clear();
}
