import createClient from 'openapi-fetch';
import type { paths } from './types';

/**
 * API Error type matching the backend's ErrorResponse envelope.
 * Backend returns: { error: { code: string, message: string, details: ErrorDetail[] } }
 */
export interface ApiError {
  status: number;
  code: string;
  message: string;
  details: Array<{ field?: string; issue: string }>;
}

/**
 * Checks if a response is an error and throws an ApiError.
 */
async function handleResponse<T>(fetchResponse: {
  response: Response;
  data?: T;
  error?: unknown;
}): Promise<T> {
  const response = fetchResponse.response;
  if (!response.ok) {
    let errorData: { error?: ApiError } = { error: undefined };
    try {
      errorData = await response.json();
    } catch {
      // If JSON parsing fails, create a generic error
    }

    const backendError = errorData.error;
    const apiError: ApiError = {
      status: response.status,
      code: backendError?.code ?? 'UNKNOWN_ERROR',
      message: backendError?.message ?? response.statusText,
      details: backendError?.details ?? [],
    };
    throw apiError;
  }

  // For 204 No Content, return undefined
  if (response.status === 204) {
    return undefined as T;
  }

  // Return data if already parsed, otherwise parse JSON
  if (fetchResponse.data !== undefined) {
    return fetchResponse.data as T;
  }
  return response.json();
}

/**
 * Creates a test client that works with MSW.
 * MSW intercepts fetch at the global level.
 */
function createTestClient() {
  const baseUrl = 'http://localhost';

  async function request<T>(
    path: string,
    init: RequestInit = {}
  ): Promise<{ response: Response; data?: T }> {
    const url = path.startsWith('http') ? path : `${baseUrl}${path}`;
    const response = await fetch(url, {
      ...init,
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...init.headers,
      },
    });
    return { response };
  }

  return {
    GET: async <T>(
      path: string,
      options?: { params?: { query?: Record<string, unknown> } }
    ): Promise<{ response: Response; data?: T }> => {
      const url = new URL(path, baseUrl);
      if (options?.params?.query) {
        Object.entries(options.params.query).forEach(([key, value]) => {
          if (value !== undefined && value !== null) {
            url.searchParams.append(key, String(value));
          }
        });
      }
      return request<T>(url.toString(), { method: 'GET' });
    },
    POST: async <T>(
      path: string,
      options?: { body?: unknown }
    ): Promise<{ response: Response; data?: T }> => {
      return request<T>(path, {
        method: 'POST',
        body: options?.body ? JSON.stringify(options.body) : undefined,
      });
    },
    PATCH: async <T>(
      path: string,
      options?: { body?: unknown }
    ): Promise<{ response: Response; data?: T }> => {
      return request<T>(path, {
        method: 'PATCH',
        body: options?.body ? JSON.stringify(options.body) : undefined,
      });
    },
    DELETE: async <T>(path: string): Promise<{ response: Response; data?: T }> => {
      return request<T>(path, { method: 'DELETE' });
    },
  };
}

// Create clients
const testClient = createTestClient();
const prodClient = createClient<paths>({
  baseUrl: '',
  credentials: 'include',
  headers: { 'Content-Type': 'application/json' },
});

interface SimpleApiClient {
  GET: <T>(
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    path: string,
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    options?: { params?: { query?: Record<string, unknown> } }
  ) => Promise<{ response: Response; data?: T }>;
  POST: <T>(
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    path: string,
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    options?: { body?: unknown }
  ) => Promise<{ response: Response; data?: T }>;
  PATCH: <T>(
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    path: string,
    // eslint-disable-next-line no-unused-vars -- parameter name documents signature
    options?: { body?: unknown }
  ) => Promise<{ response: Response; data?: T }>;
  // eslint-disable-next-line no-unused-vars -- parameter name documents signature
  DELETE: <T>(path: string) => Promise<{ response: Response; data?: T }>;
}

// Use test client in tests, production client otherwise
const apiClient = (import.meta.env.VITEST ? testClient : prodClient) as unknown as SimpleApiClient;

/**
 * Wrapper to call API endpoints with automatic error handling.
 * Usage: await api.get('/api/auth/me') or await api.post('/api/transactions', body)
 */
export const api = {
  get: async <T>(path: string, params?: Record<string, unknown>): Promise<T> => {
    const response = await apiClient.GET<T>(path, { params: { query: params } });
    return handleResponse<T>(response);
  },

  post: async <T>(path: string, body?: unknown): Promise<T> => {
    const response = await apiClient.POST<T>(path, { body });
    return handleResponse<T>(response);
  },

  postForm: async <T>(path: string, formData: FormData): Promise<T> => {
    const baseUrl = import.meta.env.VITEST ? 'http://localhost' : '';
    const url = path.startsWith('http') ? path : `${baseUrl}${path}`;
    const response = await fetch(url, {
      method: 'POST',
      body: formData,
      credentials: 'include',
    });
    return handleResponse<T>({ response });
  },

  patch: async <T>(path: string, body?: unknown): Promise<T> => {
    const response = await apiClient.PATCH<T>(path, { body });
    return handleResponse<T>(response);
  },

  delete: async <T>(path: string): Promise<T> => {
    const response = await apiClient.DELETE<T>(path);
    return handleResponse<T>(response);
  },
};

/**
 * Type guard to check if an error is an ApiError.
 */
export function isApiError(error: unknown): error is ApiError {
  return (
    typeof error === 'object' &&
    error !== null &&
    'status' in error &&
    'code' in error &&
    'message' in error
  );
}

/**
 * Extracts a user-friendly message from an ApiError.
 * Falls back to the first detail issue if available.
 */
export function getErrorMessage(error: ApiError): string {
  if (error.details.length > 0) {
    return error.details[0].issue;
  }
  return error.message;
}

/**
 * Checks if an error is a specific status code.
 */
export function isStatusError(error: unknown, status: number): boolean {
  return isApiError(error) && error.status === status;
}

/**
 * Common error codes from the backend.
 */
export const ErrorCodes = {
  UNAUTHORIZED: 'UNAUTHORIZED',
  FORBIDDEN: 'FORBIDDEN',
  NOT_FOUND: 'NOT_FOUND',
  VALIDATION_ERROR: 'VALIDATION_ERROR',
  RATE_LIMITED: 'RATE_LIMITED',
  INTERNAL_ERROR: 'INTERNAL_ERROR',
  CONFLICT: 'CONFLICT',
} as const;
