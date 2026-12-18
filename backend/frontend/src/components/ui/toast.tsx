import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/cn';

export type ToastVariant = 'info' | 'success' | 'warning' | 'error';

export interface ToastProps extends HTMLAttributes<HTMLDivElement> {
  variant?: ToastVariant;
  title?: string;
  children?: ReactNode;
  onDismiss?: () => void;
  dismissLabel?: string;
}

const variantClasses: Record<ToastVariant, string> = {
  info: 'border-sky bg-sky-light text-sky-dark dark:border-sky-dark-mode dark:bg-sky-dark/20 dark:text-sky-dark-mode',
  success:
    'border-mint bg-mint-light text-mint-dark dark:border-mint-dark-mode dark:bg-mint-dark/20 dark:text-mint-dark-mode',
  warning:
    'border-amber bg-amber-light text-amber-dark dark:border-amber-dark-mode dark:bg-amber-dark/20 dark:text-amber-dark-mode',
  error:
    'border-coral bg-coral-light text-coral-dark dark:border-coral-dark-mode dark:bg-coral-dark/20 dark:text-coral-dark-mode',
};

const variantIcons: Record<ToastVariant, ReactNode> = {
  info: (
    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor">
      <circle cx="12" cy="12" r="10" strokeWidth={2} />
      <path strokeLinecap="round" strokeWidth={2} d="M12 16v-4M12 8h.01" />
    </svg>
  ),
  success: (
    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor">
      <circle cx="12" cy="12" r="10" strokeWidth={2} />
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 12l3 3 5-6" />
    </svg>
  ),
  warning: (
    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor">
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={2}
        d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
      />
      <path strokeLinecap="round" strokeWidth={2} d="M12 9v4M12 17h.01" />
    </svg>
  ),
  error: (
    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor">
      <circle cx="12" cy="12" r="10" strokeWidth={2} />
      <path strokeLinecap="round" strokeWidth={2} d="M15 9l-6 6M9 9l6 6" />
    </svg>
  ),
};

/**
 * Status notification. Uses role="status" so assistive technologies announce it politely.
 */
export function Toast({
  variant = 'info',
  title,
  children,
  onDismiss,
  dismissLabel = 'Cerrar notificación',
  className,
  ...props
}: ToastProps) {
  return (
    <div
      className={cn(
        'flex w-full items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-sm',
        variantClasses[variant],
        className
      )}
      {...props}
      role="status"
      aria-live="polite"
    >
      <span className="mt-0.5 shrink-0" aria-hidden="true">
        {variantIcons[variant]}
      </span>
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cn(title && 'mt-0.5')}>{children}</div>}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label={dismissLabel}
          className="-mr-1 shrink-0 rounded p-1 transition-colors hover:bg-black/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-current dark:hover:bg-white/10"
        >
          <svg
            className="h-4 w-4"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      )}
    </div>
  );
}
