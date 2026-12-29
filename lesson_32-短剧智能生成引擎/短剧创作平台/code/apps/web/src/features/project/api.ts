import { apiRequest } from '@/shared/api/client';

import type { Project, ProjectCreate, Scene } from '@/shared/contracts';

export function listProjects(signal?: AbortSignal): Promise<Project[]> {
  return apiRequest<Project[]>('/projects', { signal });
}

export function getProject(
  projectId: string,
  signal?: AbortSignal,
): Promise<Project> {
  return apiRequest<Project>(
    `/projects/${encodeURIComponent(projectId)}`,
    { signal },
  );
}

export function createProject(payload: ProjectCreate): Promise<Project> {
  return apiRequest<Project>('/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listScenes(
  projectId: string,
  signal?: AbortSignal,
): Promise<Scene[]> {
  return apiRequest<Scene[]>(
    `/projects/${encodeURIComponent(projectId)}/scenes`,
    { signal },
  );
}
