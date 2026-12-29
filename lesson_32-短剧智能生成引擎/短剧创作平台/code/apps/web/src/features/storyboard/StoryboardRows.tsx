import { useEffect, useMemo, useRef, useState } from 'react';

import { toApiAssetUrl } from '@/shared/api/client';
import { Icon } from '@/shared/components/Icon';
import {
  DialogueType,
  JobState,
  ReferenceRole,
  ReferenceTargetType,
} from '@/shared/contracts';
import { registerEditorFlusher } from '@/shared/editorFlushRegistry';
import { isActiveJob } from '@/shared/jobs/queries';

import {
  NumberInput,
  useScriptContentEditor,
  useSubshotEditor,
} from './inline';
import {
  ASSET_DRAG_MIME,
  analyzeTimeline,
  applyTimingDrafts,
  deriveScriptStatuses,
  deriveSubshotStatuses,
  formatDuration,
  formatTimeRange,
  issuesForSubshot,
  jobBelongsToScript,
  jobBelongsToSubshot,
  referenceWarnings,
  scriptLabel,
  subshotLabel,
  uniqueStrings,
} from './logic';

import type { DragEvent } from 'react';
import type { Reference } from '@/shared/contracts';
import type {
  KeyframeDropMode,
  SaveStatus,
  ScriptPatchRequest,
  ScriptStatuses,
  StatusTone,
  StatusView,
  StoryboardCharacter,
  StoryboardJob,
  StoryboardJobTargets,
  StoryboardScene,
  StoryboardScript,
  StoryboardSubshot,
  SubshotEditFields,
  SubshotStatuses,
  SubshotPatchRequest,
  SubshotTimingDraft,
  TimelineIssue,
} from './types';

export const STORYBOARD_MIN_WIDTH = 'min-w-[1240px]';
export const SCRIPT_GRID_CLASS =
  'grid min-w-[1240px] grid-cols-[84px_minmax(250px,1.45fr)_150px_96px_250px_196px]';
export const SUBSHOT_GRID_CLASS =
  'grid min-w-[1240px] grid-cols-[76px_168px_124px_minmax(230px,1.4fr)_170px_108px_170px_194px]';

const SHOT_SIZES = ['远景', '全景', '中景', '近景', '特写'] as const;
const CAMERA_ANGLES = ['平视', '俯视', '仰视', '斜侧', '过肩'] as const;
const CAMERA_MOVES = [
  '固定',
  '推',
  '拉',
  '摇',
  '移',
  '跟',
  '升降',
  '手持',
] as const;
const SHOT_TYPES = ['单人', '双人', '群像', '空镜', '主观'] as const;

const TONE_CLASS: Record<StatusTone, string> = {
  neutral: 'border-line bg-subtle text-muted',
  accent: 'border-accent/25 bg-accent-soft text-accent',
  success: 'border-success/20 bg-success/10 text-success',
  warning: 'border-warning/30 bg-warning/10 text-warning',
  danger: 'border-danger/25 bg-danger/10 text-danger',
};

const SAVE_META: Record<
  SaveStatus,
  { label: string; dotClass: string; textClass: string }
> = {
  idle: { label: '已同步', dotClass: 'bg-faint/60', textClass: 'text-faint' },
  dirty: { label: '待保存', dotClass: 'bg-warning', textClass: 'text-warning' },
  saving: {
    label: '保存中',
    dotClass: 'animate-pulse bg-accent',
    textClass: 'text-accent',
  },
  saved: { label: '已同步', dotClass: 'bg-success', textClass: 'text-success' },
  error: { label: '保存失败', dotClass: 'bg-danger', textClass: 'text-danger' },
  conflict: {
    label: '版本冲突',
    dotClass: 'bg-warning',
    textClass: 'text-warning',
  },
};

export interface ScriptRowActions {
  onSaveContent: (
    scriptId: string,
    payload: ScriptPatchRequest,
  ) => Promise<StoryboardScript>;
  onSaveSubshot: (
    subshotId: string,
    payload: SubshotPatchRequest,
  ) => Promise<StoryboardSubshot>;
  onOpenSplit: (script: StoryboardScript) => void;
  onRequestUnlock: (script: StoryboardScript) => void;
  onLock: (script: StoryboardScript) => Promise<void>;
  onGenerateVideo: (script: StoryboardScript) => Promise<void>;
  onAddSubshot: (script: StoryboardScript) => Promise<void>;
  onSaveScriptCharacters: (
    script: StoryboardScript,
    characterIds: string[],
  ) => Promise<boolean>;
  onPickKeyframe: (
    script: StoryboardScript,
    subshot: StoryboardSubshot,
  ) => void;
  onOpenKeyframeGenerate: (
    script: StoryboardScript,
    subshot: StoryboardSubshot,
  ) => void;
  onDropAsset: (
    script: StoryboardScript,
    subshot: StoryboardSubshot,
    rawPayload: string,
    mode: KeyframeDropMode,
  ) => Promise<void>;
}

interface StatusTripletProps {
  statuses: ScriptStatuses | SubshotStatuses;
}

function StatusChip({
  group,
  status,
}: {
  group: '流程' | '任务' | '结果';
  status: StatusView;
}) {
  return (
    <span
      title={status.hint}
      className={`inline-flex min-w-0 items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] ${TONE_CLASS[status.tone]}`}
    >
      <span className="shrink-0 opacity-70">{group}</span>
      <span className="truncate font-medium">{status.label}</span>
    </span>
  );
}

function StatusTriplet({ statuses }: StatusTripletProps) {
  return (
    <div className="flex flex-wrap gap-1" aria-label="流程、任务、结果状态">
      <StatusChip group="流程" status={statuses.process} />
      <StatusChip group="任务" status={statuses.task} />
      <StatusChip group="结果" status={statuses.result} />
    </div>
  );
}

