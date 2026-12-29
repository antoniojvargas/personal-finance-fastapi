import { test as base, expect } from '@playwright/test';

interface CspViolation {
  source: 'event' | 'console';
  detail: string;
}

const CSP_CONSOLE_RE = /content security policy|refused to (load|execute|connect|apply|frame)/i;

/**
 * Extended Playwright test fixture that fails the test if any Content Security Policy
 * violation occurs via either `securitypolicyviolation` DOM events or browser console errors.
 */
export const test = base.extend({
  page: async ({ page }, use) => {
    const violations: CspViolation[] = [];

    await page.exposeFunction('__reportCspViolation', (detail: string) => {
      violations.push({ source: 'event', detail });
    });

    await page.addInitScript(() => {
      const report = (window as unknown as { __reportCspViolation?: (detail: string) => void })
        .__reportCspViolation;
      if (!report) return;
      document.addEventListener('securitypolicyviolation', event => {
        report(
          `${event.effectiveDirective} blocked ${event.blockedURI || 'inline'} (${event.sourceFile || 'document'}:${event.lineNumber})`
        );
      });
    });

    const onConsole = (message: { type(): string; text(): string }) => {
      if (message.type() === 'error' && CSP_CONSOLE_RE.test(message.text())) {
        violations.push({ source: 'console', detail: message.text() });
      }
    };

    page.on('console', onConsole);
    try {
      await use(page);
    } finally {
      page.off('console', onConsole);
    }

    expect(
      violations,
      `Unexpected CSP violation(s) detected:\n${violations.map(v => `- [${v.source}] ${v.detail}`).join('\n')}`
    ).toEqual([]);
  },
});

export { expect };
