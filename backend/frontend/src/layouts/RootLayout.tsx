import { Outlet, useLoaderData } from 'react-router';
import { QueryClientProvider } from '@tanstack/react-query';
import { queryClient } from '../api/queryClient';

/**
 * Root Layout - The top-level layout that wraps the entire application.
 * Provides:
 * - QueryClientProvider for TanStack Query
 * - Global styles
 * - Outlet for nested routes
 */
export default function RootLayout() {
  return (
    <QueryClientProvider client={queryClient}>
      <div className="min-h-screen bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark transition-colors duration-200">
        <Outlet />
      </div>
    </QueryClientProvider>
  );
}