function SaveIndicator({
  status,
  message,
}: {
  status: SaveStatus;
  message?: string | null;
}) {
  const meta = SAVE_META[status];
  return (
    <span
      aria-label={`保存状态：${meta.label}`}
      title={message || meta.label}
      className={`inline-flex items-center gap-1 text-[10px] ${meta.textClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />
      <span>{meta.label}</span>
    </span>
  );
}

function InlineSaveFeedback({
  status,
  message,
  onDiscard,
  onOverwrite,
  onRetry,
}: {
  status: SaveStatus;
  message: string | null;
  onDiscard: () => void;
  onOverwrite: () => void;
  onRetry: () => void;
}) {
  if (status !== 'conflict' && status !== 'error') {
    return null;
  }
  const conflict = status === 'conflict';
  return (
    <div
      role="alert"
      className={`mt-1.5 rounded border px-2 py-1.5 text-[10px] leading-4 ${
        conflict
          ? 'border-warning/35 bg-warning/10 text-warning'
          : 'border-danger/30 bg-danger/5 text-danger'
      }`}
    >
      <p className="font-medium">
        {conflict ? '资源已被其他操作更新，草稿已保留。' : '保存未完成，草稿已保留。'}
      </p>
      {message && <p className="mt-0.5 opacity-90">{message}</p>}
      <div className="mt-1 flex flex-wrap gap-1">
        {conflict ? (
          <>
            <button
              type="button"
              onClick={onOverwrite}
              className="rounded border border-current/30 bg-surface/70 px-1.5 py-0.5 font-medium"
            >
              用草稿覆盖
            </button>
            <button
              type="button"
              onClick={onDiscard}
              className="rounded border border-current/20 bg-surface/70 px-1.5 py-0.5"
            >
              采用最新版本
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={onRetry}
            className="rounded border border-current/30 bg-surface/70 px-1.5 py-0.5 font-medium"
          >
            重试保存
          </button>
        )}
      </div>
    </div>
  );
}

function FirstFramePreview({
  versionId,
  label,
}: {
  versionId: string | null | undefined;
  label: string;
}) {
  const [failed, setFailed] = useState(false);
  const url = toApiAssetUrl(
    versionId
      ? `/asset-versions/${encodeURIComponent(versionId)}/thumbnail`
      : null,
  );

  useEffect(() => {
    setFailed(false);
  }, [url]);

  if (!url || failed) {
    return (
      <div
        aria-label={label}
        className="flex h-16 w-full items-center justify-center text-faint"
      >
        <Icon name="storyboard" className="h-5 w-5" />
      </div>
    );
  }

  return (
    <img
      src={url}
      alt=""
      aria-label={label}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="h-full w-full object-cover"
    />
  );
}

function CharacterSummary({
  ids,
  characters,
  mode,
  editable = false,
  pending = false,
  editLabel = '编辑出场人物',
  onEdit,
  onRemove,
}: {
  ids: string[] | null;
  characters: StoryboardCharacter[];
  mode: 'inherit' | 'override' | null;
  editable?: boolean;
  pending?: boolean;
  editLabel?: string;
  onEdit?: () => void;
  onRemove?: (characterId: string) => void;
}) {
  const byId = new Map(characters.map((character) => [character.id, character]));
  const effectiveIds = Array.from(new Set(ids ?? []));
  const entries = effectiveIds.map((id) => ({
    id,
    name: byId.get(id)?.name ?? '未知角色',
  }));
  const missingPortrait = effectiveIds.some((id) => !byId.get(id)?.currentVersionId);

  return (
    <div className="min-w-0">
      {mode && (
        <div className="mb-1 flex items-center gap-1">
          <span
            className={`rounded px-1 py-0.5 text-[10px] ${
              mode === 'inherit'
                ? 'bg-subtle text-muted'
                : 'bg-accent-soft text-accent'
            }`}
          >
            {mode === 'inherit' ? '继承' : '覆盖'}
          </span>
          {missingPortrait && (
            <span
              title="部分人物缺少定妆图，不阻断生成"
              className="text-[10px] text-warning"
            >
              待定妆
            </span>
          )}
        </div>
      )}
      {entries.length === 0 && !editable ? (
        <span className="text-[11px] text-faint">未配置</span>
      ) : (
        <div className="flex flex-wrap gap-1">
          {entries.slice(0, 4).map((entry) => (
            <span
              key={entry.id}
              title={entry.name}
              className={`inline-flex max-w-full items-center gap-0.5 truncate rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted ${
                editable ? 'pr-0.5' : ''
              }`}
            >
              <span className="truncate">{entry.name}</span>
              {editable && onRemove && (
                <button
                  type="button"
                  disabled={pending}
                  aria-label={`移除人物 ${entry.name}`}
                  onClick={() => onRemove(entry.id)}
                  className="rounded p-0.5 text-faint hover:bg-surface hover:text-danger disabled:opacity-40"
                >
                  <Icon name="close" className="h-2.5 w-2.5" />
                </button>
              )}
            </span>
          ))}
          {entries.length > 4 && (
            <span className="text-[10px] text-faint">+{entries.length - 4}</span>
          )}
          {editable && onEdit && (
            <button
              type="button"
              disabled={pending}
              onClick={onEdit}
              aria-label={editLabel}
              title={editLabel}
              className="inline-flex h-5 items-center gap-0.5 rounded border border-dashed border-line px-1.5 text-[10px] text-muted hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Icon name="plus" className="h-2.5 w-2.5" />
              {entries.length === 0 ? '添加' : ''}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function CharacterPickerDialog({
  title,
  characters,
  selectedIds,
  allowInherit,
  inherited,
  pending,
  onClose,
  onApply,
  onInherit,
}: {
  title: string;
  characters: StoryboardCharacter[];
  selectedIds: string[];
  allowInherit: boolean;
  inherited: boolean;
  pending: boolean;
  onClose: () => void;
  onApply: (characterIds: string[]) => void;
  onInherit?: () => void;
}) {
  const [draft, setDraft] = useState<string[]>(selectedIds);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing && !pending) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose, pending]);

  function toggle(characterId: string): void {
    setDraft((current) =>
      current.includes(characterId)
        ? current.filter((id) => id !== characterId)
        : [...current, characterId],
    );
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !pending) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-md overflow-hidden rounded-lg border border-line bg-surface shadow-xl"
      >
        <header className="flex h-12 items-center justify-between border-b border-line px-4">
          <h2 className="text-sm font-medium text-ink">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            aria-label={`关闭${title}`}
            className="rounded p-1 text-faint hover:bg-subtle hover:text-ink disabled:opacity-50"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </header>
        <div className="max-h-[360px] space-y-2 overflow-y-auto px-5 py-4">
          {characters.length === 0 ? (
            <p className="py-8 text-center text-xs text-faint">项目暂无角色</p>
          ) : (
            characters.map((character) => {
              const checked = draft.includes(character.id);
              const preview = toApiAssetUrl(character.thumbnailUrl);
              return (
                <label
                  key={character.id}
                  className={`flex cursor-pointer items-center gap-3 rounded border px-3 py-2 ${
                    checked
                      ? 'border-accent/40 bg-accent-soft/50'
                      : 'border-line bg-surface hover:border-faint'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggle(character.id)}
                    disabled={pending}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded bg-subtle">
                    {preview ? (
                      <img
                        src={preview}
                        alt=""
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <Icon
                        name="characters"
                        className="h-4 w-4 text-faint"
                      />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-medium text-ink">
                      {character.name}
                    </span>
                    <span className="mt-0.5 block truncate text-[10px] text-faint">
                      {character.currentVersionId ? '已有定妆图' : '待定妆'}
                    </span>
                  </span>
                </label>
              );
            })
          )}
        </div>
        <footer className="flex items-center justify-between gap-2 border-t border-line bg-canvas/60 px-5 py-3">
          <div>
            {allowInherit && onInherit && (
              <button
                type="button"
                onClick={onInherit}
                disabled={pending}
                className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
              >
                {inherited ? '保持继承' : '恢复继承脚本人物'}
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={pending}
              className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
            >
              取消
            </button>
            <button
              type="button"
              onClick={() => onApply(draft)}
              disabled={pending}
              className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:opacity-60"
            >
              {pending ? '正在保存' : '应用人物'}
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}

function WarningList({ warnings }: { warnings: string[] }) {
  if (warnings.length === 0) {
    return null;
  }
  return (
    <div className="mt-1.5 space-y-0.5 text-[10px] leading-4 text-warning">
      {warnings.slice(0, 3).map((warning) => (
        <p key={warning} title={warning} className="line-clamp-2">
          · {warning}
        </p>
      ))}
      {warnings.length > 3 && (
        <p className="text-faint">另有 {warnings.length - 3} 条提示</p>
      )}
    </div>
  );
}

function SelectWithFallback({
  value,
  options,
  label,
  disabled,
  onChange,
  onBlurCommit,
}: {
  value: string | null;
  options: readonly string[];
  label: string;
  disabled: boolean;
  onChange: (value: string | null) => void;
  onBlurCommit: () => void;
}) {
  const current = value ?? '';
  const hasCurrent = current === '' || options.includes(current);
  return (
    <select
      aria-label={label}
      value={current}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value || null)}
      onBlur={onBlurCommit}
      className="h-7 w-full rounded border border-line bg-surface px-1.5 text-[11px] text-ink focus:border-accent disabled:cursor-not-allowed disabled:bg-subtle disabled:text-faint"
    >
      <option value="">未设定</option>
      {options.map((option) => (
        <option key={option} value={option}>
          {option}
        </option>
      ))}
      {!hasCurrent && <option value={current}>{current}</option>}
    </select>
  );
}

