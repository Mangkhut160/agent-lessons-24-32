import {
  CharacterStatus,
  CurrentPortraitRequestReplacementMode,
  JobState,
} from '@contracts/types';
import type { components } from '@contracts/types';

export {
  CharacterStatus,
  CurrentPortraitRequestReplacementMode,
  JobState,
};

export type CharacterRecord = components['schemas']['CharacterOut'];
export type CharacterPortraitVersion = components['schemas']['AssetVersionOut'];
export type CharacterAppearance =
  components['schemas']['CharacterAppearanceOut'];
export type CharacterVariant = components['schemas']['CharacterVariantOut'];
export type CharacterImpact = components['schemas']['PortraitImpactOut'];
export type CharacterJob = components['schemas']['JobOut'];
export type CharacterPatch = components['schemas']['CharacterPatch'];
export type CurrentPortraitPayload =
  components['schemas']['CurrentPortraitRequest'];

export interface CharacterView
  extends Omit<
    CharacterRecord,
    | 'portraitVersions'
    | 'appearances'
    | 'variants'
    | 'portraitAssetId'
    | 'thumbnailVersionId'
    | 'thumbnailUrl'
  > {
  portraitAssetId: string | null;
  thumbnailVersionId: string | null;
  thumbnailUrl: string | null;
  portraitVersions: CharacterPortraitVersion[];
  appearances: CharacterAppearance[];
  variants: CharacterVariant[];
}

export interface AffectedSubshot {
  subshotId: string;
  scriptId: string;
  sceneId: string;
  number: number;
  start: number;
  end: number;
}

export interface AffectedScript {
  scriptId: string;
  sceneId: string;
  number: number;
  hasVideo: boolean;
  currentVideoVersionId: string | null;
}

export interface CharacterImpactView {
  characterId: string;
  subshotCount: number;
  videoScriptCount: number;
  affectedSubshots: AffectedSubshot[];
  affectedScripts: AffectedScript[];
}

export interface PortraitRun {
  jobId: string;
  candidateCount: number | null;
}

export interface PortraitGeneratePayload {
  revision: number;
  prompt?: string | null;
}

