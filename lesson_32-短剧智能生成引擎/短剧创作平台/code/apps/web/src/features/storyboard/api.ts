import { apiRequest, createIdempotencyKey } from '@/shared/api/client';

import type {
  KeyframeGenerateRequest,
  ReferenceCreateRequest,
  ScriptGenerateRequest,
  ScriptPatchRequest,
  ScriptSplitRequest,
  StoryboardCharacter,
  StoryboardJob,
  StoryboardScene,
  StoryboardScript,
  StoryboardSubshot,
  SubshotCreateRequest,
  SubshotPatchRequest,
  VideoGenerateRequest,
} from './types';
import type { Reference } from '@/shared/contracts';

function generationHeaders(prefix: string, idempotencyKey?: string): HeadersInit {
  return {
    'Idempotency-Key': idempotencyKey ?? createIdempotencyKey(prefix),
  };
}

export function listScenes(
  projectId: string,
  signal?: AbortSignal,
): Promise<StoryboardScene[]> {
  return apiRequest<StoryboardScene[]>(
    `/projects/${encodeURIComponent(projectId)}/scenes`,
    { signal },
  );
}

export function listCharacters(
  projectId: string,
  signal?: AbortSignal,
): Promise<StoryboardCharacter[]> {
  return apiRequest<StoryboardCharacter[]>(
    `/projects/${encodeURIComponent(projectId)}/characters`,
    { signal },
  );
}

export function listSceneScripts(
  sceneId: string,
  signal?: AbortSignal,
): Promise<StoryboardScript[]> {
  return apiRequest<StoryboardScript[]>(
    `/scenes/${encodeURIComponent(sceneId)}/scripts`,
    { signal },
  );
}

export function listScriptSubshots(
  scriptId: string,
  signal?: AbortSignal,
): Promise<StoryboardSubshot[]> {
  return apiRequest<StoryboardSubshot[]>(
    `/scripts/${encodeURIComponent(scriptId)}/subshots`,
    { signal },
  );
}

export function listProjectReferences(
  projectId: string,
  signal?: AbortSignal,
): Promise<{ explicit: Reference[]; effective: Reference[]; items: Reference[] }> {
  return apiRequest(
    `/references?project_id=${encodeURIComponent(projectId)}`,
    { signal },
  );
}

export function generateScripts(
  payload: ScriptGenerateRequest,
  idempotencyKey?: string,
): Promise<StoryboardJob> {
  return apiRequest<StoryboardJob>('/scripts/generate', {
    method: 'POST',
    headers: generationHeaders('script-generate', idempotencyKey),
    body: JSON.stringify(payload),
  });
}

export function patchScript(
  scriptId: string,
  payload: ScriptPatchRequest,
): Promise<StoryboardScript> {
  return apiRequest<StoryboardScript>(
    `/scripts/${encodeURIComponent(scriptId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
  );
}

export function lockScript(
  scriptId: string,
  revision: number,
): Promise<StoryboardScript> {
  return apiRequest<StoryboardScript>(
    `/scripts/${encodeURIComponent(scriptId)}/lock`,
    {
      method: 'POST',
      body: JSON.stringify({ revision }),
    },
  );
}

export function unlockScript(
  scriptId: string,
  revision: number,
): Promise<StoryboardScript> {
  return apiRequest<StoryboardScript>(
    `/scripts/${encodeURIComponent(scriptId)}/unlock`,
    {
      method: 'POST',
      body: JSON.stringify({ revision }),
    },
  );
}

export function splitScript(
  scriptId: string,
  payload: ScriptSplitRequest,
  idempotencyKey?: string,
): Promise<StoryboardJob> {
  return apiRequest<StoryboardJob>(
    `/scripts/${encodeURIComponent(scriptId)}/split`,
    {
      method: 'POST',
      headers: generationHeaders('script-split', idempotencyKey),
      body: JSON.stringify(payload),
    },
  );
}

export function createSubshot(
  scriptId: string,
  payload: SubshotCreateRequest,
): Promise<StoryboardSubshot> {
  return apiRequest<StoryboardSubshot>(
    `/scripts/${encodeURIComponent(scriptId)}/subshots`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export function patchSubshot(
  subshotId: string,
  payload: SubshotPatchRequest,
): Promise<StoryboardSubshot> {
  return apiRequest<StoryboardSubshot>(
    `/subshots/${encodeURIComponent(subshotId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
  );
}

export function generateKeyframe(
  subshotId: string,
  payload: KeyframeGenerateRequest,
  idempotencyKey?: string,
): Promise<StoryboardJob> {
  return apiRequest<StoryboardJob>(
    `/subshots/${encodeURIComponent(subshotId)}/keyframes`,
    {
      method: 'POST',
      headers: generationHeaders('keyframe-generate', idempotencyKey),
      body: JSON.stringify(payload),
    },
  );
}

export function generateVideo(
  scriptId: string,
  payload: VideoGenerateRequest,
  idempotencyKey?: string,
): Promise<StoryboardJob> {
  return apiRequest<StoryboardJob>(
    `/scripts/${encodeURIComponent(scriptId)}/video`,
    {
      method: 'POST',
      headers: generationHeaders('video-generate', idempotencyKey),
      body: JSON.stringify(payload),
    },
  );
}

export function createReference(
  payload: ReferenceCreateRequest,
): Promise<Reference> {
  return apiRequest<Reference>('/references', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export interface ReferenceDeleteResult {
  id: string;
  deleted: boolean;
  promotedKeyframeId: string | null;
  targetRevision: number;
}

export function deleteReference(
  referenceId: string,
  revision: number,
): Promise<ReferenceDeleteResult> {
  return apiRequest<ReferenceDeleteResult>(
    `/references/${encodeURIComponent(referenceId)}`,
    {
      method: 'DELETE',
      body: JSON.stringify({ revision }),
    },
  );
}
