import {
  useId,
  useState,
  type ChangeEvent,
  type ComponentPropsWithRef,
  type FocusEvent,
  type ReactNode,
} from 'react';
import { getDecimals } from '../../lib/money';
import { cn } from '../../lib/cn';

export interface MoneyInputProps extends Omit<
  ComponentPropsWithRef<'input'>,
  'type' | 'value' | 'defaultValue' | 'onChange'
> {
  /** Amount in minor units (e.g., cents for EUR), or null when empty. */
  valueMinor: number | null;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onChangeMinor: (valueMinor: number | null) => void;
  /** ISO 4217 currency code shown next to the input. */
  currency: string;
  /** BCP 47 locale that determines the decimal separator (default: es-ES). */
  locale?: string;
  label?: ReactNode;
  error?: ReactNode;
  hint?: ReactNode;
  allowNegative?: boolean;
}

interface LocaleSeparators {
  decimal: string;
  group: string;
  minus: string;
}

function getLocaleSeparators(locale: string): LocaleSeparators {
  const parts = new Intl.NumberFormat(locale).formatToParts(-12345.6);
  return {
    decimal: parts.find(part => part.type === 'decimal')?.value ?? '.',
    group: parts.find(part => part.type === 'group')?.value ?? ',',
    minus: parts.find(part => part.type === 'minusSign')?.value ?? '-',
  };
}

function splitMinorUnits(
  valueMinor: number,
  decimals: number
): { negative: boolean; integerDigits: string; fractionDigits: string } {
  const safeValue = Number.isFinite(valueMinor) ? Math.trunc(valueMinor) : 0;
  const negative = safeValue < 0;
  const digits = String(Math.abs(safeValue)).padStart(decimals + 1, '0');
  const integerDigits = digits.slice(0, digits.length - decimals);
  const fractionDigits = decimals > 0 ? digits.slice(digits.length - decimals) : '';
  return { negative, integerDigits, fractionDigits };
}

function formatMinorAmount(
  valueMinor: number | null,
  currency: string,
  locale: string,
  options: { grouped: boolean }
): string {
  if (valueMinor === null) return '';

  const decimals = getDecimals(currency);
  const separators = getLocaleSeparators(locale);
  const { negative, integerDigits, fractionDigits } = splitMinorUnits(valueMinor, decimals);
  const integerPart = options.grouped
    ? new Intl.NumberFormat(locale, { useGrouping: true }).format(BigInt(integerDigits))
    : integerDigits;
  const sign = negative ? separators.minus : '';

  if (decimals === 0) return `${sign}${integerPart}`;
  return `${sign}${integerPart}${separators.decimal}${fractionDigits}`;
}

function sanitizeAmountInput(
  raw: string,
  decimals: number,
  separators: LocaleSeparators,
  allowNegative: boolean
): string {
  const withoutGroups = separators.group ? raw.split(separators.group).join('') : raw;
  const compact = withoutGroups.replace(/\s/g, '');
  let result = '';
  let hasDecimal = false;

  for (const char of compact) {
    if (char >= '0' && char <= '9') {
      if (hasDecimal) {
        if (decimals === 0) continue;
        const decimalIndex = result.indexOf(separators.decimal);
        const fractionLength = result.length - decimalIndex - separators.decimal.length;
        if (fractionLength >= decimals) continue;
      }
      result += char;
    } else if (char === separators.decimal && !hasDecimal) {
      hasDecimal = true;
      if (decimals > 0) result += char;
    } else if ((char === '-' || char === '−') && allowNegative && result.length === 0) {
      result += '-';
    }
  }

  return result;
}

function parseSanitizedAmount(
  text: string,
  decimals: number,
  decimalSeparator: string
): number | null {
  if (text === '' || text === '-') return null;

  const negative = text.startsWith('-');
  const unsigned = negative ? text.slice(1) : text;
  if (!unsigned) return null;

  const decimalIndex = unsigned.indexOf(decimalSeparator);
  const integerText = decimalIndex === -1 ? unsigned : unsigned.slice(0, decimalIndex);
  const fractionText =
    decimalIndex === -1 ? '' : unsigned.slice(decimalIndex + decimalSeparator.length);
  if (!integerText && !fractionText) return null;

  const integerDigits = integerText || '0';
  const paddedFraction = fractionText.padEnd(decimals, '0').slice(0, decimals);
  const digits = `${integerDigits}${paddedFraction}`.replace(/^0+(?=\d)/, '');
  const magnitudeBig = BigInt(digits);
  if (magnitudeBig > BigInt(Number.MAX_SAFE_INTEGER)) return null;

  const magnitude = Number(magnitudeBig);
  if (magnitude === 0) return 0;
  return negative ? -magnitude : magnitude;
}

