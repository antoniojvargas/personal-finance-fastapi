import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ErrorCodes, getErrorMessage, isApiError, isStatusError } from '../client';

describe('api client helpers', () => {
  describe('isApiError', () => {
    it('should identify ApiError', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isApiError(error)).toBe(true);
    });

    it('should reject plain Error', () => {
      expect(isApiError(new Error('test'))).toBe(false);
    });

    it('should reject null', () => {
      expect(isApiError(null)).toBe(false);
    });

    it('should reject string', () => {
      expect(isApiError('string')).toBe(false);
    });

    it('should reject object without status', () => {
      expect(isApiError({ code: 'ERROR' })).toBe(false);
    });
  });

  describe('getErrorMessage', () => {
    it('should extract first detail issue', () => {
      const error = {
        status: 422,
        code: 'VALIDATION_ERROR',
        message: 'Validation error',
        details: [{ field: 'email', issue: 'Invalid email' }],
      };
      expect(getErrorMessage(error)).toBe('Invalid email');
    });

    it('should fallback to message when no details', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(getErrorMessage(error)).toBe('Unauthorized');
    });

    it('should fallback to message when details empty', () => {
      const error = { status: 500, code: 'INTERNAL_ERROR', message: 'Server error', details: [] };
      expect(getErrorMessage(error)).toBe('Server error');
    });
  });

  describe('isStatusError', () => {
    it('should return true for matching status', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isStatusError(error, 401)).toBe(true);
    });

    it('should return false for non-matching status', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isStatusError(error, 404)).toBe(false);
    });

    it('should return false for non-ApiError', () => {
      expect(isStatusError({ status: 401 }, 401)).toBe(false);
    });
  });

  describe('ErrorCodes', () => {
    it('should have all expected codes', () => {
      expect(ErrorCodes.UNAUTHORIZED).toBe('UNAUTHORIZED');
      expect(ErrorCodes.FORBIDDEN).toBe('FORBIDDEN');
      expect(ErrorCodes.NOT_FOUND).toBe('NOT_FOUND');
      expect(ErrorCodes.VALIDATION_ERROR).toBe('VALIDATION_ERROR');
      expect(ErrorCodes.RATE_LIMITED).toBe('RATE_LIMITED');
      expect(ErrorCodes.INTERNAL_ERROR).toBe('INTERNAL_ERROR');
      expect(ErrorCodes.CONFLICT).toBe('CONFLICT');
    });
  });
});

describe('api request wrapper', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('sends GET requests with credentials and omits undefined/null query params', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));

    const result = await api.get<{ ok: boolean }>('/api/transactions', {
      limit: 50,
      q: 'coffee',
      cursor: undefined,
      category_id: null,
    });

    expect(result).toEqual({ ok: true });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe('http://localhost/api/transactions?limit=50&q=coffee');
    expect(init?.method).toBe('GET');
    expect(init?.credentials).toBe('include');
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' });
  });

  it('sends POST with JSON body, POST without body, and PATCH with JSON body', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(async () => new Response(JSON.stringify({ id: '1' }), { status: 200 }));

    await api.post('/api/accounts', { name: 'Checking' });
    await api.post('/api/auth/logout');
    await api.patch('/api/accounts/1', { name: 'Savings' });

    expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST');
    expect(fetchSpy.mock.calls[0][1]?.body).toBe(JSON.stringify({ name: 'Checking' }));

    expect(fetchSpy.mock.calls[1][1]?.method).toBe('POST');
    expect(fetchSpy.mock.calls[1][1]?.body).toBeUndefined();

    expect(fetchSpy.mock.calls[2][1]?.method).toBe('PATCH');
    expect(fetchSpy.mock.calls[2][1]?.body).toBe(JSON.stringify({ name: 'Savings' }));
  });

  it('returns undefined for 204 No Content on DELETE', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }));
    await expect(api.delete('/api/accounts/1')).resolves.toBeUndefined();
  });

  it('sends FormData via postForm with credentials and without forcing Content-Type', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response(JSON.stringify({ headers: [] }), { status: 200 }));
    const formData = new FormData();
    formData.append('file', new Blob(['a,b\n1,2'], { type: 'text/csv' }), 'test.csv');

    const result = await api.postForm<{ headers: string[] }>('/api/imports/preview', formData);

    expect(result).toEqual({ headers: [] });
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe('http://localhost/api/imports/preview');
    expect(init?.method).toBe('POST');
    expect(init?.body).toBe(formData);
    expect(init?.credentials).toBe('include');
    expect(init?.headers).toBeUndefined();
  });

  it('throws structured ApiError for backend error envelopes', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'VALIDATION_ERROR',
            message: 'Validation error',
            details: [{ field: 'body.name', issue: 'Field required' }],
          },
        }),
        { status: 422, statusText: 'Unprocessable Entity' }
      )
    );

    await expect(api.post('/api/accounts', {})).rejects.toEqual({
      status: 422,
      code: 'VALIDATION_ERROR',
      message: 'Validation error',
      details: [{ field: 'body.name', issue: 'Field required' }],
    });
  });

  it('falls back to UNKNOWN_ERROR and statusText when error response is not JSON', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('<html>502 Bad Gateway</html>', {
        status: 502,
        statusText: 'Bad Gateway',
      })
    );

    await expect(api.get('/api/accounts')).rejects.toEqual({
      status: 502,
      code: 'UNKNOWN_ERROR',
      message: 'Bad Gateway',
      details: [],
    });
  });
});
