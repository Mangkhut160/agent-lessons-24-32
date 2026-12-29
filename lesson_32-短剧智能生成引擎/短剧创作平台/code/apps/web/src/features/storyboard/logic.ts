import { ApiError } from '@/shared/api/client';
import { ErrorCode, JobState } from '@/shared/contracts';

import type {
  DroppedStoryboardAsset,
  ScriptFilter,
  ScriptStatuses,
  StatusView,
  StoryboardCharacter,
  StoryboardErrorView,
  StoryboardJob,
  StoryboardJobTargets,
  StoryboardScript,
  StoryboardSubshot,
  SubshotStatuses,
  SubshotTimingDraft,
  TimelineIssue,
} from './types';

const TIMELINE_TOLERANCE = 1e-6;
export const ASSET_DRAG_MIME = 'application/x-storyline-asset';

export type DroppedAssetParseResult =
  | { ok: true; asset: DroppedStoryboardAsset }
  | { ok: false; message: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function parseDroppedAsset(raw: string): DroppedAssetParseResult {
  if (!raw.trim()) {
    return { ok: false, message: '未读取到素材拖拽数据，请从素材库重新拖入。' };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw) as unknown;
  } catch {
    return { ok: false, message: '素材拖拽数据格式无效，请重新拖入。' };
  }
  if (!isRecord(parsed)) {
    return { ok: false, message: '素材拖拽数据格式无效，请重新拖入。' };
  }

  const assetId =
    typeof parsed.assetId === 'string' ? parsed.assetId.trim() : '';
  const assetVersionId =
    typeof parsed.assetVersionId === 'string'
      ? parsed.assetVersionId.trim()
      : '';
  const kind = typeof parsed.kind === 'string' ? parsed.kind.trim() : '';
  const name =
    typeof parsed.name === 'string' && parsed.name.trim()
      ? parsed.name.trim()
      : '未命名素材';
  const thumbnailUrl =
    typeof parsed.thumbnailUrl === 'string' ? parsed.thumbnailUrl : '';

  if (!assetId && !assetVersionId) {
    return { ok: false, message: '素材缺少 assetId 或 assetVersionId。' };
  }
  if (kind !== 'image') {
    return { ok: false, message: '关键帧格只接受图片素材。' };
  }
  return {
    ok: true,
    asset: {
      assetId,
      assetVersionId,
      kind,
      name,
      thumbnailUrl,
    },
  };
}

export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) {
    return '—';
  }
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

export function formatDuration(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return '未设定';
  }
  return `${formatNumber(value)}s`;
}

export function formatTimeRange(start: number, end: number): string {
  return `${formatNumber(start)}–${formatNumber(end)}s`;
}

export function scriptLabel(sceneNumber: number, scriptNumber: number): string {
  return `${String(sceneNumber).padStart(2, '0')}-${String(scriptNumber).padStart(2, '0')}`;
}

export function subshotLabel(
  sceneNumber: number,
  scriptNumber: number,
  subshotNumber: number,
): string {
  return `${scriptLabel(sceneNumber, scriptNumber)}-${subshotNumber}`;
}

export function applyTimingDrafts(
  subshots: StoryboardSubshot[],
  drafts: Record<string, SubshotTimingDraft>,
): StoryboardSubshot[] {
  return subshots.map((subshot) => {
    const draft = drafts[subshot.id];
    if (!draft) {
      return subshot;
    }
    return {
      ...subshot,
      ...(typeof draft.start === 'number' && Number.isFinite(draft.start)
        ? { start: draft.start }
        : {}),
      ...(typeof draft.end === 'number' && Number.isFinite(draft.end)
        ? { end: draft.end }
        : {}),
      ...(typeof draft.duration === 'number' && Number.isFinite(draft.duration)
        ? { duration: draft.duration }
        : {}),
    };
  });
}

/**
 * 前端只负责即时标黄，不替代后端生成前校验。
 * 断档、重叠、越界与时长偏差都会保留给用户修改，保存仍交给后端决定。
 */
