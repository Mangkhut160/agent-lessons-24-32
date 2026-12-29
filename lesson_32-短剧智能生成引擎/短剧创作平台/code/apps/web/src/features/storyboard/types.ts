import type { components } from '@contracts/types';
import type {
  Character,
  DialogueType,
  Job,
  Scene,
  Script,
  Subshot,
} from '@/shared/contracts';

type Schemas = components['schemas'];

export type StoryboardScene = Scene;
export type StoryboardScript = Script;
export type StoryboardSubshot = Subshot;
export type StoryboardCharacter = Character;
export type StoryboardJob = Job;

/** 生成请求不携带 Provider/Mock 专用字段，运行模式完全由服务端决定。 */
export type ScriptGenerateRequest = Omit<
  Schemas['ScriptGenerateRequest'],
  'useFixture'
>;
export type ScriptSplitRequest = Omit<
  Schemas['ScriptSplitRequest'],
  'useFixture'
>;
export type KeyframeGenerateRequest = Omit<
  Schemas['KeyframeGenerateRequest'],
  'useFixture'
>;
export type VideoGenerateRequest = Omit<
  Schemas['VideoGenerateRequest'],
  'useFixture'
>;
export type ScriptPatchRequest = Schemas['ScriptPatch'];
export type SubshotPatchRequest = Schemas['SubshotPatch'];
export type SubshotCreateRequest = Schemas['SubshotCreate'];
export type ReferenceCreateRequest = Schemas['ReferenceCreate'];

export type SubshotEditFields = Omit<SubshotPatchRequest, 'revision'>;

export const EMPTY_SUBSHOT_CREATE: Omit<
  SubshotCreateRequest,
  'revision'
> = {
  description: '',
  dialogueType: 'none' as DialogueType,
  dialogue: '',
  imagePrompt: '',
};

export type SaveStatus =
  | 'idle'
  | 'dirty'
  | 'saving'
  | 'saved'
  | 'error'
  | 'conflict';

export type JobTargetKind =
  | 'script.generate'
  | 'script.split'
  | 'keyframe.generate'
  | 'video.generate';

export interface StoryboardJobTarget {
  jobId: string;
  kind: JobTargetKind;
  sceneId?: string;
  scriptId?: string;
  subshotId?: string;
}

export type StoryboardJobTargets = Record<string, StoryboardJobTarget>;

export interface SubshotTimingDraft {
  start?: number;
  end?: number;
  duration?: number;
}

export interface DroppedStoryboardAsset {
  assetId: string;
  assetVersionId: string;
  kind: string;
  name: string;
  thumbnailUrl: string;
}

export type KeyframeDropMode = 'replace' | 'append';

export interface KeyframeReferenceChoice {
  assetId: string;
  assetVersionId: string;
  role: 'character' | 'style';
  name: string;
}

export interface KeyframeGenerateInput {
  prompt: string;
  references: KeyframeReferenceChoice[];
  isFirst: boolean;
}

export interface TimelineIssue {
  code: string;
  message: string;
  subshotId?: string | null;
  index?: number | null;
  start?: number | null;
  end?: number | null;
}

export type StatusTone =
  | 'neutral'
  | 'accent'
  | 'success'
  | 'warning'
  | 'danger';

export interface StatusView {
  label: string;
  tone: StatusTone;
  hint?: string;
  progress?: number;
}

export interface ScriptStatuses {
  process: StatusView;
  task: StatusView;
  result: StatusView;
}

export interface SubshotStatuses {
  process: StatusView;
  task: StatusView;
  result: StatusView;
}

export interface StoryboardErrorView {
  code: string | null;
  title: string;
  message: string;
  details: string[];
}

export type ScriptFilter =
  | 'all'
  | 'pending'
  | 'warning'
  | 'locked'
  | 'video';