export function StoryboardTableHeader() {
  return (
    <div
      role="row"
      className={`${SCRIPT_GRID_CLASS} border-b border-line bg-surface text-[11px] font-medium text-faint`}
    >
      <div role="columnheader" className="px-2.5 py-2">
        镜号
      </div>
      <div role="columnheader" className="px-2.5 py-2">
        分镜脚本
      </div>
      <div role="columnheader" className="px-2.5 py-2">
        出场人物
      </div>
      <div role="columnheader" className="px-2.5 py-2">
        结构
      </div>
      <div role="columnheader" className="px-2.5 py-2">
        流程 / 任务 / 结果
      </div>
      <div role="columnheader" className="px-2.5 py-2">
        视频与操作
      </div>
    </div>
  );
}

interface ScriptRowProps {
  scene: StoryboardScene;
  script: StoryboardScript;
  characters: StoryboardCharacter[];
  expanded: boolean;
  highlighted: boolean;
  subshots: StoryboardSubshot[] | undefined;
  subshotsLoading: boolean;
  subshotsError: boolean;
  disableEditing: boolean;
  saveDelayMs: number;
  jobs: StoryboardJob[];
  jobTargets: StoryboardJobTargets;
  lastGenerationWarnings: string[];
  pendingKeys: Set<string>;
  referencesByTarget: Map<string, Reference[]>;
  keyframeEstimate?: number;
  videoEstimate?: number;
  onToggleExpand: () => void;
  onRetrySubshots: () => void;
  actions: ScriptRowActions;
}

