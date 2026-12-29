import { apiRequest } from '@/shared/api/client';

import {
  normalizeCharacter,
  normalizeImpact,
} from './types';

import type {
  CharacterImpact,
  CharacterImpactView,
  CharacterJob,
  CharacterPatch,
  CharacterRecord,
  CharacterView,
  CurrentPortraitPayload,
  PortraitGeneratePayload,
  PortraitGenerateResponse,
} from './types';
import type { Asset } from '@/shared/contracts';
import type { components } from '@contracts/types';

function expectCharacter(value: unknown, context: string): CharacterView {
  const character = normalizeCharacter(value);
  if (!character) {
    throw new Error(`${context}返回的数据格式不符合约定`);
  }
  return character;
}

function createIdempotencyKey(characterId: string): string {
  const randomPart =
    typeof globalThis.crypto?.randomUUID === 'function'
      ? globalThis.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `portrait-${characterId}-${randomPart}`;
}

export async function listCharacters(
  projectId: string,
  signal?: AbortSignal,
): Promise<CharacterView[]> {
  const rows = await apiRequest<CharacterRecord[]>(
    `/projects/${encodeURIComponent(projectId)}/characters`,
    { signal },
  );
  return rows.map((row) => expectCharacter(row, '角色列表'));
}

export async function getCharacterPortraitImpact(
  characterId: string,
  signal?: AbortSignal,
): Promise<CharacterImpactView> {
  const impact = await apiRequest<CharacterImpact>(
    `/characters/${encodeURIComponent(characterId)}/portrait-impact`,
    { signal },
  );
  return normalizeImpact(impact);
}

export async function updateCharacter(
  characterId: string,
  payload: CharacterPatch,
): Promise<CharacterView> {
  const row = await apiRequest<CharacterRecord>(
    `/characters/${encodeURIComponent(characterId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
  );
  return expectCharacter(row, '角色保存');
}

export async function generateCharacterPortraits(
  characterId: string,
  payload: PortraitGeneratePayload,
  idempotencyKey?: string,
): Promise<PortraitGenerateResponse> {
  // useFixture 属于 Mock/夹具参数，前端不感知运行模式，因此不传。
  return apiRequest<PortraitGenerateResponse>(
    `/characters/${encodeURIComponent(characterId)}/portraits`,
    {
      method: 'POST',
      headers: {
        'Idempotency-Key':
          idempotencyKey ?? createIdempotencyKey(characterId),
      },
      body: JSON.stringify(payload),
    },
  );
}

export async function selectCharacterPortrait(
  characterId: string,
  payload: CurrentPortraitPayload,
): Promise<CharacterView> {
  const row = await apiRequest<CharacterRecord>(
    `/characters/${encodeURIComponent(characterId)}/current-portrait`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
  return expectCharacter(row, '当前定妆图切换');
}

export function getCharacterJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<CharacterJob> {
  return apiRequest<CharacterJob>(
    `/jobs/${encodeURIComponent(jobId)}`,
    { signal },
  );
}

export function cancelCharacterJob(jobId: string): Promise<CharacterJob> {
  return apiRequest<CharacterJob>(
    `/jobs/${encodeURIComponent(jobId)}`,
    { method: 'DELETE' },
  );
}

export function uploadCharacterPortrait(
  projectId: string,
  characterId: string,
  file: File,
): Promise<Asset> {
  const form = new FormData();
  form.set('projectId', projectId);
  form.set('characterId', characterId);
  form.set('file', file);
  return apiRequest<Asset>('/assets/upload', {
    method: 'POST',
    body: form,
  });
}

export function createCharacterVariant(
  characterId: string,
  payload: {
    name: string;
    description: string;
    currentVersionId?: string | null;
    revision?: number;
  },
): Promise<components['schemas']['CharacterVariantOut']> {
  return apiRequest<components['schemas']['CharacterVariantOut']>(
    `/characters/${encodeURIComponent(characterId)}/variants`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}
