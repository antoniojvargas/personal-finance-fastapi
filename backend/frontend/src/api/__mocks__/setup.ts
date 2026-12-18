import { setupWorker } from 'msw/browser';
import { handlers } from './handlers';

/**
 * MSW worker for browser-based tests.
 * Use this in integration tests that run in the browser (e.g., Playwright).
 */
export const worker = setupWorker(...handlers);

/**
 * Initialize MSW worker for browser tests.
 * Call this once before running browser tests.
 */
export async function initializeMSW(): Promise<void> {
  await worker.start({
    onUnhandledRequest: 'warn',
    serviceWorker: {
      url: '/mockServiceWorker.js',
    },
  });
}

/**
 * Stop MSW worker.
 */
export function stopMSW(): void {
  worker.stop();
}