export function analyzeTimeline(
  subshots: StoryboardSubshot[],
  targetDuration?: number | null,
): TimelineIssue[] {
  const issues: TimelineIssue[] = [];
  const ordered: Array<{
    subshot: StoryboardSubshot;
    start: number;
    end: number;
  }> = [];

  for (const subshot of subshots) {
    const { start, end, duration } = subshot;
    if (!Number.isFinite(start) || !Number.isFinite(end)) {
      issues.push({
        code: 'INVALID_NUMBER',
        message: '时间区间必须是有效数字',
        subshotId: subshot.id,
        start: Number.isFinite(start) ? start : null,
        end: Number.isFinite(end) ? end : null,
      });
      continue;
    }
    if (start < 0) {
      issues.push({
        code: 'OUT_OF_BOUNDS',
        message: '开始时间不能小于 0',
        subshotId: subshot.id,
        start,
        end,
      });
    }
    if (end <= start) {
      issues.push({
        code: 'INVALID_RANGE',
        message: '结束时间必须大于开始时间',
        subshotId: subshot.id,
        start,
        end,
      });
      continue;
    }
    if (
      targetDuration !== null &&
      targetDuration !== undefined &&
      end > targetDuration + TIMELINE_TOLERANCE
    ) {
      issues.push({
        code: 'OUT_OF_BOUNDS',
        message: '子分镜结束时间超出脚本目标时长',
        subshotId: subshot.id,
        start,
        end,
      });
    }
    if (
      Number.isFinite(duration) &&
      Math.abs(duration - (end - start)) > TIMELINE_TOLERANCE
    ) {
      issues.push({
        code: 'DURATION_MISMATCH',
        message: '子分镜时长与时间区间长度不一致',
        subshotId: subshot.id,
        start,
        end,
      });
    }
    ordered.push({ subshot, start, end });
  }

  ordered.sort((left, right) => left.start - right.start || left.end - right.end);
  let previousEnd = 0;
  for (const item of ordered) {
    if (item.start > previousEnd + TIMELINE_TOLERANCE) {
      issues.push({
        code: 'GAP',
        message: '时间轴存在断档',
        subshotId: item.subshot.id,
        start: previousEnd,
        end: item.start,
      });
    } else if (item.start < previousEnd - TIMELINE_TOLERANCE) {
      issues.push({
        code: 'OVERLAP',
        message: '时间轴存在重叠',
        subshotId: item.subshot.id,
        start: item.start,
        end: previousEnd,
      });
    }
    previousEnd = Math.max(previousEnd, item.end);
  }

  return issues;
}

export function issuesForSubshot(
  issues: TimelineIssue[],
  subshotId: string,
): TimelineIssue[] {
  return issues.filter((issue) => issue.subshotId === subshotId);
}

export function uniqueStrings(values: Iterable<string | null | undefined>): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const value of values) {
    const text = value?.trim();
    if (text && !seen.has(text)) {
      seen.add(text);
      result.push(text);
    }
  }
  return result;
}

/** 缺人物参考或首帧只提示风险，不能成为禁用视频生成的依据。 */
export function referenceWarnings(
  script: StoryboardScript,
  characters: StoryboardCharacter[],
  subshots?: StoryboardSubshot[] | null,
): string[] {
  const warnings: string[] = [];
  const characterIds = script.characterIds ?? [];
  if (characterIds.length === 0) {
    warnings.push('脚本尚未配置人物参考，仍可生成视频');
  } else {
    const byId = new Map(characters.map((item) => [item.id, item]));
    const missing = characterIds.filter((id) => {
      const character = byId.get(id);
      return !character || !character.currentVersionId;
    });
    if (missing.length > 0) {
      warnings.push('部分出场人物缺少定妆图，仍可生成视频');
    }
  }

  if (subshots && subshots.length > 0) {
    const missingFrames = subshots.filter(
      (subshot) => !subshot.firstFrameVersionId,
    ).length;
    if (missingFrames > 0) {
      warnings.push(
        `${missingFrames} 个子分镜尚未出首帧，构图对齐可能不稳定`,
      );
    }
  }
  return warnings;
}

function resultStringArray(job: StoryboardJob, key: string): string[] {
  const value = job.result[key];
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === 'string');
}

function resultString(job: StoryboardJob, key: string): string | null {
  const value = job.result[key];
  return typeof value === 'string' ? value : null;
}

export function deriveJobTargets(
  jobs: StoryboardJob[],
  stored: StoryboardJobTargets,
): StoryboardJobTargets {
  const derived: StoryboardJobTargets = { ...stored };
  for (const job of jobs) {
    if (!derived[job.id] && job.jobType === 'script.generate') {
      const scriptId = resultString(job, 'scriptId');
      if (scriptId) {
        derived[job.id] = {
          jobId: job.id,
          kind: 'script.generate',
          scriptId,
        };
      }
    }

    const splitTarget = derived[job.id];
    if (job.jobType === 'script.split' && splitTarget?.scriptId) {
      const subshotIds = resultStringArray(job, 'subshotIds');
      const frameJobIds = resultStringArray(job, 'firstFrameJobIds');
      const pairCount = Math.min(subshotIds.length, frameJobIds.length);
      for (let index = 0; index < pairCount; index += 1) {
        const childJobId = frameJobIds[index];
        const subshotId = subshotIds[index];
        if (childJobId && subshotId && !derived[childJobId]) {
          derived[childJobId] = {
            jobId: childJobId,
            kind: 'keyframe.generate',
            scriptId: splitTarget.scriptId,
            subshotId,
          };
        }
      }
    }
  }
  return derived;
}

