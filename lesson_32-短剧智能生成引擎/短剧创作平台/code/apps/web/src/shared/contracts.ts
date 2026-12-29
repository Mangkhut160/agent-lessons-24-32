import type { components } from '@contracts/types';

// 业务代码只引用这里的契约别名，避免在页面里重复展开 OpenAPI 生成类型。
export type Project = components['schemas']['ProjectOut'];
export type ProjectCreate = components['schemas']['ProjectCreate'];
export type ProjectUpdate = components['schemas']['ProjectUpdate'];
export type Scene = components['schemas']['SceneOut'];
export type SceneCreate = components['schemas']['SceneCreate'];
export type ScenePatch = components['schemas']['ScenePatch'];
export type Script = components['schemas']['ScriptOut'];
export type ScriptCreate = components['schemas']['ScriptCreate'];
export type ScriptPatch = components['schemas']['ScriptPatch'];
export type Subshot = components['schemas']['SubshotOut'];
export type SubshotCreate = components['schemas']['SubshotCreate'];
export type SubshotPatch = components['schemas']['SubshotPatch'];
export type Character = components['schemas']['CharacterOut'];
export type CharacterPatch = components['schemas']['CharacterPatch'];
export type PortraitImpact = components['schemas']['PortraitImpactOut'];
export type Reference = components['schemas']['ReferenceOut'];
export type ReferenceCreate = components['schemas']['ReferenceCreate'];
export type Asset = components['schemas']['AssetOut'];
export type AssetVersion = components['schemas']['AssetVersionOut'];
export type GenerationRecord = components['schemas']['GenerationRecordOut'];
export type Job = components['schemas']['JobOut'];
export type ErrorBody = components['schemas']['ErrorBody'];

export {
  AspectRatio,
  AssetKind,
  CharacterStatus,
  DialogueType,
  ErrorCode,
  JobState,
  ReferenceModality,
  ReferenceRole,
  ReferenceTargetType,
} from '@contracts/types';

/** 统一响应外壳；具体 data 类型由各接口在请求处指定。 */
export interface ApiEnvelope<T> {
  data: T | null;
  message: string;
  requestId: string;
}
