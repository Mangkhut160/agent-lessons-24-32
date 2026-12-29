import { apiRequest } from '@/shared/api/client';

import type {
  Reference,
  ReferenceCreate,
  Script,
  Subshot,
} from '@/shared/contracts';

export interface ProjectReferenceList {
  explicit: Reference[];
  effective: Reference[];
  items: Reference[];
}

export function listSceneScripts(
  sceneId: string,
  signal?: AbortSignal,
): Promise<Script[]> {
  return apiRequest<Script[]>(
    `/scenes/${encodeURIComponent(sceneId)}/scripts`,
    { signal },
  );
}

export function listScriptSubshots(
  scriptId: string,
  signal?: AbortSignal,
): Promise<Subshot[]> {
  return apiRequest<Subshot[]>(
    `/scripts/${encodeURIComponent(scriptId)}/subshots`,
    { signal },
  );
}

export function listProjectReferences(
  projectId: string,
  signal?: AbortSignal,
): Promise<ProjectReferenceList> {
  return apiRequest<ProjectReferenceList>(
    `/references?project_id=${encodeURIComponent(projectId)}`,
    { signal },
  );
}

export function createCanvasReference(
  payload: ReferenceCreate,
): Promise<Reference> {
  return apiRequest<Reference>('/references', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
