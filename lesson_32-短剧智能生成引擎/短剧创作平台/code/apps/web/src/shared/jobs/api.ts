import { apiRequest } from '@/shared/api/client';

import type { Job } from '@/shared/contracts';

export function listProjectJobs(
  projectId: string,
  signal?: AbortSignal,
): Promise<Job[]> {
  return apiRequest<Job[]>(
    `/projects/${encodeURIComponent(projectId)}/jobs`,
    { signal },
  );
}

export function cancelJob(jobId: string): Promise<Job> {
  return apiRequest<Job>(`/jobs/${encodeURIComponent(jobId)}`, {
    method: 'DELETE',
  });
}

export function retryJob(jobId: string): Promise<Job> {
  return apiRequest<Job>(`/jobs/${encodeURIComponent(jobId)}/retry`, {
    method: 'POST',
  });
}
