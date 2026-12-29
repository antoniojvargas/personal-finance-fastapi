import { queryOptions, useQuery } from '@tanstack/react-query';
import { api } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';

export type MeResponse = components['schemas']['MeResponse'];

/**
 * Shared query options for the current user profile.
 * Used by useMe() and by route loaders so they read/prime the same cache entry.
 */
export const meQueryOptions = queryOptions({
  queryKey: queryKeys.auth.me(),
  queryFn: () => api.get<MeResponse>('/api/auth/me'),
});

/**
 * Returns the authenticated user profile via TanStack Query.
 */
export function useMe() {
  return useQuery(meQueryOptions);
}
