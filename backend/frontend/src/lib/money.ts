/**
 * Money utility for frontend - mirrors backend's finance.core.money.Money class.
 *
 * Amounts are stored in minor units (cents, eurocents, etc.) as integers
 * to avoid floating-point precision errors. Currency is stored as ISO 4217
 * 3-letter code.
 *
 * The sign of amountMinor indicates direction:
 * - positive = income/money in
 * - negative = expense/money out
 */

// Currency decimal places (ISO 4217) - mirrors backend _CURRENCY_DECIMALS
const CURRENCY_DECIMALS: Record<string, number> = {
  // 0 decimals
  JPY: 0,
  KRW: 0,
  VND: 0,
  CLP: 0,
  PYG: 0,
  // 2 decimals (most currencies)
  USD: 2,
  EUR: 2,
  GBP: 2,
  CAD: 2,
  AUD: 2,
  CHF: 2,
  CNY: 2,
  MXN: 2,
  BRL: 2,
  ARS: 2,
  COP: 2,
  PEN: 2,
  UYU: 2,
  // 3 decimals
  KWD: 3,
  BHD: 3,
  OMR: 3,
  JOD: 3,
  TND: 3,
  LYD: 3,
};

const DEFAULT_DECIMALS = 2;

/**
 * Normalizes currency code to uppercase 3-letter ISO 4217 format.
 */
function normalizeCurrency(currency: string): string {
  const upper = currency.trim().toUpperCase();
  if (upper.length !== 3) {
    throw new Error(`Currency must be 3-letter ISO 4217 code, got ${currency}`);
  }
  return upper;
}

/**
 * Gets the number of decimal places for a currency.
 */
export function getDecimals(currency: string): number {
  const normalized = normalizeCurrency(currency);
  return CURRENCY_DECIMALS[normalized] ?? DEFAULT_DECIMALS;
}

/**
 * Formats a minor unit amount as a localized currency string.
 *
 * @param amountMinor - Amount in minor units (e.g., cents for EUR)
 * @param currency - ISO 4217 currency code
 * @param locale - BCP 47 locale tag (default: 'es-ES')
 * @returns Formatted string like "1.234,56 €" or "¥1,000"
 */
export function formatMoney(amountMinor: number, currency: string, locale = 'es-ES'): string {
  const normalizedCurrency = normalizeCurrency(currency);
  const decimals = getDecimals(normalizedCurrency);

  if (decimals === 0) {
    // For 0-decimal currencies, use integer formatting
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency: normalizedCurrency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    }).format(amountMinor);
  }

  // Convert minor units to major units
  const major = amountMinor / Math.pow(10, decimals);

  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: normalizedCurrency,
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(major);
}

const TRAILING_CURRENCY_RE = /^(.*\S)\s+([A-Za-z]{3})$/;
const CANONICAL_DECIMAL_RE = /^[+-]?\d+(?:\.\d+)?$/;
const WHITESPACE_GROUPS = [' ', '\u00a0', '\u202f'];
const APOSTROPHE_GROUPS = ["'", '\u2019'];

/**
 * Resolves locale decimal and grouping separators using a 7-digit sample so
 * locales that omit grouping on 4-digit numbers (e.g. es-ES) are accurate.
 */
function getLocaleSeparators(locale: string): { decimalSep: string; groupSeps: string[] } {
  const normalizedLocale = locale.trim().replace('_', '-');
  const nf = new Intl.NumberFormat(normalizedLocale);
  const partsFormatted = nf.formatToParts(1234567.89);
  const decimalSep = partsFormatted.find(p => p.type === 'decimal')?.value ?? '.';
  const rawGroup = partsFormatted.find(p => p.type === 'group')?.value;

  const groupSet = new Set<string>();
  if (rawGroup && rawGroup !== decimalSep) {
    groupSet.add(rawGroup);
  }
  if (rawGroup && WHITESPACE_GROUPS.includes(rawGroup)) {
    for (const ws of WHITESPACE_GROUPS) {
      groupSet.add(ws);
    }
  }
  if (rawGroup && APOSTROPHE_GROUPS.includes(rawGroup)) {
    for (const ap of APOSTROPHE_GROUPS) {
      groupSet.add(ap);
    }
  }
  return { decimalSep, groupSeps: Array.from(groupSet) };
}

