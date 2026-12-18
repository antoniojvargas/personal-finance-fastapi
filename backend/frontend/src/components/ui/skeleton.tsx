import type { HTMLAttributes } from 'react';
import { cn } from '../../lib/cn';

export type SkeletonVariant = 'text' | 'circular' | 'rectangular';

export interface SkeletonProps extends HTMLAttributes<HTMLDivElement> {
  variant?: SkeletonVariant;
}

const variantClasses: Record<SkeletonVariant, string> = {
  text: 'h-4 w-full rounded',
  circular: 'h-10 w-10 rounded-full',
  rectangular: 'h-24 w-full rounded-lg',
};

/**
 * Decorative loading placeholder. Purely visual, so it is hidden from assistive technology.
 */
export function Skeleton({ variant = 'text', className, ...props }: SkeletonProps) {
  return (
    <div
      className={cn(
        'animate-pulse bg-border/70 motion-reduce:animate-none dark:bg-border-dark/70',
        variantClasses[variant],
        className
      )}
      {...props}
      aria-hidden="true"
    />
  );
}
