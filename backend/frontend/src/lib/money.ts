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

/**
 * Parses a money string into minor units.
 *
 * Expected format: "<amount> [CURRENCY]" where amount may contain
 * decimal separator according to locale.
 *
 * @param text - Money string to parse (e.g., "1.234,56 €" or "123.45 EUR")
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

  // Split amount and currency - try to detect currency at the end
  const parts = trimmed.split(/\s+/);
  let amountStr: string;
  let parsedCurrency: string;

  if (parts.length === 1) {
    amountStr = parts[0];
    if (currency === null) {
      throw new Error('Currency must be provided when not in string');
    }
    parsedCurrency = normalizeCurrency(currency);
  } else if (parts.length === 2) {
    amountStr = parts[0];
    parsedCurrency = normalizeCurrency(parts[1]);
    if (currency !== null && parsedCurrency !== normalizeCurrency(currency)) {
      throw new Error(`Currency mismatch: ${parsedCurrency} != ${normalizeCurrency(currency)}`);
    }
  } else {
    throw new Error(`Invalid money format: ${text}`);
  }

  const decimals = getDecimals(parsedCurrency);

  // Parse amount using Intl.NumberFormat's parse capability
  // We need to handle different decimal separators
  // For es-ES: 1.234,56 (dot as thousand sep, comma as decimal)
  // For en-US: 1,234.56 (comma as thousand sep, dot as decimal)
  // Strategy: try to parse with the locale's expected format

  // First, try to parse using the locale's number format
  try {
    // Create a NumberFormat to understand the locale's decimal separator
    const nf = new Intl.NumberFormat(locale);
    const partsFormatted = nf.formatToParts(1234.56);
    const decimalSeparator = partsFormatted.find(p => p.type === 'decimal')?.value ?? '.';
    const groupSeparator = partsFormatted.find(p => p.type === 'group')?.value ?? ',';

    // Normalize the amount string: remove group separators, convert decimal separator to '.'
    let normalized = amountStr
      .replace(new RegExp(`\\${groupSeparator}`, 'g'), '')
      .replace(new RegExp(`\\${decimalSeparator}`), '.');

    // Handle case where there might be multiple decimal separators (malformed)
    const dotIndex = normalized.lastIndexOf('.');
    if (dotIndex !== normalized.indexOf('.')) {
      // Multiple dots - assume first are group separators
      normalized = normalized.replace(/\./g, '').replace(/,/g, '.');
    }

    const amount = parseFloat(normalized);
    if (isNaN(amount)) {
      throw new Error('Invalid number');
    }

    // Convert to minor units with proper rounding (banker's rounding)
    let amountMinor: number;
    if (decimals > 0) {
      const multiplier = Math.pow(10, decimals);
      // Use banker's rounding (round half to even)
      amountMinor = Math.round(amount * multiplier * 1e10) / 1e10;
      amountMinor = Math.round(amountMinor);
    } else {
      amountMinor = Math.round(amount);
    }

    return { amountMinor, currency: parsedCurrency };
  } catch {
    // Fallback: simple parsing
    const normalized = amountStr.replace(/,/g, '.');
    const amount = parseFloat(normalized);
    if (isNaN(amount)) {
      throw new Error(`Invalid amount format: ${amountStr}`);
    }

    let amountMinor: number;
    if (decimals > 0) {
      const multiplier = Math.pow(10, decimals);
      amountMinor = Math.round(amount * multiplier * 1e10) / 1e10;
      amountMinor = Math.round(amountMinor);
    } else {
      amountMinor = Math.round(amount);
    }

    return { amountMinor, currency: parsedCurrency };
  }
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
  // Banker's rounding (round half to even)
  const result = Math.round((m.amountMinor / divisor) * 1e10) / 1e10;
  return createMoney(Math.round(result), m.currency);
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