/**
 * Parses a canonical decimal string (e.g. "-12.345") into minor units using
 * exact BigInt arithmetic and banker's rounding (ROUND_HALF_EVEN).
 */
function roundDecimalToMinor(normalized: string, decimals: number): number {
  const negative = normalized.startsWith('-');
  const unsigned = normalized.replace(/^[+-]/, '');
  const [intPart, fracPart = ''] = unsigned.split('.');

  const paddedFrac = fracPart.padEnd(decimals, '0');
  const keptDigits = intPart + paddedFrac.slice(0, decimals);
  const remainder = paddedFrac.slice(decimals);

  let magnitude = BigInt(keptDigits);
  if (remainder.length > 0) {
    const first = remainder[0];
    const restNonZero = /[1-9]/.test(remainder.slice(1));
    if (first > '5' || (first === '5' && restNonZero)) {
      magnitude += 1n;
    } else if (first === '5' && !restNonZero && magnitude % 2n !== 0n) {
      magnitude += 1n;
    }
  }

  const signed = negative && magnitude !== 0n ? -magnitude : magnitude;
  return Number(signed);
}

/**
 * Divides two integers using exact BigInt banker's rounding (ROUND_HALF_EVEN).
 */
function divRoundHalfEven(numerator: number, divisor: number): number {
  const neg = numerator < 0 !== divisor < 0;
  const num = BigInt(Math.abs(numerator));
  const den = BigInt(Math.abs(divisor));
  let quotient = num / den;
  const rem = num % den;
  const twiceRem = rem * 2n;
  if (twiceRem > den || (twiceRem === den && quotient % 2n !== 0n)) {
    quotient += 1n;
  }
  return Number(neg && quotient !== 0n ? -quotient : quotient);
}

/**
 * Parses a money string into minor units.
 *
 * Expected format: "<amount> [CURRENCY]" where amount may contain
 * grouping and decimal separators according to locale.
 *
 * @param text - Money string to parse (e.g., "1.234,56 EUR" or "123.45 EUR")
 * @param currency - Expected currency code (required if not in string)
 * @param locale - BCP 47 locale tag for parsing (default: 'es-ES')
 * @returns Amount in minor units
 * @throws Error if parsing fails or currency mismatch
 */
export function parseMoney(
  text: string,
  currency: string | null = null,
  locale = 'es-ES'
): { amountMinor: number; currency: string } {
  const trimmed = text.trim();
  if (!trimmed) {
    throw new Error('Empty money string');
  }

  // Peel trailing 3-letter currency code even when amount contains space grouping.
  let amountStr: string;
  let parsedCurrency: string;
  const match = TRAILING_CURRENCY_RE.exec(trimmed);
  if (match) {
    amountStr = match[1];
    parsedCurrency = normalizeCurrency(match[2]);
    if (currency !== null && parsedCurrency !== normalizeCurrency(currency)) {
      throw new Error(`Currency mismatch: ${parsedCurrency} != ${normalizeCurrency(currency)}`);
    }
  } else {
    if (currency === null) {
      throw new Error('Currency must be provided when not in string');
    }
    amountStr = trimmed;
    parsedCurrency = normalizeCurrency(currency);
  }

  const { decimalSep, groupSeps } = getLocaleSeparators(locale);

  for (const ch of amountStr) {
    if (/\s/.test(ch) && !groupSeps.includes(ch)) {
      throw new Error(`Invalid money format: ${text}`);
    }
  }

  let normalized = amountStr;
  for (const sep of groupSeps) {
    normalized = normalized.split(sep).join('');
  }
  if (decimalSep !== '.') {
    if (normalized.includes('.')) {
      throw new Error(`Invalid amount format: ${amountStr}`);
    }
    normalized = normalized.replace(decimalSep, '.');
  }

  if (!CANONICAL_DECIMAL_RE.test(normalized)) {
    throw new Error(`Invalid money format: ${text}`);
  }

  const decimals = getDecimals(parsedCurrency);
  const amountMinor = roundDecimalToMinor(normalized, decimals);
  return { amountMinor, currency: parsedCurrency };
}