export function jobBelongsToScript(
  job: StoryboardJob,
  targets: StoryboardJobTargets,
  scriptId: string,
): boolean {
  const target = targets[job.id];
  if (target?.scriptId === scriptId) {
    return true;
  }
  return (
    job.jobType === 'script.generate' &&
    resultString(job, 'scriptId') === scriptId
  );
}

export function jobBelongsToSubshot(
  job: StoryboardJob,
  targets: StoryboardJobTargets,
  subshotId: string,
): boolean {
  return targets[job.id]?.subshotId === subshotId;
}

function byNewest(left: StoryboardJob, right: StoryboardJob): number {
  return (
    right.createdAt.localeCompare(left.createdAt) ||
    right.id.localeCompare(left.id)
  );
}

export function deriveTaskStatus(jobs: StoryboardJob[]): StatusView {
  const ordered = [...jobs].sort(byNewest);
  const active = ordered.filter(
    (job) =>
      job.state === JobState.queued || job.state === JobState.running,
  );
  if (active.length > 0) {
    const running = active.find((job) => job.state === JobState.running);
    if (running) {
      const progress = Math.max(0, Math.min(100, running.progress));
      return {
        label:
          active.length > 1
            ? `${active.length} 项 · 生成中 ${progress}%`
            : `生成中 ${progress}%`,
        tone: 'accent',
        progress,
        hint: `${active.length} 个生成任务进行中`,
      };
    }
    return {
      label: active.length > 1 ? `${active.length} 项排队` : '排队中',
      tone: 'accent',
      progress: 0,
      hint: '任务已持久化，等待执行',
    };
  }

  const latest = ordered[0];
  if (!latest) {
    return { label: '空闲', tone: 'neutral', hint: '暂无关联任务' };
  }
  if (latest.state === JobState.succeeded) {
    return { label: '已完成', tone: 'success', hint: '最近一次任务成功' };
  }
  if (latest.state === JobState.failed) {
    return {
      label: '失败',
      tone: 'danger',
      hint: latest.errorMessage || '最近一次任务失败',
    };
  }
  if (latest.state === JobState.canceled) {
    return { label: '已取消', tone: 'neutral', hint: '最近一次任务已取消' };
  }
  return { label: '空闲', tone: 'neutral' };
}

export function deriveScriptStatuses(
  script: StoryboardScript,
  relevantJobs: StoryboardJob[],
): ScriptStatuses {
  let process: StatusView;
  if (script.locked) {
    process = {
      label: '已锁定',
      tone: 'accent',
      hint: '解锁后可拆分、重抽与编辑',
    };
  } else if (script.subshotCount === 0) {
    process = {
      label: '待拆分',
      tone: 'neutral',
      hint: '尚未生成子分镜',
    };
  } else if ((script.timelineIssues?.length ?? 0) > 0) {
    process = {
      label: '时间轴待修正',
      tone: 'warning',
      hint: script.timelineIssues?.[0]?.message,
    };
  } else {
    process = {
      label: '已拆分',
      tone: 'success',
      hint: `${script.subshotCount} 个子分镜`,
    };
  }

  return {
    process,
    task: deriveTaskStatus(relevantJobs),
    result: script.currentVideoVersionId
      ? { label: '已出视频', tone: 'success', hint: '当前视频版本已回挂' }
      : { label: '未出视频', tone: 'neutral', hint: '尚未生成脚本视频' },
  };
}

export function deriveSubshotStatuses(
  subshot: StoryboardSubshot,
  issues: TimelineIssue[],
  relevantJobs: StoryboardJob[],
): SubshotStatuses {
  return {
    process:
      issues.length > 0
        ? {
            label: '时间轴待修正',
            tone: 'warning',
            hint: issues[0]?.message,
          }
        : { label: '区间正常', tone: 'neutral', hint: '当前时间区间有效' },
    task: deriveTaskStatus(relevantJobs),
    result: subshot.firstFrameVersionId
      ? { label: '已有首帧', tone: 'success', hint: '首帧引用已回挂' }
      : { label: '待补首帧', tone: 'neutral', hint: '尚未生成首帧' },
  };
}