export interface PortraitGenerateResponse extends CharacterJob {
  candidateCount?: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function stringOrNull(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function compactMap<T>(
  value: unknown,
  parse: (item: unknown) => T | null,
): T[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const items: T[] = [];
  for (const item of value) {
    const parsed = parse(item);
    if (parsed !== null) {
      items.push(parsed);
    }
  }
  return items;
}

function parsePortraitVersion(
  value: unknown,
): CharacterPortraitVersion | null {
  if (!isRecord(value)) {
    return null;
  }
  const id = stringOrNull(value.id);
  const assetId = stringOrNull(value.assetId);
  const versionNo = numberOrNull(value.versionNo);
  const storageKey = stringOrNull(value.storageKey);
  const revision = numberOrNull(value.revision);
  const createdAt = stringOrNull(value.createdAt);
  const updatedAt = stringOrNull(value.updatedAt);
  if (
    id === null ||
    assetId === null ||
    versionNo === null ||
    storageKey === null ||
    revision === null ||
    createdAt === null ||
    updatedAt === null
  ) {
    return null;
  }

  return {
    id,
    assetId,
    versionNo,
    storageKey,
    thumbnailKey: stringOrNull(value.thumbnailKey),
    mimeType: stringOrNull(value.mimeType),
    width: numberOrNull(value.width),
    height: numberOrNull(value.height),
    duration: numberOrNull(value.duration),
    sizeBytes: numberOrNull(value.sizeBytes),
    checksum: stringOrNull(value.checksum),
    providerMetadata: isRecord(value.providerMetadata)
      ? value.providerMetadata
      : {},
    generationRecordId: stringOrNull(value.generationRecordId),
    revision,
    createdAt,
    updatedAt,
  };
}

function parseAppearance(value: unknown): CharacterAppearance | null {
  if (!isRecord(value)) {
    return null;
  }
  const sceneId = stringOrNull(value.sceneId);
  const sceneNumber = numberOrNull(value.sceneNumber);
  const sceneTitle = stringOrNull(value.sceneTitle);
  const subshotCount = numberOrNull(value.subshotCount);
  if (
    sceneId === null ||
    sceneNumber === null ||
    sceneTitle === null ||
    subshotCount === null
  ) {
    return null;
  }
  return { sceneId, sceneNumber, sceneTitle, subshotCount };
}

function parseVariant(value: unknown): CharacterVariant | null {
  if (!isRecord(value)) {
    return null;
  }
  const id = stringOrNull(value.id);
  const characterId = stringOrNull(value.characterId);
  const name = stringOrNull(value.name);
  const description = stringOrNull(value.description);
  const sortOrder = numberOrNull(value.sortOrder);
  const revision = numberOrNull(value.revision);
  const createdAt = stringOrNull(value.createdAt);
  const updatedAt = stringOrNull(value.updatedAt);
  if (
    id === null ||
    characterId === null ||
    name === null ||
    description === null ||
    sortOrder === null ||
    revision === null ||
    createdAt === null ||
    updatedAt === null
  ) {
    return null;
  }
  return {
    id,
    characterId,
    name,
    description,
    sortOrder,
    currentVersionId: stringOrNull(value.currentVersionId),
    revision,
    createdAt,
    updatedAt,
  };
}

function parseAffectedSubshot(value: unknown): AffectedSubshot | null {
  if (!isRecord(value)) {
    return null;
  }
  const subshotId = stringOrNull(value.subshotId);
  const scriptId = stringOrNull(value.scriptId);
  const sceneId = stringOrNull(value.sceneId);
  const number = numberOrNull(value.number);
  const start = numberOrNull(value.start);
  const end = numberOrNull(value.end);
  if (
    subshotId === null ||
    scriptId === null ||
    sceneId === null ||
    number === null ||
    start === null ||
    end === null
  ) {
    return null;
  }
  return { subshotId, scriptId, sceneId, number, start, end };
}

function parseAffectedScript(value: unknown): AffectedScript | null {
  if (!isRecord(value)) {
    return null;
  }
  const scriptId = stringOrNull(value.scriptId);
  const sceneId = stringOrNull(value.sceneId);
  const number = numberOrNull(value.number);
  if (scriptId === null || sceneId === null || number === null) {
    return null;
  }
  return {
    scriptId,
    sceneId,
    number,
    hasVideo: value.hasVideo === true,
    currentVideoVersionId: stringOrNull(value.currentVideoVersionId),
  };
}

/** OpenAPI 对 portraitVersions 只能生成通用对象，这里按后端 AssetVersionOut 归一化。 */
export function normalizeCharacter(value: unknown): CharacterView | null {
  if (!isRecord(value)) {
    return null;
  }
  const id = stringOrNull(value.id);
  const projectId = stringOrNull(value.projectId);
  const name = stringOrNull(value.name);
  const description = stringOrNull(value.description);
  const revision = numberOrNull(value.revision);
  const createdAt = stringOrNull(value.createdAt);
  const updatedAt = stringOrNull(value.updatedAt);
  const status =
    value.status === CharacterStatus.active ||
    value.status === CharacterStatus.disabled
      ? value.status
      : null;
  if (
    id === null ||
    projectId === null ||
    name === null ||
    description === null ||
    revision === null ||
    createdAt === null ||
    updatedAt === null ||
    status === null
  ) {
    return null;
  }

  return {
    id,
    projectId,
    name,
    aliases: compactMap(value.aliases, (item) =>
      typeof item === 'string' ? item : null,
    ),
    description,
    appearanceOrder: numberOrNull(value.appearanceOrder) ?? 0,
    status,
    currentVersionId: stringOrNull(value.currentVersionId),
    revision,
    sceneCount: numberOrNull(value.sceneCount) ?? 0,
    subshotCount: numberOrNull(value.subshotCount) ?? 0,
    videoCount: numberOrNull(value.videoCount) ?? 0,
    portraitAssetId: stringOrNull(value.portraitAssetId),
    thumbnailVersionId: stringOrNull(value.thumbnailVersionId),
    thumbnailUrl: stringOrNull(value.thumbnailUrl),
    portraitVersions: compactMap(
      value.portraitVersions,
      parsePortraitVersion,
    ),
    variants: compactMap(value.variants, parseVariant),
    appearances: compactMap(value.appearances, parseAppearance),
    createdAt,
    updatedAt,
  };
}

export function normalizeImpact(value: unknown): CharacterImpactView {
  if (!isRecord(value)) {
    return {
      characterId: '',
      subshotCount: 0,
      videoScriptCount: 0,
      affectedSubshots: [],
      affectedScripts: [],
    };
  }
  return {
    characterId: stringOrNull(value.characterId) ?? '',
    subshotCount: numberOrNull(value.subshotCount) ?? 0,
    videoScriptCount: numberOrNull(value.videoScriptCount) ?? 0,
    affectedSubshots: compactMap(
      value.affectedSubshots,
      parseAffectedSubshot,
    ),
    affectedScripts: compactMap(value.affectedScripts, parseAffectedScript),
  };
}

export function isActiveJobState(state: JobState | undefined): boolean {
  return state === JobState.queued || state === JobState.running;
}

export function assetVersionUrl(
  versionId: string,
  kind: 'content' | 'thumbnail',
): string {
  return `/api/asset-versions/${encodeURIComponent(versionId)}/${kind}`;
}

export function characterThumbnailUrl(
  character: Pick<CharacterView, 'thumbnailVersionId' | 'thumbnailUrl'>,
): string | null {
  if (character.thumbnailVersionId) {
    return assetVersionUrl(character.thumbnailVersionId, 'thumbnail');
  }
  if (!character.thumbnailUrl) {
    return null;
  }
  return character.thumbnailUrl.startsWith('/api/')
    ? character.thumbnailUrl
    : `/api${character.thumbnailUrl}`;
}
