import { describe, expect, it } from 'vitest';
import {
  minorToMajorNumber,
  parseSpendingGroupLabel,
  transformCashflowByCurrency,
  transformSpendingByCurrency,
} from './report-transforms';

describe('report-transforms', () => {
  describe('parseSpendingGroupLabel', () => {
    it('extracts category and ISO currency suffix from backend group labels', () => {
      expect(parseSpendingGroupLabel('Comida (EUR)')).toEqual({
        category: 'Comida',
        currency: 'EUR',
      });
      expect(parseSpendingGroupLabel('Travel & Flights (USD)')).toEqual({
        category: 'Travel & Flights',
        currency: 'USD',
      });
    });

    it('falls back gracefully when currency suffix or category is missing', () => {
      expect(parseSpendingGroupLabel('Varios', 'MXN')).toEqual({
        category: 'Varios',
        currency: 'MXN',
      });
      expect(parseSpendingGroupLabel('   ', 'EUR')).toEqual({
        category: 'Sin categoría',
        currency: 'EUR',
      });
    });
  });

  describe('minorToMajorNumber', () => {
    it('respects currency decimal places (2 for EUR/USD, 0 for JPY)', () => {
      expect(minorToMajorNumber(12345, 'EUR')).toBe(123.45);
      expect(minorToMajorNumber(-5025, 'USD')).toBe(-50.25);
      expect(minorToMajorNumber(1500, 'JPY')).toBe(1500);
    });
  });

  describe('transformSpendingByCurrency', () => {
    it('separates currencies without mixing totals, sorts descending and calculates sharePercent', () => {
      const result = transformSpendingByCurrency([
        { group: 'Transporte (EUR)', amount_minor: 15000, count: 3 },
        { group: 'Comida (EUR)', amount_minor: 45000, count: 9 },
        { group: 'Hotel (USD)', amount_minor: 20000, count: 1 },
        { group: 'Ramen (JPY)', amount_minor: 1800, count: 2 },
      ]);

      expect(result.map(g => g.currency)).toEqual(['EUR', 'JPY', 'USD']);

      const eur = result[0];
      expect(eur.totalMinor).toBe(60000);
      expect(eur.totalMajor).toBe(600);
      expect(eur.items).toEqual([
        {
          category: 'Comida',
          currency: 'EUR',
          amountMinor: 45000,
          amountMajor: 450,
          count: 9,
          sharePercent: 75,
        },
        {
          category: 'Transporte',
          currency: 'EUR',
          amountMinor: 15000,
          amountMajor: 150,
          count: 3,
          sharePercent: 25,
        },
      ]);

      const jpy = result[1];
      expect(jpy.totalMinor).toBe(1800);
      expect(jpy.totalMajor).toBe(1800);
      expect(jpy.items[0].amountMajor).toBe(1800);
      expect(jpy.items[0].sharePercent).toBe(100);

      const usd = result[2];
      expect(usd.totalMinor).toBe(20000);
      expect(usd.totalMajor).toBe(200);
    });

    it('returns empty array when there are no items', () => {
      expect(transformSpendingByCurrency([])).toEqual([]);
    });
  });

  describe('transformCashflowByCurrency', () => {
    it('groups cashflow by currency, sorts chronologically and computes totals per currency', () => {
      const result = transformCashflowByCurrency([
        {
          month: '2026-02',
          income_minor: 300000,
          expense_minor: 180000,
          net_minor: 120000,
          currency: 'EUR',
        },
        {
          month: '2026-01',
          income_minor: 250000,
          expense_minor: 270000,
          net_minor: -20000,
          currency: 'EUR',
        },
        {
          month: '2026-01',
          income_minor: 100000,
          expense_minor: 40000,
          net_minor: 60000,
          currency: 'USD',
        },
      ]);

      expect(result.map(g => g.currency)).toEqual(['EUR', 'USD']);

      const eur = result[0];
      expect(eur.months.map(m => m.month)).toEqual(['2026-01', '2026-02']);
      expect(eur.totalIncomeMinor).toBe(550000);
      expect(eur.totalExpenseMinor).toBe(450000);
      expect(eur.totalNetMinor).toBe(100000);
      expect(eur.months[0].incomeMajor).toBe(2500);
      expect(eur.months[0].expenseMajor).toBe(2700);
      expect(eur.months[0].netMajor).toBe(-200);

      const usd = result[1];
      expect(usd.totalIncomeMinor).toBe(100000);
      expect(usd.totalExpenseMinor).toBe(40000);
      expect(usd.totalNetMinor).toBe(60000);
    });

    it('returns empty array when there are no cashflow months', () => {
      expect(transformCashflowByCurrency([])).toEqual([]);
    });
  });
});
