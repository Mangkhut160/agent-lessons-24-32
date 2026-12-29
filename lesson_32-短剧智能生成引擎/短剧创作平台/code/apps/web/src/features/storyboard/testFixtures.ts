import {
  AssetKind,
  CharacterStatus,
  DialogueType,
  JobState,
  ReferenceModality,
  ReferenceRole,
  ReferenceTargetType,
} from '@/shared/contracts';

import type {
  Asset,
  Character,
  Job,
  Reference,
  Scene,
  Script,
  Subshot,
} from '@/shared/contracts';

const NOW = '2026-12-22T08:00:00Z';

export function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export function envelope(data: unknown, message = 'ok', requestId = 'req-test') {
  return { data, message, requestId };
}

export function makeScene(overrides: Partial<Scene> = {}): Scene {
  return {
    id: 'scene-1',
    projectId: 'project-1',
    number: 2,
    sortOrder: 0,
    title: '地下城入口',
    location: '地下城',
    characters: ['加代子'],
    conflict: '入口即将关闭',
    summary: '人群涌向铁门',
    confirmed: true,
    revision: 2,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

export function makeCharacter(overrides: Partial<Character> = {}): Character {
  return {
    id: 'character-1',
    projectId: 'project-1',
    name: '加代子',
    aliases: ['山彬加代子'],
    description: '年轻女性幸存者',
    status: CharacterStatus.active,
    appearanceOrder: 0,
    currentVersionId: 'av-portrait-1',
    revision: 1,
    sceneCount: 1,
    subshotCount: 1,
    videoCount: 0,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

export function makeScript(overrides: Partial<Script> = {}): Script {
  return {
    id: 'script-1',
    sceneId: 'scene-1',
    number: 1,
    sortOrder: 0,
    content: '警报响起，我和加代子走向铁门。',
    style: '写实',
    lighting: null,
    colorTone: null,
    soundEffect: null,
    negativePrompt: null,
    targetDuration: 30,
    totalDuration: 10,
    characterIds: ['character-1'],
    locked: false,
    lockedAt: null,
    currentVideoVersionId: null,
    revision: 2,
    subshotCount: 1,
    warnings: [],
    timelineIssues: [],
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

export function makeSubshot(overrides: Partial<Subshot> = {}): Subshot {
  return {
    id: 'subshot-1',
    scriptId: 'script-1',
    number: 1,
    sortOrder: 0,
    start: 0,
    end: 5,
    duration: 5,
    description: '加代子从通道口走出',
    dialogueType: DialogueType.none,
    dialogue: '',
    characterIds: null,
    shotSize: '近景',
    cameraAngle: '平视',
    cameraMove: '固定',
    shotType: '单人',
    imagePrompt: '地下城入口，加代子回头',
    revision: 2,
    warnings: [],
    timelineIssues: [],
    firstFrameId: null,
    firstFrameVersionId: null,
    scriptRevision: 2,
    scriptTotalDuration: 10,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

export function makeJob(overrides: Partial<Job> = {}): Job {
  const id = overrides.id ?? 'job-1';
  return {
    id,
    jobId: id,
    projectId: 'project-1',
    jobType: 'video.generate',
    state: JobState.queued,
    progress: 0,
    estimatedPoints: 3,
    releasedPoints: 0,
    attempt: 0,
    maxAttempts: 2,
    cancelRequested: false,
    errorCode: null,
    errorMessage: null,
    result: {},
    warnings: [],
    impact: null,
    voidedSubshotCount: null,
    createdAt: NOW,
    updatedAt: NOW,
    startedAt: null,
    finishedAt: null,
    ...overrides,
  };
}

export function makeReference(overrides: Partial<Reference> = {}): Reference {
  return {
    id: 'ref-1',
    targetType: ReferenceTargetType.subshot,
    targetId: 'subshot-1',
    assetId: 'asset-1',
    assetVersionId: 'av-frame-1',
    characterId: null,
    role: ReferenceRole.keyframe,
    modality: ReferenceModality.image,
    refNo: 1,
    alias: '@图1',
    isFirst: true,
    revision: 1,
    source: 'explicit',
    inheritedFrom: null,
    targetRevision: 3,
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}

export function makeAsset(overrides: Partial<Asset> = {}): Asset {
  return {
    id: 'asset-1',
    projectId: 'project-1',
    kind: AssetKind.image,
    source: 'fixture',
    originalName: '入口关键帧.png',
    description: '地下城入口关键帧',
    tags: ['demo', 'keyframe'],
    revision: 1,
    group: 'keyframe',
    referenceCount: 0,
    versionCount: 1,
    currentVersionId: 'av-frame-1',
    thumbnailVersionId: 'av-frame-1',
    thumbnailUrl: '/asset-versions/av-frame-1/thumbnail',
    versions: [],
    references: [],
    createdAt: NOW,
    updatedAt: NOW,
    ...overrides,
  };
}
