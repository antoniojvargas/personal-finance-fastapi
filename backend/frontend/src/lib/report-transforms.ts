import type { components } from '../api/types';
import { getDecimals } from './money';

export type SpendingReportItem = components['schemas']['SpendingReportItem'];
export type CashflowMonth = components['schemas']['CashflowMonth'];

export interface SpendingCategoryPoint {
  category: string;
  currency: string;
  amountMinor: number;
  amountMajor: number;
  count: number;
  sharePercent: number;
}

export interface CurrencySpendingGroup {
  currency: string;
  totalMinor: number;
  totalMajor: number;
  items: SpendingCategoryPoint[];
}

export interface CashflowPoint {
  month: string;
  monthLabel: string;
  currency: string;
  incomeMinor: number;
  expenseMinor: number;
  netMinor: number;
  incomeMajor: number;
  expenseMajor: number;
  netMajor: number;
}

export interface CurrencyCashflowGroup {
  currency: string;
  totalIncomeMinor: number;
  totalExpenseMinor: number;
  totalNetMinor: number;
  months: CashflowPoint[];
}

const CURRENCY_SUFFIX_RE = /^(.*)\s+\(([A-Z]{3})\)$/;

export function minorToMajorNumber(amountMinor: number, currency: string): number {
  const decimals = getDecimals(currency);
  if (decimals === 0) return amountMinor;
  return amountMinor / 10 ** decimals;
}

/**
 * Extracts category name and ISO currency code from backend group label (e.g. "Food (EUR)").
 */
export function parseSpendingGroupLabel(
  group: string,
  fallbackCurrency = 'EUR'
): { category: string; currency: string } {
  const trimmed = group.trim();
  const match = CURRENCY_SUFFIX_RE.exec(trimmed);
  if (match) {
    return {
      category: match[1].trim() || 'Sin categoría',
      currency: match[2],
    };
  }
  return {
    category: trimmed || 'Sin categoría',
    currency: fallbackCurrency,
  };
}

export function formatShortMonth(monthStr: string): string {
  const [yearPart, monthPart] = monthStr.split('-').map(Number);
  if (!yearPart || !monthPart) return monthStr;
  const date = new Date(yearPart, monthPart - 1, 1);
  return new Intl.DateTimeFormat('es-ES', {
    month: 'short',
    year: '2-digit',
  }).format(date);
}

/**
 * Groups spending items by currency (never summing across currencies),
 * converts minor units to major units for Recharts, computes share percentages,
 * and sorts categories descending by amount.
 */
export function transformSpendingByCurrency(
  items: SpendingReportItem[],
  fallbackCurrency = 'EUR'
): CurrencySpendingGroup[] {
  const byCurrency = new Map<
    string,
    Array<{ category: string; amountMinor: number; count: number }>
  >();

  for (const item of items) {
    const { category, currency } = parseSpendingGroupLabel(item.group, fallbackCurrency);
    const list = byCurrency.get(currency) ?? [];
    list.push({
      category,
      amountMinor: item.amount_minor,
      count: item.count,
    });
    byCurrency.set(currency, list);
  }

  return Array.from(byCurrency.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([currency, rawItems]) => {
      const sorted = [...rawItems].sort((a, b) => b.amountMinor - a.amountMinor);
      const totalMinor = sorted.reduce((sum, entry) => sum + entry.amountMinor, 0);

      const points: SpendingCategoryPoint[] = sorted.map(entry => ({
        category: entry.category,
        currency,
        amountMinor: entry.amountMinor,
        amountMajor: minorToMajorNumber(entry.amountMinor, currency),
        count: entry.count,
        sharePercent: totalMinor > 0 ? Math.round((entry.amountMinor / totalMinor) * 1000) / 10 : 0,
      }));

      return {
        currency,
        totalMinor,
        totalMajor: minorToMajorNumber(totalMinor, currency),
        items: points,
      };
    });
}

/**
 * Groups cashflow months by currency (never summing across currencies),
 * sorts chronologically, converts minor units to major units for Recharts,
 * and computes per-currency totals.
 */
export function transformCashflowByCurrency(months: CashflowMonth[]): CurrencyCashflowGroup[] {
  const byCurrency = new Map<string, CashflowMonth[]>();

  for (const entry of months) {
    const currency = entry.currency || 'EUR';
    const list = byCurrency.get(currency) ?? [];
    list.push(entry);
    byCurrency.set(currency, list);
  }

  return Array.from(byCurrency.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([currency, rawMonths]) => {
      const sorted = [...rawMonths].sort((a, b) => a.month.localeCompare(b.month));

      let totalIncomeMinor = 0;
      let totalExpenseMinor = 0;
      let totalNetMinor = 0;

      const points: CashflowPoint[] = sorted.map(entry => {
        totalIncomeMinor += entry.income_minor;
        totalExpenseMinor += entry.expense_minor;
        totalNetMinor += entry.net_minor;

        return {
          month: entry.month,
          monthLabel: formatShortMonth(entry.month),
          currency,
          incomeMinor: entry.income_minor,
          expenseMinor: entry.expense_minor,
          netMinor: entry.net_minor,
          incomeMajor: minorToMajorNumber(entry.income_minor, currency),
          expenseMajor: minorToMajorNumber(entry.expense_minor, currency),
          netMajor: minorToMajorNumber(entry.net_minor, currency),
        };
      });

      return {
        currency,
        totalIncomeMinor,
        totalExpenseMinor,
        totalNetMinor,
        months: points,
      };
    });
}
