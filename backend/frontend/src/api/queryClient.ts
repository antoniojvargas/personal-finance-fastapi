import { QueryClient } from '@tanstack/react-query';

/**
 * Creates a QueryClient with optimized defaults for this application.
 * - Retry: Does not retry on 4xx errors (client errors)
 * - staleTime: 30 seconds (data considered fresh for 30s)
 * - gcTime: 5 minutes (cache garbage collection)
 * - refetchOnWindowFocus: false (avoid aggressive refetching)
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // Don't retry on 4xx errors (client errors - not transient)
        retry: (failureCount, error) => {
          if (error instanceof Response) {
            return error.status >= 500 && failureCount < 3;
          }
          // For ApiError from our client
          if (typeof error === 'object' && error !== null && 'status' in error) {
            const status = (error as { status: number }).status;
            return status >= 500 && failureCount < 3;
          }
          // Retry up to 3 times for network/unknown errors
          return failureCount < 3;
        },
        // Data is fresh for 30 seconds
        staleTime: 30_000,
        // Cache garbage collection after 5 minutes of inactivity
        gcTime: 5 * 60 * 1000,
        // Don't refetch on window focus (too aggressive for finance app)
        refetchOnWindowFocus: false,
        // Don't refetch on reconnect (user can manually refresh)
        refetchOnReconnect: false,
        // Throw on error for error boundaries (if using)
        throwOnError: false,
      },
      mutations: {
        // Don't retry mutations by default
        retry: false,
        // Throw on error for error boundaries
        throwOnError: false,
      },
    },
  });
}

/**
 * Singleton QueryClient instance for the application.
 * Use this instance throughout the app.
 */
export const queryClient = createQueryClient();
