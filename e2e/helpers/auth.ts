import { expect, type Page } from '@playwright/test';

const DEFAULT_MAILPIT_URL = 'http://localhost:8025';
const DEFAULT_POLL_TIMEOUT_MS = 15_000;
const DEFAULT_POLL_INTERVAL_MS = 250;

const MAGIC_LINK_REGEX = /https?:\/\/[^\s"'<>]+\/auth\/verify\?token=[^\s"'<>]+/;

interface MailpitAddress {
  Address: string;
  Name?: string;
}

interface MailpitMessageSummary {
  ID: string;
  To?: MailpitAddress[];
  Subject?: string;
  Created?: string;
}

interface MailpitMessagesResponse {
  messages?: MailpitMessageSummary[];
}

interface MailpitMessageDetail {
  ID: string;
  Text?: string;
  HTML?: string;
}

export interface LoginOptions {
  /** Base URL for Mailpit HTTP API (default: E2E_MAILPIT_URL or http://localhost:8025). */
  mailpitUrl?: string;
  /** Maximum time to wait for the magic link email in Mailpit (default: 15000ms). */
  timeoutMs?: number;
}

function getMailpitBaseUrl(override?: string): string {
  return (override ?? process.env.E2E_MAILPIT_URL ?? DEFAULT_MAILPIT_URL).replace(/\/$/, '');
}

async function fetchMailpitMessages(mailpitUrl: string): Promise<MailpitMessageSummary[]> {
  const response = await fetch(`${mailpitUrl}/api/v1/messages`);
  if (!response.ok) {
    throw new Error(`Mailpit GET /api/v1/messages failed with status ${response.status}`);
  }
  const data = (await response.json()) as MailpitMessagesResponse;
  return data.messages ?? [];
}

async function fetchMailpitMessageDetail(
  mailpitUrl: string,
  messageId: string
): Promise<MailpitMessageDetail> {
  const response = await fetch(`${mailpitUrl}/api/v1/message/${encodeURIComponent(messageId)}`);
  if (!response.ok) {
    throw new Error(`Mailpit GET /api/v1/message/${messageId} failed with status ${response.status}`);
  }
  return (await response.json()) as MailpitMessageDetail;
}

function isAddressedTo(message: MailpitMessageSummary, email: string): boolean {
  const target = email.trim().toLowerCase();
  return (message.To ?? []).some(recipient => recipient.Address.trim().toLowerCase() === target);
}

/**
 * Extracts the /auth/verify?token=... URL from a Mailpit message body (plain text or HTML).
 */
export function extractMagicLinkUrl(detail: MailpitMessageDetail): string | null {
  const candidates = [detail.Text ?? '', detail.HTML ?? ''];
  for (const body of candidates) {
    const match = MAGIC_LINK_REGEX.exec(body);
    if (match) {
      return match[0].replace(/&amp;/g, '&');
    }
  }
  return null;
}

async function waitForMagicLinkUrl(
  mailpitUrl: string,
  email: string,
  existingMessageIds: Set<string>,
  timeoutMs: number
): Promise<string> {
  const deadline = Date.now() + timeoutMs;

  while (Date.now() < deadline) {
    const messages = await fetchMailpitMessages(mailpitUrl);
    const matching = messages.find(
      msg => !existingMessageIds.has(msg.ID) && isAddressedTo(msg, email)
    );

    if (matching) {
      const detail = await fetchMailpitMessageDetail(mailpitUrl, matching.ID);
      const url = extractMagicLinkUrl(detail);
      if (url) {
        return url;
      }
      throw new Error(
        `Email ${matching.ID} for ${email} did not contain a /auth/verify?token=... magic link`
      );
    }

    await new Promise(resolve => setTimeout(resolve, DEFAULT_POLL_INTERVAL_MS));
  }

  throw new Error(`Timed out after ${timeoutMs}ms waiting for magic link email to ${email} in Mailpit`);
}

/**
 * Authenticates a Playwright browser page through the real magic-link email flow:
 * 1. Requests a magic link via /login.
 * 2. Polls Mailpit's HTTP API (GET /api/v1/messages) for the delivered email.
 * 3. Extracts the /auth/verify?token=... link and navigates to it to establish the session cookie.
 *
 * Why Mailpit instead of a test-only backdoor login endpoint?
 * - Exercises the real email flow end to end (token creation, SMTP delivery, email template
 *   rendering, link extraction, single-use /api/auth/verify exchange and HttpOnly session cookie).
 * - Avoids adding authentication backdoor routes to the backend, keeping production code
 *   safer and E2E coverage faithful to real user behavior.
 */
export async function login(page: Page, email: string, options: LoginOptions = {}): Promise<void> {
  const mailpitUrl = getMailpitBaseUrl(options.mailpitUrl);
  const timeoutMs = options.timeoutMs ?? DEFAULT_POLL_TIMEOUT_MS;

  // Snapshot pre-existing message IDs so repeated logins with the same email never read stale links
  const existingMessages = await fetchMailpitMessages(mailpitUrl);
  const existingIds = new Set(existingMessages.map(msg => msg.ID));

  await page.goto('/login');
  await page.getByLabel('Correo electrónico').fill(email);
  await page.getByRole('button', { name: 'Enviar enlace mágico' }).click();
  await expect(page.getByRole('heading', { name: 'Revisa tu correo' })).toBeVisible();

  const magicLinkUrl = await waitForMagicLinkUrl(mailpitUrl, email, existingIds, timeoutMs);

  await page.goto(magicLinkUrl);
  await expect(page).not.toHaveURL(/\/(login|auth\/verify)/);
  await expect(page.getByRole('navigation', { name: 'Menú principal' })).toBeVisible();
}
