import { apiRequest } from '@/shared/api/client';

export function listPointEstimates(
  signal?: AbortSignal,
): Promise<Record<string, number>> {
  return apiRequest<Record<string, number>>('/costs/estimates', { signal });
}