export function filterScripts(
  scripts: StoryboardScript[],
  filter: ScriptFilter,
): StoryboardScript[] {
  if (filter === 'all') {
    return scripts;
  }
  if (filter === 'pending') {
    return scripts.filter((script) => script.subshotCount === 0);
  }
  if (filter === 'warning') {
    return scripts.filter(
      (script) =>
        (script.timelineIssues?.length ?? 0) > 0 ||
        (script.warnings?.length ?? 0) > 0,
    );
  }
  if (filter === 'locked') {
    return scripts.filter((script) => script.locked);
  }
  return scripts.filter((script) => Boolean(script.currentVideoVersionId));
}

export function isRevisionConflict(error: unknown): error is ApiError {
  return (
    error instanceof ApiError &&
    (error.code === ErrorCode.REVISION_CONFLICT ||
      (error.status === 409 &&
        error.data?.code === ErrorCode.REVISION_CONFLICT))
  );
}

export function getConflictCurrent<
  T extends { id: string; revision: number },
>(error: unknown): T | null {
  if (!isRevisionConflict(error)) {
    return null;
  }
  const current = error.current;
  if (
    !current ||
    typeof current.id !== 'string' ||
    typeof current.revision !== 'number'
  ) {
    return null;
  }
  return current as unknown as T;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .map((item) => (typeof item === 'string' ? item.trim() : ''))
    .filter(Boolean);
}

function formatRange(start: unknown, end: unknown): string | null {
  if (
    typeof start === 'number' &&
    Number.isFinite(start) &&
    typeof end === 'number' &&
    Number.isFinite(end)
  ) {
    return formatTimeRange(start, end);
  }
  return null;
}

export function formatStoryboardError(error: unknown): StoryboardErrorView {
  if (!(error instanceof ApiError)) {
    const message =
      error instanceof Error && error.message
        ? error.message
        : '操作未完成，请检查网络与后端服务后重试。';
    return {
      code: null,
      title: '操作未完成',
      message,
      details: [],
    };
  }

  const code = error.code;
  const detailsRecord = asRecord(error.data?.details) ?? {};
  const details: string[] = [];

  if (code === ErrorCode.REVISION_CONFLICT) {
    return {
      code,
      title: '资源版本已更新',
      message: error.message,
      details: ['已回读最新版本，当前草稿仍保留。请核对后再决定是否覆盖。'],
    };
  }

  if (code === ErrorCode.TIMELINE_GAP) {
    const rawIssues = Array.isArray(detailsRecord.issues)
      ? detailsRecord.issues
      : [];
    for (const rawIssue of rawIssues) {
      const issue = asRecord(rawIssue);
      if (!issue) {
        continue;
      }
      const range = formatRange(issue.start, issue.end);
      const message =
        typeof issue.message === 'string' && issue.message
          ? issue.message
          : '时间轴校验失败';
      details.push(range ? `${range} ${message}` : message);
    }
    return {
      code,
      title: '时间轴校验未通过',
      message: error.message,
      details: details.length
        ? details
        : ['请修正断档、重叠或越界区间后重新生成。'],
    };
  }

  if (code === ErrorCode.REFERENCE_INVALID) {
    const invalidAliases = asStringArray(detailsRecord.invalidAliases);
    if (invalidAliases.length > 0) {
      details.push(`失效参考编号：${invalidAliases.join('、')}`);
    }
    if (detailsRecord.reason === 'LIMIT_EXCEEDED') {
      details.push('参考素材数量超过单次生成上限，请精简参考后重试。');
    }
    return {
      code,
      title: '参考校验未通过',
      message: error.message,
      details: details.length
        ? details
        : ['请检查提示词中的 @图/@视频/@音频编号是否仍指向有效引用。'],
    };
  }

  if (code === ErrorCode.IDEMPOTENCY_CONFLICT) {
    return {
      code,
      title: '重复请求内容不一致',
      message: error.message,
      details: ['本次操作未执行，请重新发起生成。'],
    };
  }

  if (code === ErrorCode.VALIDATION_ERROR) {
    const rawErrors = Array.isArray(detailsRecord.errors)
      ? detailsRecord.errors
      : [];
    for (const rawError of rawErrors.slice(0, 4)) {
      const item = asRecord(rawError);
      const message = item?.msg;
      if (typeof message === 'string' && message) {
        details.push(message);
      }
    }
    return {
      code,
      title: '操作未通过校验',
      message: error.message,
      details,
    };
  }

  return {
    code,
    title: error.status >= 500 ? '服务暂时不可用' : '操作未完成',
    message: error.message,
    details,
  };
}