function getCurrencySymbol(currency: string, locale: string): string {
  try {
    const parts = new Intl.NumberFormat(locale, {
      style: 'currency',
      currency,
    }).formatToParts(0);
    return parts.find(part => part.type === 'currency')?.value ?? currency.toUpperCase();
  } catch {
    return currency.toUpperCase();
  }
}

/**
 * Controlled money input backed by integer minor units.
 * Accepts the locale's decimal separator, limits fractional digits to the
 * currency's decimals and keeps the raw editing draft so intermediate values
 * such as "12," are never rounded or rewritten while typing.
 */
export function MoneyInput({
  ref,
  valueMinor,
  onChangeMinor,
  currency,
  locale = 'es-ES',
  label,
  error,
  hint,
  allowNegative = true,
  id,
  className,
  disabled,
  readOnly,
  inputMode = 'decimal',
  onFocus,
  onBlur,
  'aria-describedby': ariaDescribedBy,
  'aria-invalid': ariaInvalid,
  ...props
}: MoneyInputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const errorId = `${inputId}-error`;
  const hintId = `${inputId}-hint`;
  const decimals = getDecimals(currency);
  const separators = getLocaleSeparators(locale);
  const currencySymbol = getCurrencySymbol(currency, locale);

  const [isFocused, setIsFocused] = useState(false);
  const [draft, setDraft] = useState('');

  const displayValue = isFocused
    ? draft
    : formatMinorAmount(valueMinor, currency, locale, { grouped: true });

  const showHint = Boolean(hint && !error);
  const describedByIds = [
    ariaDescribedBy,
    showHint ? hintId : undefined,
    error ? errorId : undefined,
  ]
    .filter(Boolean)
    .join(' ');
  const isInvalid = Boolean(error) || ariaInvalid === true || ariaInvalid === 'true';

  function handleFocus(event: FocusEvent<HTMLInputElement>) {
    setIsFocused(true);
    setDraft(formatMinorAmount(valueMinor, currency, locale, { grouped: false }));
    onFocus?.(event);
  }

  function handleBlur(event: FocusEvent<HTMLInputElement>) {
    setIsFocused(false);
    onBlur?.(event);
  }

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const sanitized = sanitizeAmountInput(event.target.value, decimals, separators, allowNegative);
    setDraft(sanitized);
    onChangeMinor(parseSanitizedAmount(sanitized, decimals, separators.decimal));
  }

  return (
    <div className={cn('w-full', className)}>
      {label && (
        <label
          htmlFor={inputId}
          className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
        >
          {label}
        </label>
      )}
      <div
        className={cn(
          'flex items-center gap-2 rounded-lg border bg-paper px-4 py-3 transition-colors focus-within:ring-2 dark:bg-paper-dark',
          isInvalid
            ? 'border-coral focus-within:ring-coral dark:border-coral-dark-mode'
            : 'border-border focus-within:border-transparent focus-within:ring-sky dark:border-border-dark',
          disabled && 'cursor-not-allowed opacity-50'
        )}
      >
        <input
          ref={ref}
          id={inputId}
          type="text"
          inputMode={inputMode}
          value={displayValue}
          disabled={disabled}
          readOnly={readOnly}
          aria-invalid={isInvalid ? true : undefined}
          aria-describedby={describedByIds || undefined}
          onFocus={handleFocus}
          onBlur={handleBlur}
          onChange={handleChange}
          className="w-full min-w-0 bg-transparent p-0 text-right text-ink placeholder-ink-muted focus:outline-none disabled:cursor-not-allowed dark:text-ink-dark dark:placeholder-ink-muted-dark"
          {...props}
        />
        <span className="shrink-0 text-sm font-medium text-ink-muted dark:text-ink-muted-dark">
          {currencySymbol}
        </span>
      </div>
      {showHint && (
        <p id={hintId} className="mt-1 text-xs text-ink-muted dark:text-ink-muted-dark">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="mt-1 text-sm text-coral dark:text-coral-dark-mode">
          {error}
        </p>
      )}
    </div>
  );
}
