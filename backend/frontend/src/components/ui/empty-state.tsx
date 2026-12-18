import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/cn';

export interface EmptyStateProps extends HTMLAttributes<HTMLDivElement> {
  title: string;
  description?: string;
  icon?: ReactNode;
  action?: ReactNode;
}

/**
 * Centered placeholder for lists or views without data.
 */
export function EmptyState({
  title,
  description,
  icon,
  action,
  className,
  ...props
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-paper-muted/50 px-6 py-12 text-center dark:border-border-dark dark:bg-paper-muted-dark/40',
        className
      )}
      {...props}
    >
      {icon && (
        <div
          className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-sky-light text-sky dark:bg-sky-dark/20 dark:text-sky-dark-mode"
          aria-hidden="true"
        >
          {icon}
        </div>
      )}
      <h3 className="text-base font-semibold text-ink dark:text-ink-dark">{title}</h3>
      {description && (
        <p className="mt-1 max-w-sm text-sm text-ink-muted dark:text-ink-muted-dark">
          {description}
        </p>
      )}
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}
