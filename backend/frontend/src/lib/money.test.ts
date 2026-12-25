import { describe, it, expect } from 'vitest';
import sharedMoneyCases from '../../../../shared/money-cases.json';
import {
  getDecimals,
  formatMoney,
  parseMoney,
  createMoney,
  addMoney,
  subtractMoney,
  negateMoney,
  multiplyMoney,
  divideMoney,
  absMoney,
  isPositive,
  isNegative,
  isZero,
  moneyToDict,
  moneyFromDict,
  formatMoneyObject,
  parseMoneyObject,
} from './money';

describe('money utilities', () => {
  describe('getDecimals', () => {
    it('returns 0 for JPY', () => {
      expect(getDecimals('JPY')).toBe(0);
      expect(getDecimals('jpy')).toBe(0);
    });

    it('returns 2 for EUR', () => {
      expect(getDecimals('EUR')).toBe(2);
      expect(getDecimals('eur')).toBe(2);
    });

    it('returns 2 for USD', () => {
      expect(getDecimals('USD')).toBe(2);
    });

    it('returns 3 for KWD', () => {
      expect(getDecimals('KWD')).toBe(3);
    });

    it('returns default 2 for unknown currency', () => {
      expect(getDecimals('XYZ')).toBe(2);
    });
  });

  describe('formatMoney', () => {
    it('formats EUR with 2 decimals', () => {
      // en-US shows EUR symbol with dot decimal
      expect(formatMoney(12345, 'EUR', 'en-US')).toContain('123.45');
      expect(formatMoney(12345, 'EUR', 'en-US')).toContain('€');
      // es-ES shows EUR symbol with comma decimal
      expect(formatMoney(12345, 'EUR', 'es-ES')).toContain('123,45');
      expect(formatMoney(12345, 'EUR', 'es-ES')).toContain('€');
    });

    it('formats JPY with 0 decimals', () => {
      // JPY doesn't use thousand separators for small numbers in most locales
      // es-ES uses "JPY" code instead of ¥ symbol
      expect(formatMoney(1000, 'JPY', 'es-ES')).toContain('1000');
      expect(formatMoney(1000, 'JPY', 'es-ES')).toContain('JPY');
      // Larger numbers may have separators
      expect(formatMoney(1000000, 'JPY', 'es-ES')).toContain('1.000.000');
    });

    it('formats KWD with 3 decimals', () => {
      expect(formatMoney(123456, 'KWD', 'en-US')).toContain('123.456');
    });

    it('formats negative amounts', () => {
      expect(formatMoney(-12345, 'EUR', 'es-ES')).toContain('123,45');
      expect(formatMoney(-12345, 'EUR', 'es-ES')).toContain('-');
    });

    it('formats zero', () => {
      expect(formatMoney(0, 'EUR', 'es-ES')).toContain('0,00');
    });
  });

  describe('parseMoney', () => {
    it('parses EUR amount with currency in string', () => {
      const result = parseMoney('123.45 EUR', null, 'en-US');
      expect(result.amountMinor).toBe(12345);
      expect(result.currency).toBe('EUR');
    });

    it('parses EUR amount with separate currency', () => {
      const result = parseMoney('123.45', 'EUR', 'en-US');
      expect(result.amountMinor).toBe(12345);
      expect(result.currency).toBe('EUR');
    });

    it('parses JPY with 0 decimals', () => {
      const result = parseMoney('1000 JPY', null, 'en-US');
      expect(result.amountMinor).toBe(1000);
      expect(result.currency).toBe('JPY');
    });

    it('parses KWD with 3 decimals', () => {
      const result = parseMoney('123.456', 'KWD', 'en-US');
      expect(result.amountMinor).toBe(123456);
      expect(result.currency).toBe('KWD');
    });

    it('parses negative amounts', () => {
      const result = parseMoney('-123.45', 'EUR', 'en-US');
      expect(result.amountMinor).toBe(-12345);
    });

    it('throws on currency mismatch', () => {
      expect(() => parseMoney('100 USD', 'EUR', 'en-US')).toThrow('Currency mismatch');
    });

    it('throws on empty string', () => {
      expect(() => parseMoney('', 'EUR', 'en-US')).toThrow('Empty money string');
    });

    it('throws on invalid format', () => {
      expect(() => parseMoney('100 200 300', 'EUR', 'en-US')).toThrow('Invalid money format');
    });
  });

  describe('createMoney', () => {
    it('creates Money object', () => {
      const m = createMoney(1000, 'EUR');
      expect(m.amountMinor).toBe(1000);
      expect(m.currency).toBe('EUR');
    });

    it('normalizes currency to uppercase', () => {
      const m = createMoney(1000, 'eur');
      expect(m.currency).toBe('EUR');
    });

    it('throws on non-integer amountMinor', () => {
      expect(() => createMoney(100.5, 'EUR')).toThrow('amountMinor must be integer');
    });

    it('throws on invalid currency length', () => {
      expect(() => createMoney(1000, 'EURO')).toThrow('Currency must be 3-letter');
    });
  });

  describe('addMoney', () => {
    it('adds two Money values with same currency', () => {
      const m1 = createMoney(1000, 'EUR');
      const m2 = createMoney(500, 'EUR');
      const result = addMoney(m1, m2);
      expect(result.amountMinor).toBe(1500);
      expect(result.currency).toBe('EUR');
    });

    it('throws on different currencies', () => {
      const m1 = createMoney(1000, 'EUR');
      const m2 = createMoney(500, 'USD');
      expect(() => addMoney(m1, m2)).toThrow('different currencies');
    });
  });

  describe('subtractMoney', () => {
    it('subtracts two Money values with same currency', () => {
      const m1 = createMoney(1000, 'EUR');
      const m2 = createMoney(500, 'EUR');
      const result = subtractMoney(m1, m2);
      expect(result.amountMinor).toBe(500);
      expect(result.currency).toBe('EUR');
    });

    it('throws on different currencies', () => {
      const m1 = createMoney(1000, 'EUR');
      const m2 = createMoney(500, 'USD');
      expect(() => subtractMoney(m1, m2)).toThrow('different currencies');
    });
  });

  describe('negateMoney', () => {
    it('negates Money value', () => {
      const m = createMoney(1000, 'EUR');
      const result = negateMoney(m);
      expect(result.amountMinor).toBe(-1000);
      expect(result.currency).toBe('EUR');
    });

    it('double negation returns original', () => {
      const m = createMoney(1000, 'EUR');
      expect(negateMoney(negateMoney(m))).toEqual(m);
    });
  });

  describe('multiplyMoney', () => {
    it('multiplies Money by integer factor', () => {
      const m = createMoney(1000, 'EUR');
      const result = multiplyMoney(m, 3);
      expect(result.amountMinor).toBe(3000);
      expect(result.currency).toBe('EUR');
    });

    it('throws on non-integer factor', () => {
      const m = createMoney(1000, 'EUR');
      expect(() => multiplyMoney(m, 1.5)).toThrow('factor must be integer');
    });
  });

  describe('divideMoney', () => {
    it('divides Money by integer divisor', () => {
      const m = createMoney(1000, 'EUR');
      const result = divideMoney(m, 2);
      expect(result.amountMinor).toBe(500);
      expect(result.currency).toBe('EUR');
    });

    it('throws on division by zero', () => {
      const m = createMoney(1000, 'EUR');
      expect(() => divideMoney(m, 0)).toThrow('Cannot divide Money by zero');
    });

    it('throws on non-integer divisor', () => {
      const m = createMoney(1000, 'EUR');
      expect(() => divideMoney(m, 1.5)).toThrow('divisor must be integer');
    });

    it('uses banker rounding', () => {
      const m = createMoney(1000, 'EUR');
      const result = divideMoney(m, 3);
      expect(result.amountMinor).toBe(333);
    });
  });

  describe('absMoney', () => {
    it('returns absolute value', () => {
      const m1 = createMoney(1000, 'EUR');
      const m2 = createMoney(-1000, 'EUR');
      expect(absMoney(m1).amountMinor).toBe(1000);
      expect(absMoney(m2).amountMinor).toBe(1000);
    });

    it('is idempotent', () => {
      const m = createMoney(-1000, 'EUR');
      expect(absMoney(absMoney(m))).toEqual(absMoney(m));
    });
  });

  describe('isPositive/isNegative/isZero', () => {
    it('identifies positive', () => {
      expect(isPositive(createMoney(1000, 'EUR'))).toBe(true);
      expect(isNegative(createMoney(1000, 'EUR'))).toBe(false);
      expect(isZero(createMoney(1000, 'EUR'))).toBe(false);
    });

    it('identifies negative', () => {
      expect(isPositive(createMoney(-1000, 'EUR'))).toBe(false);
      expect(isNegative(createMoney(-1000, 'EUR'))).toBe(true);
      expect(isZero(createMoney(-1000, 'EUR'))).toBe(false);
    });

    it('identifies zero', () => {
      expect(isPositive(createMoney(0, 'EUR'))).toBe(false);
      expect(isNegative(createMoney(0, 'EUR'))).toBe(false);
      expect(isZero(createMoney(0, 'EUR'))).toBe(true);
    });
  });

  describe('moneyToDict/moneyFromDict', () => {
    it('serializes to dict', () => {
      const m = createMoney(12345, 'EUR');
      const d = moneyToDict(m);
      expect(d).toEqual({ amountMinor: 12345, currency: 'EUR' });
    });

    it('deserializes from dict', () => {
      const m = moneyFromDict({ amountMinor: 12345, currency: 'EUR' });
      expect(m.amountMinor).toBe(12345);
      expect(m.currency).toBe('EUR');
    });

    it('round trips', () => {
      const m = createMoney(12345, 'EUR');
      const d = moneyToDict(m);
      const m2 = moneyFromDict(d);
      expect(m2).toEqual(m);
    });
  });

  describe('formatMoneyObject/parseMoneyObject', () => {
    it('round trips format -> parse', () => {
      const original = createMoney(12345, 'EUR');
      // Format without currency symbol for parsing
      const formatted = formatMoneyObject(original, 'en-US').replace('€', '').trim();
      const parsed = parseMoneyObject(`${formatted} EUR`, null, 'en-US');
      expect(parsed).toEqual(original);
    });

    it('round trips parse -> format', () => {
      const parsed = parseMoneyObject('123.45 EUR', null, 'en-US');
      const formatted = formatMoneyObject(parsed, 'en-US');
      expect(formatted).toContain('123.45');
      expect(formatted).toContain('€');
    });
  });

  describe('shared money-cases.json parity', () => {
    it('contains 40 shared cases', () => {
      expect(sharedMoneyCases.cases).toHaveLength(40);
    });

    it.each(sharedMoneyCases.cases)(
      '$id',
      ({ input, currency, locale, expected_minor, expected_currency }) => {
        const result = parseMoney(input, currency, locale);
        expect(result.amountMinor).toBe(expected_minor);
        expect(result.currency).toBe(expected_currency);
      }
    );

    it('uses exact banker rounding on divideMoney', () => {
      expect(divideMoney(createMoney(1, 'EUR'), 2).amountMinor).toBe(0);
      expect(divideMoney(createMoney(3, 'EUR'), 2).amountMinor).toBe(2);
      expect(divideMoney(createMoney(5, 'EUR'), 2).amountMinor).toBe(2);
      expect(divideMoney(createMoney(-3, 'EUR'), 2).amountMinor).toBe(-2);
    });
  });

  describe('error and validation contract', () => {
    it('rejects invalid currency lengths', () => {
      expect(() => getDecimals('EU')).toThrow('Currency must be 3-letter ISO 4217 code, got EU');
      expect(() => createMoney(100, 'EURO')).toThrow(
        'Currency must be 3-letter ISO 4217 code, got EURO'
      );
    });

    it('rejects empty, missing-currency, mismatched, and invalid parseMoney inputs', () => {
      expect(() => parseMoney('   ', 'EUR')).toThrow('Empty money string');
      expect(() => parseMoney('12.34')).toThrow('Currency must be provided when not in string');
      expect(() => parseMoney('12.34 USD', 'EUR', 'en-US')).toThrow(
        'Currency mismatch: USD != EUR'
      );
      expect(() => parseMoney('12.34', 'EUR', 'fr-FR')).toThrow('Invalid amount format: 12.34');
      expect(() => parseMoney('abc', 'EUR', 'en-US')).toThrow('Invalid money format: abc');
    });

    it('treats dot as grouping separator in es-ES', () => {
      expect(parseMoney('12.34', 'EUR', 'es-ES')).toEqual({
        amountMinor: 123400,
        currency: 'EUR',
      });
    });

    it('rejects non-integer amounts, factors, divisors, and division by zero', () => {
      expect(() => createMoney(1.5, 'EUR')).toThrow('amountMinor must be integer, got 1.5');
      expect(() => multiplyMoney(createMoney(100, 'EUR'), 1.5)).toThrow(
        'factor must be integer, got 1.5'
      );
      expect(() => divideMoney(createMoney(100, 'EUR'), 2.5)).toThrow(
        'divisor must be integer, got 2.5'
      );
      expect(() => divideMoney(createMoney(100, 'EUR'), 0)).toThrow('Cannot divide Money by zero');
    });

    it('rejects cross-currency addMoney and subtractMoney', () => {
      expect(() => addMoney(createMoney(100, 'EUR'), createMoney(100, 'USD'))).toThrow(
        'Cannot add Money with different currencies: EUR + USD'
      );
      expect(() => subtractMoney(createMoney(100, 'EUR'), createMoney(100, 'USD'))).toThrow(
        'Cannot subtract Money with different currencies: EUR - USD'
      );
    });

    it('returns absolute value for negative and positive Money', () => {
      expect(absMoney(createMoney(-250, 'EUR'))).toEqual({ amountMinor: 250, currency: 'EUR' });
      expect(absMoney(createMoney(250, 'EUR'))).toEqual({ amountMinor: 250, currency: 'EUR' });
    });
  });

  describe('arithmetic properties', () => {
    const currencies = ['USD', 'EUR', 'JPY', 'KWD', 'GBP'] as const;

    currencies.forEach(currency => {
      describe(currency, () => {
        it('addition is commutative', () => {
          const m1 = createMoney(1234, currency);
          const m2 = createMoney(567, currency);
          expect(addMoney(m1, m2).amountMinor).toBe(addMoney(m2, m1).amountMinor);
        });

        it('addition is associative', () => {
          const m1 = createMoney(1234, currency);
          const m2 = createMoney(567, currency);
          const m3 = createMoney(890, currency);
          expect(addMoney(addMoney(m1, m2), m3).amountMinor).toBe(
            addMoney(m1, addMoney(m2, m3)).amountMinor
          );
        });

        it('zero is additive identity', () => {
          const m = createMoney(1234, currency);
          const zero = createMoney(0, currency);
          expect(addMoney(m, zero).amountMinor).toBe(m.amountMinor);
          expect(addMoney(zero, m).amountMinor).toBe(m.amountMinor);
        });

        it('subtraction is inverse of addition', () => {
          const m1 = createMoney(1234, currency);
          const m2 = createMoney(567, currency);
          expect(subtractMoney(addMoney(m1, m2), m2).amountMinor).toBe(m1.amountMinor);
        });

        it('negation is inverse', () => {
          const m = createMoney(1234, currency);
          expect(negateMoney(negateMoney(m)).amountMinor).toBe(m.amountMinor);
        });

        it('multiplication distributes over addition', () => {
          const m1 = createMoney(1234, currency);
          const m2 = createMoney(567, currency);
          const factor = 3;
          const left = multiplyMoney(addMoney(m1, m2), factor);
          const right = addMoney(multiplyMoney(m1, factor), multiplyMoney(m2, factor));
          expect(left.amountMinor).toBe(right.amountMinor);
        });

        it('division by 1 is identity', () => {
          const m = createMoney(1234, currency);
          expect(divideMoney(m, 1).amountMinor).toBe(m.amountMinor);
        });
      });
    });
  });
});
