import { apiRequest } from '@/shared/api/client';

import type { Script } from '@/shared/contracts';

export function listSceneScripts(
  sceneId: string,
  signal?: AbortSignal,
): Promise<Script[]> {
  return apiRequest<Script[]>(
    `/scenes/${encodeURIComponent(sceneId)}/scripts`,
    { signal },
  );
}
