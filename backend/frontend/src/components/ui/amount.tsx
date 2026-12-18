import type { HTMLAttributes } from 'react';
import { formatMoney } from '../../lib/money';
import { cn } from '../../lib/cn';

export interface AmountProps extends HTMLAttributes<HTMLSpanElement> {
  /** Signed amount in minor units: positive = income, negative = expense. */
  amountMinor: number;
  currency: string;
  locale?: string;
}

type AmountDirection = 'positive' | 'negative' | 'zero';

const directionClasses: Record<AmountDirection, string> = {
  positive: 'text-mint dark:text-mint-dark-mode',
  negative: 'text-coral dark:text-coral-dark-mode',
  zero: 'text-ink-muted dark:text-ink-muted-dark',
};

const directionIcons: Record<AmountDirection, string> = {
  positive: 'M12 19V5M5 12l7-7 7 7',
  negative: 'M12 5v14M19 12l-7 7-7-7',
  zero: 'M5 12h14',
};

/**
 * Displays a signed monetary amount with color, sign and icon so meaning
 * never relies on color alone.
 */
export function Amount({
  amountMinor,
  currency,
  locale = 'es-ES',
  className,
  ...props
}: AmountProps) {
  const direction: AmountDirection =
    amountMinor > 0 ? 'positive' : amountMinor < 0 ? 'negative' : 'zero';
  const sign = direction === 'positive' ? '+' : direction === 'negative' ? '-' : '';
  const formattedAmount = formatMoney(Math.abs(amountMinor), currency, locale);

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 font-medium tabular-nums',
        directionClasses[direction],
        className
      )}
      data-direction={direction}
      {...props}
    >
      <svg
        className="h-4 w-4 shrink-0"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d={directionIcons[direction]}
        />
      </svg>
      <span>
        {sign}
        {formattedAmount}
      </span>
    </span>
  );
}
