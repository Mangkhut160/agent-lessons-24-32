import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { JobState } from '@/shared/contracts';
import { cancelJob, listProjectJobs, retryJob } from '@/shared/jobs/api';

export const jobQueryKeys = {
  all: ['jobs'] as const,
  project: (projectId: string) =>
    [...jobQueryKeys.all, 'project', projectId] as const,
};

export function isActiveJob(job: { state: JobState }): boolean {
  return job.state === JobState.queued || job.state === JobState.running;
}

export function useProjectJobs(projectId: string | undefined) {
  return useQuery({
    queryKey: jobQueryKeys.project(projectId ?? ''),
    queryFn: ({ signal }) => listProjectJobs(projectId as string, signal),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const jobs = query.state.data;
      return jobs?.some(isActiveJob) ? 1_000 : false;
    },
  });
}

export function useCancelJob(projectId: string | undefined) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: cancelJob,
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
  });
}

export function useRetryJob(projectId: string | undefined) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: retryJob,
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
  });
}
