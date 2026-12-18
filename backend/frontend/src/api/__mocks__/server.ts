import { setupServer } from 'msw/node';
import { handlers } from './handlers';

/**
 * MSW server for Node.js tests (Vitest, Jest).
 * Use this in unit/integration tests that run in Node.js.
 */
export const server = setupServer(...handlers);

/**
 * Start the MSW server before tests.
 * Call in global test setup or beforeAll.
 */
export function startServer(): void {
  server.listen({
    onUnhandledRequest: 'warn',
  });
}

/**
 * Reset handlers between tests.
 * Call in beforeEach or afterEach.
 */
export function resetServer(): void {
  server.resetHandlers();
}

/**
 * Stop the MSW server after all tests.
 * Call in afterAll.
 */
export function stopServer(): void {
  server.close();
}

/**
 * Add custom handlers for a specific test.
 * Use in a test to override specific endpoints.
 */
export function useCustomHandlers(...customHandlers: Parameters<typeof server.use>[0][]): void {
  server.use(...customHandlers);
}