function ExpandedSubshots({
  scene,
  script,
  subshots,
  loading,
  error,
  characters,
  disableEditing,
  saveDelayMs,
  jobs,
  jobTargets,
  pendingKeys,
  referencesByTarget,
  onRetrySubshots,
  onOpenSplit,
  onAddSubshot,
  keyframeEstimate,
  actions,
}: {
  scene: StoryboardScene;
  script: StoryboardScript;
  subshots: StoryboardSubshot[] | undefined;
  loading: boolean;
  error: boolean;
  characters: StoryboardCharacter[];
  disableEditing: boolean;
  saveDelayMs: number;
  jobs: StoryboardJob[];
  jobTargets: StoryboardJobTargets;
  pendingKeys: Set<string>;
  referencesByTarget: Map<string, Reference[]>;
  onRetrySubshots: () => void;
  onOpenSplit: () => void;
  onAddSubshot: () => Promise<void>;
  keyframeEstimate?: number;
  actions: ScriptRowActions;
}) {
  const [timingDrafts, setTimingDrafts] = useState<
    Record<string, SubshotTimingDraft>
  >({});
  const source = subshots ?? [];
  const displaySubshots = useMemo(
    () => applyTimingDrafts(source, timingDrafts),
    [source, timingDrafts],
  );
  const timelineIssues = useMemo(
    () => analyzeTimeline(displaySubshots, script.targetDuration),
    [displaySubshots, script.targetDuration],
  );

  function handleTimingDraftChange(
    subshotId: string,
    draft: SubshotTimingDraft | null,
  ): void {
    setTimingDrafts((current) => {
      if (draft === null) {
        if (!(subshotId in current)) {
          return current;
        }
        const next = { ...current };
        delete next[subshotId];
        return next;
      }
      return { ...current, [subshotId]: draft };
    });
  }

  const locked = script.locked;
  const editingDisabled = disableEditing || locked;
  const addPending = pendingKeys.has(`add-subshot:${script.id}`);

  return (
    <div
      id={`subshots-${script.id}`}
      role="rowgroup"
      className="border-t border-line bg-canvas/50"
    >
      <div
        role="row"
        className={`${SUBSHOT_GRID_CLASS} border-b border-line bg-subtle/60 text-[10px] font-medium text-faint`}
      >
        <div role="columnheader" className="px-2 py-1.5">
          子镜号
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          时间与时长
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          关键帧
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          画面描述 / 生图提示词
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          台词 / 旁白
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          人物
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          镜头参数
        </div>
        <div role="columnheader" className="px-2 py-1.5">
          状态与操作
        </div>
      </div>

      {loading && (
        <div role="row" className={`${SUBSHOT_GRID_CLASS} border-b border-line`}>
          <div role="cell" className="col-span-8 px-4 py-5 text-xs text-faint">
            正在读取子分镜…
          </div>
        </div>
      )}

      {!loading && error && (
        <div role="row" className={`${SUBSHOT_GRID_CLASS} border-b border-line`}>
          <div role="cell" className="col-span-8 flex items-center gap-3 px-4 py-4">
            <span role="alert" className="text-xs text-danger">
              子分镜读取失败
            </span>
            <button
              type="button"
              onClick={onRetrySubshots}
              className="rounded border border-line bg-surface px-2.5 py-1 text-[11px] text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        </div>
      )}

      {!loading && !error && source.length === 0 && (
        <div role="row" className={`${SUBSHOT_GRID_CLASS} border-b border-line`}>
          <div
            role="cell"
            className="col-span-8 flex items-center justify-between gap-4 px-4 py-4"
          >
            <span className="text-xs text-faint">
              {locked
                ? '脚本已锁定，解锁后才能拆分子分镜。'
                : '该脚本还没有子分镜。'}
            </span>
            {!locked && (
              <button
                type="button"
                onClick={onOpenSplit}
                disabled={disableEditing}
                className="rounded bg-accent px-2.5 py-1 text-[11px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                拆分子分镜
              </button>
            )}
          </div>
        </div>
      )}

      {!loading &&
        !error &&
        displaySubshots.map((subshot) => {
          const original =
            source.find((item) => item.id === subshot.id) ?? subshot;
          const issues = issuesForSubshot(timelineIssues, subshot.id);
          return (
            <SubshotRow
              key={subshot.id}
              sceneNumber={scene.number}
              scriptNumber={script.number}
              script={script}
              subshot={original}
              characters={characters}
              issues={issues}
              jobs={jobs}
              jobTargets={jobTargets}
              disableEditing={disableEditing}
              scriptLocked={locked}
              saveDelayMs={saveDelayMs}
              pendingKeys={pendingKeys}
              references={referencesByTarget.get(subshot.id) ?? []}
              keyframeEstimate={keyframeEstimate}
              onTimingDraftChange={handleTimingDraftChange}
              actions={actions}
            />
          );
        })}

      {!loading && !error && (
        <div
          role="row"
          className={`${SUBSHOT_GRID_CLASS} border-b border-line bg-surface/60`}
        >
          <div role="cell" className="col-span-8 px-4 py-2">
            <button
              type="button"
              onClick={() => void onAddSubshot()}
              disabled={editingDisabled || addPending}
              title={
                locked
                  ? '脚本已锁定，请先解锁'
                  : disableEditing
                    ? '场次确认后才能编辑分镜'
                    : undefined
              }
              className="inline-flex items-center gap-1 rounded border border-dashed border-line px-2.5 py-1 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              {addPending ? '正在添加' : '添加子分镜'}
            </button>
            <span className="ml-2 text-[10px] text-faint">
              新段默认接续上一段末尾，并继承上一行镜头语言。
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

interface SubshotRowProps {
  sceneNumber: number;
  scriptNumber: number;
  script: StoryboardScript;
  subshot: StoryboardSubshot;
  characters: StoryboardCharacter[];
  issues: TimelineIssue[];
  jobs: StoryboardJob[];
  jobTargets: StoryboardJobTargets;
  disableEditing: boolean;
  scriptLocked: boolean;
  saveDelayMs: number;
  pendingKeys: Set<string>;
  references: Reference[];
  keyframeEstimate?: number;
  onTimingDraftChange: (
    subshotId: string,
    draft: SubshotTimingDraft | null,
  ) => void;
  actions: ScriptRowActions;
}

function SubshotRow({
  sceneNumber,
  scriptNumber,
  script,
  subshot,
  characters,
  issues,
  jobs,
  jobTargets,
  disableEditing,
  scriptLocked,
  saveDelayMs,
  pendingKeys,
  references,
  keyframeEstimate,
  onTimingDraftChange,
  actions,
}: SubshotRowProps) {
  const [dropIntent, setDropIntent] = useState<KeyframeDropMode | null>(null);
  const [characterPickerOpen, setCharacterPickerOpen] = useState(false);
  const allowEdit = !disableEditing && !scriptLocked;
  const subshotJobs = jobs.filter((job) =>
    jobBelongsToSubshot(job, jobTargets, subshot.id),
  );
  const activeJob = subshotJobs.find(isActiveJob);
  const pendingKeyframe = pendingKeys.has(`keyframe:${subshot.id}`);
  const pendingReference = pendingKeys.has(`reference:${subshot.id}`);
  const keyframeBusy = pendingKeyframe || Boolean(activeJob);

  const editor = useSubshotEditor({
    subshot,
    disabled: !allowEdit,
    delayMs: saveDelayMs,
    save: (payload) => actions.onSaveSubshot(subshot.id, payload),
    onDraftChange: (draft) => {
      if (!draft) {
        onTimingDraftChange(subshot.id, null);
        return;
      }
      const hasTiming =
        'start' in draft || 'end' in draft || 'duration' in draft;
      if (!hasTiming) {
        return;
      }
      onTimingDraftChange(subshot.id, {
        start: typeof draft.start === 'number' ? draft.start : subshot.start,
        end: typeof draft.end === 'number' ? draft.end : subshot.end,
        duration:
          typeof draft.duration === 'number'
            ? draft.duration
            : subshot.duration,
      });
    },
  });
  const flushRef = useRef<() => Promise<boolean>>(async () => true);
  flushRef.current = async () => (await editor.flushNow()).ok;
  useEffect(
    () =>
      registerEditorFlusher(`subshot:${subshot.id}`, () => flushRef.current()),
    [subshot.id],
  );

  const display = editor.display;
  const statuses = deriveSubshotStatuses(subshot, issues, subshotJobs);
  const warnings = uniqueStrings([
    ...(subshot.warnings ?? []),
    ...issues.map((issue) => issue.message),
    ...subshotJobs.flatMap((job) => job.warnings ?? []),
  ]);
  const latestSubshotJob = [...subshotJobs].sort((left, right) =>
    right.createdAt.localeCompare(left.createdAt),
  )[0];
  const failedJob =
    latestSubshotJob?.state === JobState.failed ? latestSubshotJob : null;
  const globalLabel = subshotLabel(sceneNumber, scriptNumber, subshot.number);
  const listId = `camera-move-options-${subshot.id}`;
  const keyframeReferences = references.filter(
    (reference) =>
      reference.role === ReferenceRole.keyframe &&
      reference.targetType === ReferenceTargetType.subshot &&
      reference.targetId === subshot.id,
  );

  function updateField<K extends keyof SubshotEditFields>(
    field: K,
    value: SubshotEditFields[K] | undefined,
  ): void {
    editor.setField(field, value);
  }

  async function flushEditor(): Promise<StoryboardSubshot | null> {
    const result = await editor.flushNow();
    return result.ok ? result.value : null;
  }

  async function handlePickKeyframe(): Promise<void> {
    if (!allowEdit || pendingReference) {
      return;
    }
    const latest = await flushEditor();
    if (!latest) {
      return;
    }
    actions.onPickKeyframe(script, latest);
  }

  async function handleOpenKeyframeGenerate(): Promise<void> {
    if (!allowEdit || keyframeBusy) {
      return;
    }
    const latest = await flushEditor();
    if (!latest) {
      return;
    }
    actions.onOpenKeyframeGenerate(script, latest);
  }

  function applyCharacters(characterIds: string[] | null): void {
    updateField('characterIds', characterIds);
    setCharacterPickerOpen(false);
    void editor.flushNow();
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>): void {
    const types = Array.from(event.dataTransfer.types ?? []);
    if (!types.includes(ASSET_DRAG_MIME)) {
      return;
    }
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    setDropIntent(event.altKey ? 'append' : 'replace');
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>): void {
    const related = event.relatedTarget;
    if (related instanceof Node && event.currentTarget.contains(related)) {
      return;
    }
    setDropIntent(null);
  }

  async function handleDrop(event: DragEvent<HTMLDivElement>): Promise<void> {
    event.preventDefault();
    event.stopPropagation();
    const mode: KeyframeDropMode = event.altKey ? 'append' : 'replace';
    const rawPayload = event.dataTransfer.getData(ASSET_DRAG_MIME);
    setDropIntent(null);

    if (!allowEdit) {
      await actions.onDropAsset(script, subshot, rawPayload, mode);
      return;
    }
    const latest = await flushEditor();
    if (!latest) {
      return;
    }
    await actions.onDropAsset(script, latest, rawPayload, mode);
  }

  const keyframeButtonLabel = pendingKeyframe
    ? '提交中'
    : activeJob?.state === JobState.queued
      ? '排队中'
      : activeJob
        ? '生成中'
        : '生成';

  return (
    <div
      id={`subshot-row-${subshot.id}`}
      role="row"
      className="border-b border-line bg-canvas/35 [content-visibility:auto] [contain-intrinsic-size:auto_220px]"
    >
      <div className={SUBSHOT_GRID_CLASS}>
        <div role="cell" className="min-w-0 px-2 py-2.5">
          <div className="truncate text-[11px] font-medium text-ink">
            {globalLabel}
          </div>
          <div className="mt-1 text-[10px] text-faint">
            子镜 {String(subshot.number).padStart(2, '0')}
          </div>
          <div className="mt-1.5">
            <SaveIndicator status={editor.status} message={editor.message} />
          </div>
        </div>

        <div role="cell" className="min-w-0 px-2 py-2.5">
          <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-1">
            <NumberInput
              label={`子分镜 ${subshot.number} 开始时间（秒）`}
              value={display.start}
              onChange={(value) => updateField('start', value)}
              onBlurCommit={() => void editor.flushNow()}
              disabled={!allowEdit}
            />
            <span className="text-[10px] text-faint">–</span>
            <NumberInput
              label={`子分镜 ${subshot.number} 结束时间（秒）`}
              value={display.end}
              onChange={(value) => updateField('end', value)}
              onBlurCommit={() => void editor.flushNow()}
              disabled={!allowEdit}
            />
          </div>
          <div className="mt-1.5 flex items-center gap-1.5">
            <span className="shrink-0 text-[10px] text-faint">时长</span>
            <div className="min-w-0 flex-1">
              <NumberInput
                label={`子分镜 ${subshot.number} 时长（秒）`}
                value={display.duration}
                step="0.5"
                onChange={(value) => updateField('duration', value)}
                onBlurCommit={() => void editor.flushNow()}
                disabled={!allowEdit}
              />
            </div>
            <span className="text-[10px] text-faint">s</span>
          </div>
          <p className="mt-1 text-[10px] text-faint">
            {formatTimeRange(display.start, display.end)}
          </p>
        </div>

        <div
          role="cell"
          className="min-w-0 px-2 py-2.5"
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={(event) => void handleDrop(event)}
        >
          <div
            className={`relative overflow-hidden rounded border ${
              dropIntent
                ? 'border-accent ring-2 ring-accent/20'
                : issues.length > 0
                  ? 'border-warning/40'
                  : 'border-line'
            } bg-subtle`}
            aria-label={`子分镜 ${subshot.number} 关键帧落点`}
          >
            <div className="h-16">
              <FirstFramePreview
                versionId={display.firstFrameVersionId}
                label={`子分镜 ${subshot.number} 首帧`}
              />
            </div>
            {display.firstFrameVersionId && (
              <span className="absolute left-1 top-1 rounded bg-surface/90 px-1 py-0.5 text-[9px] font-medium text-ink">
                首帧
              </span>
            )}
            {keyframeReferences.length > 0 && (
              <span className="absolute bottom-1 right-1 rounded bg-surface/90 px-1 py-0.5 text-[9px] text-muted">
                {keyframeReferences.length} 帧
              </span>
            )}
            {pendingReference && (
              <span className="absolute inset-0 flex items-center justify-center bg-surface/75 text-[10px] text-accent">
                正在挂载素材…
              </span>
            )}
            {dropIntent && (
              <div
                className={`pointer-events-none absolute inset-0 flex items-center justify-center px-1 text-center text-[10px] font-medium ${
                  allowEdit
                    ? 'bg-accent-soft/95 text-accent'
                    : 'bg-warning/10 text-warning'
                }`}
              >
                {!allowEdit
                  ? scriptLocked
                    ? '脚本已锁定'
                    : '场次确认后可挂载'
                  : dropIntent === 'replace'
                    ? '松开：替换首帧'
                    : '松开：追加参考帧（Alt）'}
              </div>
            )}
          </div>

          <div className="mt-1.5 grid grid-cols-2 gap-1">
            <button
              type="button"
              onClick={() => void handlePickKeyframe()}
              disabled={!allowEdit || pendingReference}
              aria-label={`子分镜 ${subshot.number} 从素材库选择关键帧`}
              title={
                scriptLocked
                  ? '脚本已锁定，请先解锁'
                  : disableEditing
                    ? '场次确认后才能选择关键帧'
                    : '从项目素材库选择已有图片'
              }
              className="flex h-7 items-center justify-center gap-0.5 rounded border border-line bg-surface px-1 text-[10px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Icon name="assets" className="h-3 w-3" />
              素材库
            </button>
            <button
              type="button"
              onClick={() => void handleOpenKeyframeGenerate()}
              disabled={!allowEdit || keyframeBusy}
              aria-label={`子分镜 ${subshot.number} 生成新关键帧`}
              title={
                scriptLocked
                  ? '脚本已锁定，请先解锁'
                  : disableEditing
                    ? '场次确认后才能生成关键帧'
                    : '文生图，或选择素材库参考图生图'
              }
              className="flex h-7 items-center justify-center gap-0.5 rounded border border-line bg-surface px-1 text-[10px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Icon name="refresh" className="h-3 w-3" />
              {keyframeButtonLabel}
            </button>
          </div>
          {keyframeEstimate !== undefined && (
            <p className="mt-1 text-center text-[9px] text-faint">
              预估 {keyframeEstimate} 积分
            </p>
          )}
        </div>

        <div role="cell" className="min-w-0 px-2 py-2.5">
          <textarea
            aria-label={`子分镜 ${subshot.number} 画面描述`}
            value={display.description}
            onChange={(event) =>
              updateField('description', event.target.value)
            }
            onBlur={() => void editor.flushNow()}
            readOnly={!allowEdit}
            rows={2}
            placeholder="描述画面动作与构图"
            className="h-[52px] w-full resize-none rounded border border-line bg-surface px-2 py-1.5 text-[11px] leading-4 text-ink placeholder:text-faint focus:border-accent read-only:bg-subtle/60 read-only:text-muted"
          />
          <details className="mt-1">
            <summary className="cursor-pointer select-none text-[10px] text-faint hover:text-ink">
              生图提示词
            </summary>
            <textarea
              aria-label={`子分镜 ${subshot.number} 生图提示词`}
              value={display.imagePrompt}
              onChange={(event) =>
                updateField('imagePrompt', event.target.value)
              }
              onBlur={() => void editor.flushNow()}
              readOnly={!allowEdit}
              rows={2}
              placeholder="用于首帧生成"
              className="mt-1 h-12 w-full resize-none rounded border border-line bg-surface px-2 py-1.5 text-[10px] leading-4 text-muted placeholder:text-faint focus:border-accent read-only:bg-subtle/60"
            />
            {references.length > 0 && (
              <div
                className="mt-1 flex flex-wrap gap-1"
                aria-label={`子分镜 ${subshot.number} 参考编号`}
              >
                {references.map((reference) => (
                  <button
                    key={reference.id}
                    type="button"
                    disabled={
                      !allowEdit ||
                      display.imagePrompt.includes(reference.alias)
                    }
                    onClick={() =>
                      updateField(
                        'imagePrompt',
                        `${display.imagePrompt}${display.imagePrompt ? ' ' : ''}${reference.alias}`,
                      )
                    }
                    className="rounded border border-line bg-surface px-1.5 py-0.5 text-[9px] text-muted hover:border-accent hover:text-accent disabled:cursor-default disabled:opacity-50"
                    title={`${reference.alias} · ${reference.role}`}
                  >
                    插入 {reference.alias}
                  </button>
                ))}
              </div>
            )}
          </details>
        </div>

        <div role="cell" className="min-w-0 px-2 py-2.5">
          <select
            aria-label={`子分镜 ${subshot.number} 台词类型`}
            value={display.dialogueType}
            disabled={!allowEdit}
            onChange={(event) =>
              updateField('dialogueType', event.target.value as DialogueType)
            }
            onBlur={() => void editor.flushNow()}
            className="h-7 w-full rounded border border-line bg-surface px-1.5 text-[10px] text-muted focus:border-accent disabled:bg-subtle"
          >
            <option value={DialogueType.none}>无</option>
            <option value={DialogueType.dialogue}>台词</option>
            <option value={DialogueType.narration}>旁白</option>
          </select>
          <textarea
            aria-label={`子分镜 ${subshot.number} 台词内容`}
            value={display.dialogue}
            onChange={(event) => updateField('dialogue', event.target.value)}
            onBlur={() => void editor.flushNow()}
            readOnly={!allowEdit}
            rows={2}
            placeholder="台词或旁白"
            className="mt-1.5 h-[54px] w-full resize-none rounded border border-line bg-surface px-2 py-1.5 text-[11px] leading-4 text-ink placeholder:text-faint focus:border-accent read-only:bg-subtle/60"
          />
          <div className="mt-1 text-right text-[10px] text-faint">
            {display.dialogue.length} 字
          </div>
        </div>

        <div role="cell" className="min-w-0 px-2 py-2.5">
          <CharacterSummary
            ids={display.characterIds ?? script.characterIds}
            characters={characters}
            mode={display.characterIds === null ? 'inherit' : 'override'}
            editable={allowEdit}
            editLabel={`编辑子分镜 ${subshot.number} 出场人物`}
            onEdit={() => setCharacterPickerOpen(true)}
            onRemove={(characterId) =>
              applyCharacters(
                (display.characterIds ?? script.characterIds).filter(
                  (id) => id !== characterId,
                ),
              )
            }
          />
        </div>

        <div role="cell" className="min-w-0 space-y-1 px-2 py-2.5">
          <SelectWithFallback
            label={`子分镜 ${subshot.number} 景别`}
            value={display.shotSize}
            options={SHOT_SIZES}
            disabled={!allowEdit}
            onChange={(value) => updateField('shotSize', value)}
            onBlurCommit={() => void editor.flushNow()}
          />
          <SelectWithFallback
            label={`子分镜 ${subshot.number} 机位`}
            value={display.cameraAngle}
            options={CAMERA_ANGLES}
            disabled={!allowEdit}
            onChange={(value) => updateField('cameraAngle', value)}
            onBlurCommit={() => void editor.flushNow()}
          />
          <div>
            <input
              aria-label={`子分镜 ${subshot.number} 运镜`}
              list={listId}
              value={display.cameraMove ?? ''}
              disabled={!allowEdit}
              onChange={(event) =>
                updateField('cameraMove', event.target.value || null)
              }
              onBlur={() => void editor.flushNow()}
              placeholder="运镜"
              className="h-7 w-full rounded border border-line bg-surface px-1.5 text-[11px] text-ink placeholder:text-faint focus:border-accent disabled:bg-subtle disabled:text-faint"
            />
            <datalist id={listId}>
              {CAMERA_MOVES.map((option) => (
                <option key={option} value={option} />
              ))}
            </datalist>
          </div>
          <SelectWithFallback
            label={`子分镜 ${subshot.number} 镜头类型`}
            value={display.shotType}
            options={SHOT_TYPES}
            disabled={!allowEdit}
            onChange={(value) => updateField('shotType', value)}
            onBlurCommit={() => void editor.flushNow()}
          />
        </div>

        <div role="cell" className="min-w-0 px-2 py-2.5">
          <StatusTriplet statuses={statuses} />
          <WarningList warnings={warnings} />
          {failedJob?.errorMessage && (
            <p className="mt-1.5 line-clamp-2 text-[10px] leading-4 text-danger">
              {failedJob.errorMessage}
            </p>
          )}
          <InlineSaveFeedback
            status={editor.status}
            message={editor.message}
            onDiscard={editor.discardDraft}
            onOverwrite={editor.overwriteLatest}
            onRetry={editor.retrySave}
          />
        </div>
      </div>
      {characterPickerOpen && (
        <CharacterPickerDialog
          title={`编辑子分镜 ${subshot.number} 出场人物`}
          characters={characters}
          selectedIds={display.characterIds ?? script.characterIds}
          allowInherit
          inherited={display.characterIds === null}
          pending={false}
          onClose={() => setCharacterPickerOpen(false)}
          onApply={applyCharacters}
          onInherit={() => applyCharacters(null)}
        />
      )}
    </div>
  );
}

export function ScriptRow({
  scene,
  script,
  characters,
  expanded,
  highlighted,
  subshots,
  subshotsLoading,
  subshotsError,
  disableEditing,
  saveDelayMs,
  jobs,
  jobTargets,
  lastGenerationWarnings,
  pendingKeys,
  referencesByTarget,
  keyframeEstimate,
  videoEstimate,
  onToggleExpand,
  onRetrySubshots,
  actions,
}: ScriptRowProps) {
  const [characterPickerOpen, setCharacterPickerOpen] = useState(false);
  const [characterPending, setCharacterPending] = useState(false);
  const scriptJobs = jobs.filter((job) =>
    jobBelongsToScript(job, jobTargets, script.id),
  );
  const statuses = deriveScriptStatuses(script, scriptJobs);
  const contentEditor = useScriptContentEditor({
    script,
    disabled: disableEditing || script.locked,
    delayMs: saveDelayMs,
    save: (payload) => actions.onSaveContent(script.id, payload),
  });
  const warnings = uniqueStrings([
    ...(script.warnings ?? []),
    ...referenceWarnings(script, characters, subshots),
    ...lastGenerationWarnings,
    ...scriptJobs.flatMap((job) => job.warnings ?? []),
  ]);
  const latestScriptJob = [...scriptJobs].sort((left, right) =>
    right.createdAt.localeCompare(left.createdAt),
  )[0];
  const failedJob =
    latestScriptJob?.state === JobState.failed ? latestScriptJob : null;
  const videoUrl = toApiAssetUrl(
    script.currentVideoVersionId
      ? `/asset-versions/${encodeURIComponent(script.currentVideoVersionId)}/content`
      : null,
  );
  const missingPortrait = (script.characterIds ?? []).some((id) => {
    const character = characters.find((item) => item.id === id);
    return !character || !character.currentVersionId;
  });
  const lockPending = pendingKeys.has(`lock:${script.id}`);
  const splitPending = pendingKeys.has(`split:${script.id}`);
  const videoPending = pendingKeys.has(`video:${script.id}`);
  const canEdit = !disableEditing && !script.locked;

  async function prepareLatestScript(): Promise<StoryboardScript | null> {
    if (script.locked || disableEditing) {
      return script;
    }
    const result = await contentEditor.flushNow();
    return result.ok ? result.value : null;
  }

  async function handleOpenSplit(): Promise<void> {
    if (!canEdit || splitPending) {
      return;
    }
    const latest = await prepareLatestScript();
    if (latest) {
      actions.onOpenSplit(latest);
    }
  }

  async function handleGenerateVideo(): Promise<void> {
    if (disableEditing || videoPending) {
      return;
    }
    const latest = await prepareLatestScript();
    if (latest) {
      await actions.onGenerateVideo(latest);
    }
  }

  async function handleLockToggle(): Promise<void> {
    if (lockPending || disableEditing) {
      return;
    }
    if (script.locked) {
      actions.onRequestUnlock(script);
      return;
    }
    const latest = await prepareLatestScript();
    if (latest) {
      await actions.onLock(latest);
    }
  }

  async function handleAddSubshot(): Promise<void> {
    if (!canEdit) {
      return;
    }
    const latest = await prepareLatestScript();
    if (latest) {
      await actions.onAddSubshot(latest);
    }
  }

  async function handleApplyCharacters(characterIds: string[]): Promise<void> {
    if (!canEdit || characterPending) {
      return;
    }
    const latest = await prepareLatestScript();
    if (!latest) {
      return;
    }
    setCharacterPending(true);
    try {
      const saved = await actions.onSaveScriptCharacters(latest, characterIds);
      if (saved) {
        setCharacterPickerOpen(false);
      }
    } finally {
      setCharacterPending(false);
    }
  }

  return (
    <div
      id={`script-row-${script.id}`}
      aria-current={highlighted ? 'true' : undefined}
      className={`border-b border-line ${
        highlighted ? 'bg-accent-soft/25' : 'bg-surface'
      }`}
    >
      <div
        role="row"
        className={`${SCRIPT_GRID_CLASS} ${
          highlighted ? 'ring-1 ring-inset ring-accent/40' : ''
        }`}
      >
        <div role="cell" className="min-w-0 px-2.5 py-3">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onToggleExpand}
              aria-expanded={expanded}
              aria-controls={`subshots-${script.id}`}
              aria-label={`${expanded ? '收起' : '展开'}脚本 ${script.number} 子分镜`}
              className="rounded p-1 text-faint hover:bg-subtle hover:text-ink"
            >
              <Icon
                name="chevron-right"
                className={`h-3.5 w-3.5 transition-transform ${
                  expanded ? 'rotate-90' : ''
                }`}
              />
            </button>
            <span className="text-sm font-semibold tabular-nums text-ink">
              {String(script.number).padStart(2, '0')}
            </span>
            {script.locked && (
              <span className="rounded bg-accent-soft px-1 py-0.5 text-[9px] font-medium text-accent">
                锁
              </span>
            )}
          </div>
          <div className="mt-1 text-[10px] text-faint">
            全局 {scriptLabel(scene.number, script.number)}
          </div>
          <div className="mt-1.5">
            <SaveIndicator
              status={contentEditor.status}
              message={contentEditor.message}
            />
          </div>
        </div>

        <div role="cell" className="min-w-0 px-2.5 py-3">
          <textarea
            aria-label={`脚本 ${script.number} 内容`}
            value={contentEditor.value}
            onChange={(event) => contentEditor.setValue(event.target.value)}
            onBlur={() => void contentEditor.flushNow()}
            onKeyDown={(event) => {
              if (
                (event.metaKey || event.ctrlKey) &&
                event.key === 'Enter'
              ) {
                event.preventDefault();
                if (!expanded) {
                  onToggleExpand();
                }
              }
            }}
            readOnly={!canEdit}
            rows={3}
            placeholder="填写分镜脚本内容"
            className="min-h-[72px] w-full resize-y rounded border border-line bg-surface px-2.5 py-2 text-xs leading-5 text-ink placeholder:text-faint focus:border-accent read-only:bg-subtle/60 read-only:text-muted"
          />
          <InlineSaveFeedback
            status={contentEditor.status}
            message={contentEditor.message}
            onDiscard={contentEditor.discardDraft}
            onOverwrite={contentEditor.overwriteLatest}
            onRetry={contentEditor.retrySave}
          />
        </div>

        <div role="cell" className="min-w-0 px-2.5 py-3">
          <CharacterSummary
            ids={script.characterIds}
            characters={characters}
            mode={null}
            editable={canEdit}
            pending={characterPending}
            editLabel={`编辑脚本 ${script.number} 出场人物`}
            onEdit={() => setCharacterPickerOpen(true)}
            onRemove={(characterId) =>
              void handleApplyCharacters(
                script.characterIds.filter((id) => id !== characterId),
              )
            }
          />
          {missingPortrait && (
            <p className="mt-1.5 text-[10px] leading-4 text-warning">
              人物缺少定妆图，不阻断生成
            </p>
          )}
        </div>

        <div role="cell" className="min-w-0 px-2.5 py-3">
          <button
            type="button"
            onClick={onToggleExpand}
            className="text-left text-[11px] leading-4 text-muted hover:text-ink"
          >
            <span className="block font-medium text-ink">
              {script.subshotCount} 镜
            </span>
            <span className="mt-0.5 block">
              {formatDuration(script.totalDuration)}
            </span>
            {script.targetDuration !== null && (
              <span className="mt-0.5 block text-[10px] text-faint">
                目标 {formatDuration(script.targetDuration)}
              </span>
            )}
          </button>
        </div>

        <div role="cell" className="min-w-0 px-2.5 py-3">
          <StatusTriplet statuses={statuses} />
          <WarningList warnings={warnings} />
          {failedJob?.errorMessage && (
            <p className="mt-1.5 line-clamp-2 text-[10px] leading-4 text-danger">
              {failedJob.errorMessage}
            </p>
          )}
        </div>

        <div role="cell" className="min-w-0 px-2.5 py-3">
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => void handleOpenSplit()}
              disabled={!canEdit || splitPending}
              title={
                script.locked
                  ? '脚本已锁定，请先解锁'
                  : disableEditing
                    ? '场次确认后才能拆分'
                    : '拆分或追加子分镜'
              }
              className="h-7 rounded border border-line bg-surface px-2 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              {splitPending ? '提交中' : '拆分'}
            </button>
            <button
              type="button"
              onClick={() => void handleGenerateVideo()}
              disabled={disableEditing || videoPending}
              title="缺参考只提示，时间轴与引用由服务端校验"
              className="flex h-7 items-center gap-1 rounded bg-accent px-2 text-[11px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Icon name="video" className="h-3.5 w-3.5" />
              {videoPending ? '提交中' : '生成视频'}
            </button>
            <button
              type="button"
              onClick={() => void handleLockToggle()}
              disabled={disableEditing || lockPending}
              title={
                script.locked ? '解锁前会二次确认' : '锁定后禁止拆分与重抽'
              }
              className="h-7 rounded border border-line bg-surface px-2 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              {lockPending ? '处理中' : script.locked ? '解锁' : '锁定'}
            </button>
          </div>
          {videoEstimate !== undefined && (
            <p className="mt-1 text-[10px] text-faint">
              生成视频预估 {videoEstimate} 积分
            </p>
          )}
          {videoUrl && (
            <a
              href={videoUrl}
              target="_blank"
              rel="noreferrer"
              className="mt-1.5 inline-flex items-center gap-1 text-[10px] text-accent hover:underline"
            >
              <Icon name="video" className="h-3.5 w-3.5" />
              查看当前视频
            </a>
          )}
        </div>
      </div>

      {expanded && (
        <ExpandedSubshots
          scene={scene}
          script={script}
          subshots={subshots}
          loading={subshotsLoading}
          error={subshotsError}
          characters={characters}
          disableEditing={disableEditing}
          saveDelayMs={saveDelayMs}
          jobs={jobs}
          jobTargets={jobTargets}
          pendingKeys={pendingKeys}
          referencesByTarget={referencesByTarget}
          keyframeEstimate={keyframeEstimate}
          onRetrySubshots={onRetrySubshots}
          onOpenSplit={() => void handleOpenSplit()}
          onAddSubshot={handleAddSubshot}
          actions={actions}
        />
      )}
      {characterPickerOpen && (
        <CharacterPickerDialog
          title={`编辑脚本 ${script.number} 出场人物`}
          characters={characters}
          selectedIds={script.characterIds}
          allowInherit={false}
          inherited={false}
          pending={characterPending}
          onClose={() => setCharacterPickerOpen(false)}
          onApply={(characterIds) => void handleApplyCharacters(characterIds)}
        />
      )}
    </div>
  );
}
