import { useQuery } from '@tanstack/react-query';

import { listPointEstimates } from './api';

export const costQueryKeys = {
  estimates: ['costs', 'estimates'] as const,
};

export function usePointEstimates() {
  return useQuery({
    queryKey: costQueryKeys.estimates,
    queryFn: ({ signal }) => listPointEstimates(signal),
    staleTime: 60_000,
  });
}