/**
 * Creates a Money object (immutable value object).
 */
export interface Money {
  amountMinor: number;
  currency: string;
}

/**
 * Factory function to create a Money object with validation.
 */
export function createMoney(amountMinor: number, currency: string): Money {
  if (!Number.isInteger(amountMinor)) {
    throw new Error(`amountMinor must be integer, got ${amountMinor}`);
  }
  return {
    amountMinor,
    currency: normalizeCurrency(currency),
  };
}

/**
 * Adds two Money values (same currency required).
 */
export function addMoney(a: Money, b: Money): Money {
  if (a.currency !== b.currency) {
    throw new Error(`Cannot add Money with different currencies: ${a.currency} + ${b.currency}`);
  }
  return createMoney(a.amountMinor + b.amountMinor, a.currency);
}

/**
 * Subtracts two Money values (same currency required).
 */
export function subtractMoney(a: Money, b: Money): Money {
  if (a.currency !== b.currency) {
    throw new Error(
      `Cannot subtract Money with different currencies: ${a.currency} - ${b.currency}`
    );
  }
  return createMoney(a.amountMinor - b.amountMinor, a.currency);
}

/**
 * Negates a Money value.
 */
export function negateMoney(m: Money): Money {
  return createMoney(-m.amountMinor, m.currency);
}

/**
 * Multiplies a Money value by an integer factor.
 */
export function multiplyMoney(m: Money, factor: number): Money {
  if (!Number.isInteger(factor)) {
    throw new Error(`factor must be integer, got ${factor}`);
  }
  return createMoney(m.amountMinor * factor, m.currency);
}

/**
 * Divides a Money value by an integer divisor (with banker's rounding).
 */
export function divideMoney(m: Money, divisor: number): Money {
  if (!Number.isInteger(divisor)) {
    throw new Error(`divisor must be integer, got ${divisor}`);
  }
  if (divisor === 0) {
    throw new Error('Cannot divide Money by zero');
  }
  return createMoney(divRoundHalfEven(m.amountMinor, divisor), m.currency);
}

/**
 * Returns absolute value of Money.
 */
export function absMoney(m: Money): Money {
  return createMoney(Math.abs(m.amountMinor), m.currency);
}

/**
 * Checks if Money is positive.
 */
export function isPositive(m: Money): boolean {
  return m.amountMinor > 0;
}

/**
 * Checks if Money is negative.
 */
export function isNegative(m: Money): boolean {
  return m.amountMinor < 0;
}

/**
 * Checks if Money is zero.
 */
export function isZero(m: Money): boolean {
  return m.amountMinor === 0;
}

/**
 * Serializes Money to plain object for JSON.
 */
export function moneyToDict(m: Money): { amountMinor: number; currency: string } {
  return { amountMinor: m.amountMinor, currency: m.currency };
}

/**
 * Deserializes Money from plain object.
 */
export function moneyFromDict(data: { amountMinor: number; currency: string }): Money {
  return createMoney(data.amountMinor, data.currency);
}

/**
 * Formats Money object using locale.
 */
export function formatMoneyObject(m: Money, locale = 'es-ES'): string {
  return formatMoney(m.amountMinor, m.currency, locale);
}

/**
 * Parses string to Money object.
 */
export function parseMoneyObject(
  text: string,
  currency: string | null = null,
  locale = 'es-ES'
): Money {
  const { amountMinor, currency: parsedCurrency } = parseMoney(text, currency, locale);
  return createMoney(amountMinor, parsedCurrency);
}
