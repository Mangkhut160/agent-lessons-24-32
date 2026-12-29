import { apiRequest } from '@/shared/api/client';

import type {
  Job,
  JobState,
  Project,
  Scene,
  SceneCreate,
  ScenePatch,
} from '@/shared/contracts';

export interface SceneGenerateInput {
  projectId: string;
  text: string;
  revision: number;
  replaceExisting: boolean;
}

export interface SceneActionData {
  scene?: Scene;
  jobId?: string;
  job?: Job;
  state?: JobState;
  estimatedPoints?: number;
  [key: string]: unknown;
}

export interface SceneRegenerateImpact {
  scriptCount: number;
  subshotCount: number;
  keyframeCount: number;
  videoCount: number;
}

export interface SceneRegenerateData {
  sceneId?: string;
  requiresConfirmation?: boolean;
  confirmed?: boolean;
  impact?: SceneRegenerateImpact;
  scriptCount?: number;
  subshotCount?: number;
  keyframeCount?: number;
  videoCount?: number;
  jobId?: string;
  job?: Job;
  state?: JobState;
  estimatedPoints?: number;
}

export interface SceneDeleteResult {
  id: string;
  deleted: boolean;
}

export interface SceneReorderPayload {
  revision: number;
  sceneIds: string[];
}

export interface SceneRegeneratePayload {
  revision: number;
  confirm: boolean;
  reason?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function isSceneRecord(value: unknown): value is Scene {
  if (!isRecord(value)) {
    return false;
  }
  return (
    typeof value.id === 'string' &&
    typeof value.projectId === 'string' &&
    typeof value.number === 'number' &&
    typeof value.sortOrder === 'number' &&
    typeof value.title === 'string' &&
    (typeof value.location === 'string' || value.location === null) &&
    Array.isArray(value.characters) &&
    value.characters.every((item) => typeof item === 'string') &&
    typeof value.conflict === 'string' &&
    typeof value.summary === 'string' &&
    typeof value.confirmed === 'boolean' &&
    typeof value.revision === 'number' &&
    typeof value.createdAt === 'string' &&
    typeof value.updatedAt === 'string'
  );
}

export function extractScene(value: unknown): Scene | null {
  if (isSceneRecord(value)) {
    return value;
  }
  if (isRecord(value) && isSceneRecord(value.scene)) {
    return value.scene;
  }
  return null;
}

export function extractJobId(value: unknown): string | null {
  if (!isRecord(value)) {
    return null;
  }
  if (typeof value.jobId === 'string' && value.jobId) {
    return value.jobId;
  }
  if (isRecord(value.job)) {
    if (typeof value.job.jobId === 'string' && value.job.jobId) {
      return value.job.jobId;
    }
    if (typeof value.job.id === 'string' && value.job.id) {
      return value.job.id;
    }
  }
  return null;
}

export function getJobIdentifier(job: Job): string {
  return job.jobId || job.id;
}

export function getErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error) {
    const message = error.message.trim();
    if (message) {
      return message;
    }
  }
  return fallback;
}

function idempotentRequest(
  idempotencyKey: string,
  method: 'POST' | 'DELETE',
  body?: unknown,
): RequestInit {
  const headers = new Headers();
  headers.set('Idempotency-Key', idempotencyKey);
  return {
    method,
    headers,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  };
}

export function updateProjectOriginalText(
  projectId: string,
  revision: number,
  originalText: string,
): Promise<Project> {
  return apiRequest<Project>(
    `/projects/${encodeURIComponent(projectId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify({ revision, originalText }),
    },
  );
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

export function createScene(
  projectId: string,
  payload: SceneCreate,
): Promise<Scene> {
  return apiRequest<Scene>(
    `/projects/${encodeURIComponent(projectId)}/scenes`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export function updateScene(
  sceneId: string,
  payload: ScenePatch,
): Promise<Scene> {
  return apiRequest<Scene>(`/scenes/${encodeURIComponent(sceneId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function deleteScene(
  sceneId: string,
  revision: number,
): Promise<SceneDeleteResult> {
  return apiRequest<SceneDeleteResult>(
    `/scenes/${encodeURIComponent(sceneId)}?revision=${revision}`,
    { method: 'DELETE' },
  );
}

export function reorderScenes(
  projectId: string,
  payload: SceneReorderPayload,
): Promise<Scene[]> {
  return apiRequest<Scene[]>(
    `/projects/${encodeURIComponent(projectId)}/scenes/reorder`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export function generateScenes(
  input: SceneGenerateInput,
  idempotencyKey: string,
): Promise<Job> {
  return apiRequest<Job>(
    '/scenes/generate',
    idempotentRequest(idempotencyKey, 'POST', input),
  );
}

export function regenerateScene(
  sceneId: string,
  payload: SceneRegeneratePayload,
  idempotencyKey: string,
): Promise<SceneRegenerateData> {
  return apiRequest<SceneRegenerateData>(
    `/scenes/${encodeURIComponent(sceneId)}/regenerate`,
    idempotentRequest(idempotencyKey, 'POST', payload),
  );
}

export function confirmScene(
  sceneId: string,
  revision: number,
  idempotencyKey: string,
): Promise<SceneActionData> {
  return apiRequest<SceneActionData>(
    `/scenes/${encodeURIComponent(sceneId)}/confirm?revision=${revision}`,
    idempotentRequest(idempotencyKey, 'POST'),
  );
}

export function unlockScene(
  sceneId: string,
  revision: number,
): Promise<SceneActionData> {
  return apiRequest<SceneActionData>(
    `/scenes/${encodeURIComponent(sceneId)}/unlock?revision=${revision}`,
    { method: 'POST' },
  );
}

export function generateScripts(
  sceneId: string,
  revision: number,
  idempotencyKey: string,
): Promise<Job> {
  return apiRequest<Job>(
    '/scripts/generate',
    idempotentRequest(idempotencyKey, 'POST', { sceneId, revision }),
  );
}

export function getJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<Job> {
  return apiRequest<Job>(
    `/jobs/${encodeURIComponent(jobId)}`,
    { signal },
  );
}
