import { afterAll, afterEach, beforeAll, vi } from 'vitest';
import { server } from '../api/__mocks__';

/**
 * Global test setup for Vitest.
 * Starts MSW server before all tests.
 */

// Start MSW server before all tests
beforeAll(async () => {
  await server.listen({ onUnhandledFrame: 'error' });
  // Verify MSW is intercepting fetch by making a test request
  try {
    const testResponse = await fetch('http://localhost/test-msw-ping');
    console.log('[MSW] Test fetch status:', testResponse.status);
  } catch (e) {
    console.log('[MSW] Test fetch failed (expected if no handler):', (e as Error).message);
  }
  console.log('[MSW] Server started, fetch is function:', typeof globalThis.fetch === 'function');
  // Test if fetch is actually intercepted
  try {
    const testResponse2 = await fetch('http://localhost/api/test');
    console.log('[MSW] Test fetch 2 status:', testResponse2.status);
  } catch (e) {
    console.log('[MSW] Test fetch 2 failed:', (e as Error).message);
  }
});

// Reset handlers after each test
afterEach(() => server.resetHandlers());

// Stop server after all tests
afterAll(async () => {
  await server.close();
});

// Mock matchMedia for components that use it
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: vi.fn().mockImplementation(query => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

// Mock ResizeObserver
class ResizeObserverMock {
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
}
globalThis.ResizeObserver = ResizeObserverMock as unknown as typeof ResizeObserver;

// Mock IntersectionObserver
class IntersectionObserverMock {
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
}
globalThis.IntersectionObserver =
  IntersectionObserverMock as unknown as typeof IntersectionObserver;
