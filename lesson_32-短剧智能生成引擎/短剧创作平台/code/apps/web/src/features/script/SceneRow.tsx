import { useEffect, useRef, useState } from 'react';

import { ApiError, apiRequest } from '@/shared/api/client';
import {
  shouldDiscardIdempotencyKey,
  useStableIdempotencyKey,
} from '@/shared/api/idempotency';
import { usePointEstimates } from '@/shared/costs/queries';
import { ErrorCode } from '@/shared/contracts';

import { ConfirmDialog } from './ConfirmDialog';
import {
  extractJobId,
  getErrorMessage,
  getJobIdentifier,
  isSceneRecord,
} from './api';
import {
  useConfirmScene,
  useDeleteScene,
  useGenerateScripts,
  useRegenerateScene,
  useUnlockScene,
  useUpdateScene,
} from './queries';

import type { Scene, ScenePatch } from '@/shared/contracts';
import type {
  SceneRegenerateData,
  SceneRegenerateImpact,
} from './api';

interface SceneDraft {
  number: string;
  title: string;
  location: string;
  characters: string;
  conflict: string;
  summary: string;
}

type SaveStatus = 'idle' | 'dirty' | 'invalid' | 'saving' | 'saved' | 'error';

interface RowError {
  message: string;
  conflict: boolean;
}

function sameStrings(left: string[], right: string[]): boolean {
  return (
    left.length === right.length &&
    left.every((value, index) => value === right[index])
  );
}

function charactersToText(characters: string[]): string {
  return characters.join('、');
}

function parseCharacters(value: string): string[] {
  const result: string[] = [];
  for (const part of value.split(/[、,，\n]+/)) {
    const trimmed = part.trim();
    if (trimmed && !result.includes(trimmed)) {
      result.push(trimmed);
    }
  }
  return result;
}

function draftFromScene(scene: Scene): SceneDraft {
  return {
    number: String(scene.number),
    title: scene.title,
    location: scene.location ?? '',
    characters: charactersToText(scene.characters),
    conflict: scene.conflict,
    summary: scene.summary,
  };
}

function buildPatch(
  scene: Scene,
  draft: SceneDraft,
): { payload: ScenePatch | null; validationError: string | null } {
  const changes: Omit<ScenePatch, 'revision'> = {};
  const numberText = draft.number.trim();

  if (numberText !== String(scene.number)) {
    if (!/^\d+$/.test(numberText)) {
      return {
        payload: null,
        validationError: '场次号必须是大于等于 1 的整数。',
      };
    }
    const nextNumber = Number(numberText);
    if (!Number.isSafeInteger(nextNumber) || nextNumber < 1) {
      return {
        payload: null,
        validationError: '场次号必须是大于等于 1 的整数。',
      };
    }
    changes.number = nextNumber;
  }

  if (draft.title !== scene.title) {
    changes.title = draft.title;
  }

  const nextLocation = draft.location.trim() ? draft.location : null;
  if (nextLocation !== scene.location) {
    changes.location = nextLocation;
  }

  const nextCharacters = parseCharacters(draft.characters);
  if (!sameStrings(nextCharacters, scene.characters)) {
    changes.characters = nextCharacters;
  }

  if (draft.conflict !== scene.conflict) {
    changes.conflict = draft.conflict;
  }
  if (draft.summary !== scene.summary) {
    changes.summary = draft.summary;
  }

  if (Object.keys(changes).length === 0) {
    return { payload: null, validationError: null };
  }
  return {
    payload: { ...changes, revision: scene.revision },
    validationError: null,
  };
}

function impactFromRegenerate(
  data: SceneRegenerateData,
): SceneRegenerateImpact {
  return {
    scriptCount: data.impact?.scriptCount ?? data.scriptCount ?? 0,
    subshotCount: data.impact?.subshotCount ?? data.subshotCount ?? 0,
    keyframeCount: data.impact?.keyframeCount ?? data.keyframeCount ?? 0,
    videoCount: data.impact?.videoCount ?? data.videoCount ?? 0,
  };
}

const CELL_INPUT_CLASS =
  'h-8 w-full min-w-0 rounded border border-transparent bg-transparent px-2 text-[12px] text-ink placeholder:text-faint hover:border-line focus:border-accent focus:bg-surface disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted';
const CELL_TEXTAREA_CLASS =
  'block min-h-[54px] w-full min-w-0 resize-y rounded border border-transparent bg-transparent px-2 py-1.5 text-[12px] leading-5 text-ink placeholder:text-faint hover:border-line focus:border-accent focus:bg-surface disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted';
const COMPACT_BUTTON_CLASS =
  'h-7 rounded border border-line bg-surface px-2 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-40';
const COMPACT_ICON_BUTTON_CLASS =
  'flex h-7 w-7 items-center justify-center rounded border border-line bg-surface text-[12px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-40';
const DANGER_BUTTON_CLASS =
  'h-7 rounded border border-danger/30 bg-surface px-2 text-[11px] text-danger hover:bg-danger/5 disabled:cursor-not-allowed disabled:opacity-40';

interface SceneRowProps {
  scene: Scene;
  index: number;
  total: number;
  projectId: string;
  reorderPending: boolean;
  autoFocusTitle: boolean;
  onMove: (sceneId: string, direction: -1 | 1) => void;
  onRefreshScenes: () => Promise<unknown>;
  onBusyChange: (sceneId: string, busy: boolean) => void;
  onAutoFocusHandled: () => void;
  onTrackJob: (jobId: string, label: string) => void;
  highlighted?: boolean;
}

export function SceneRow({
  scene,
  index,
  total,
  projectId,
  reorderPending,
  autoFocusTitle,
  onMove,
  onRefreshScenes,
  onBusyChange,
  onAutoFocusHandled,
  onTrackJob,
  highlighted = false,
}: SceneRowProps) {
  const [draft, setDraft] = useState<SceneDraft>(() => draftFromScene(scene));
  const [status, setStatus] = useState<SaveStatus>('idle');
  const [saving, setSaving] = useState(false);
  const [savePaused, setSavePaused] = useState(false);
  const [saveError, setSaveError] = useState<RowError | null>(null);
  const [conflictScene, setConflictScene] = useState<Scene | null>(null);
  const [actionError, setActionError] = useState<RowError | null>(null);
  const [unlockOpen, setUnlockOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [regeneratePreview, setRegeneratePreview] =
    useState<SceneRegenerateData | null>(null);
  const actionKeys = useStableIdempotencyKey(`scene-${scene.id}`);
  const pointEstimates = usePointEstimates();
  const scriptEstimate = pointEstimates.data?.['script.generate'];

  const titleInputRef = useRef<HTMLInputElement>(null);
  const draftRef = useRef(draft);
  const sceneRef = useRef(scene);
  const baselineRef = useRef(scene);
  const pendingSaveRef = useRef<{
    sceneId: string;
    payload: ScenePatch;
  } | null>(null);

  const { mutateAsync: saveScene } = useUpdateScene(projectId);
  const confirmMutation = useConfirmScene(projectId);
  const unlockMutation = useUnlockScene(projectId);
  const deleteMutation = useDeleteScene(projectId);
  const regenerateMutation = useRegenerateScene(scene.id);
  const generateScriptsMutation = useGenerateScripts(projectId);

  const patchResult = buildPatch(scene, draft);
  const rowBusy =
    saving || Boolean(patchResult.payload) || Boolean(patchResult.validationError);
  const anyActionPending =
    confirmMutation.isPending ||
    unlockMutation.isPending ||
    deleteMutation.isPending ||
    regenerateMutation.isPending ||
    generateScriptsMutation.isPending;
  const actionLocked = anyActionPending || reorderPending;

  useEffect(() => {
    draftRef.current = draft;
  }, [draft]);

  useEffect(() => {
    sceneRef.current = scene;
    const previous = baselineRef.current;
    if (previous.id !== scene.id) {
      baselineRef.current = scene;
      setDraft(draftFromScene(scene));
      setStatus('idle');
      setSaveError(null);
      setActionError(null);
      setSavePaused(false);
      setConflictScene(null);
      return;
    }
    if (previous.revision === scene.revision) {
      return;
    }
    baselineRef.current = scene;
    const previousPatch = buildPatch(previous, draftRef.current);
    const hadLocalChanges = Boolean(
      previousPatch.payload || previousPatch.validationError,
    );
    if (!hadLocalChanges) {
      setDraft(draftFromScene(scene));
      setStatus('idle');
      setSaveError(null);
      setSavePaused(false);
      setConflictScene(null);
    }
  }, [scene]);

  useEffect(() => {
    onBusyChange(scene.id, rowBusy);
    return () => onBusyChange(scene.id, false);
  }, [onBusyChange, rowBusy, scene.id]);

  useEffect(() => {
    if (!autoFocusTitle) {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      titleInputRef.current?.focus();
      onAutoFocusHandled();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [autoFocusTitle, onAutoFocusHandled]);

  useEffect(() => {
    if (scene.confirmed || savePaused || saving) {
      return;
    }
    const nextPatch = buildPatch(scene, draft);
    if (nextPatch.validationError) {
      setStatus('invalid');
      return;
    }
    if (!nextPatch.payload) {
      pendingSaveRef.current = null;
      return;
    }

    const payload = nextPatch.payload;
    pendingSaveRef.current = { sceneId: scene.id, payload };
    const timer = window.setTimeout(() => {
      pendingSaveRef.current = null;
      setSaving(true);
      setStatus('saving');
      setSaveError(null);
      void saveScene({ sceneId: scene.id, payload })
        .then((updated) => {
          const remaining = buildPatch(updated, draftRef.current);
          if (remaining.payload || remaining.validationError) {
            setStatus('dirty');
            return;
          }
          pendingSaveRef.current = null;
          setDraft(draftFromScene(updated));
          setStatus('saved');
        })
        .catch((error: unknown) => {
          const conflict =
            error instanceof ApiError &&
            (error.status === 409 || error.code === ErrorCode.REVISION_CONFLICT);
          if (
            conflict &&
            error instanceof ApiError &&
            error.current &&
            isSceneRecord(error.current)
          ) {
            setConflictScene(error.current);
          }
          setSaveError({
            message: getErrorMessage(
              error,
              '场次保存失败，请检查网络后重试。',
            ),
            conflict,
          });
          pendingSaveRef.current = null;
          setSavePaused(true);
          setStatus('error');
        })
        .finally(() => {
          setSaving(false);
        });
    }, 600);

    return () => window.clearTimeout(timer);
  }, [draft, savePaused, saveScene, saving, scene]);

  useEffect(() => {
    const flushPendingSave = () => {
      const pending = pendingSaveRef.current;
      if (!pending) {
        return;
      }
      pendingSaveRef.current = null;
      // 页面刷新或组件卸载时用 keepalive 提交最后一次草稿，失败时下次进入仍可重新编辑。
      void apiRequest(`/scenes/${encodeURIComponent(pending.sceneId)}`, {
        method: 'PATCH',
        body: JSON.stringify(pending.payload),
        keepalive: true,
      }).catch(() => undefined);
    };
    window.addEventListener('pagehide', flushPendingSave);
    return () => {
      window.removeEventListener('pagehide', flushPendingSave);
      flushPendingSave();
    };
  }, []);

  function updateField<K extends keyof SceneDraft>(
    field: K,
    value: SceneDraft[K],
  ) {
    setDraft((current) => ({ ...current, [field]: value }));
    if (!scene.confirmed) {
      setStatus((current) => (current === 'error' ? current : 'dirty'));
    }
  }

  function captureActionError(error: unknown, fallback: string) {
    const conflict =
      error instanceof ApiError &&
      (error.status === 409 || error.code === ErrorCode.REVISION_CONFLICT);
    setActionError({
      message: getErrorMessage(error, fallback),
      conflict,
    });
  }

  async function handleConfirm() {
    if (scene.confirmed || rowBusy) {
      return;
    }
    setActionError(null);
    try {
      const keyScope = 'confirm';
      const data = await confirmMutation.mutateAsync({
        sceneId: scene.id,
        revision: scene.revision,
        idempotencyKey: actionKeys.getKey(
          keyScope,
          `${scene.id}:${scene.revision}`,
        ),
      });
      actionKeys.clear(keyScope);
      const jobId = extractJobId(data);
      if (jobId) {
        onTrackJob(jobId, '归纳角色');
      }
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        actionKeys.clear('confirm');
      }
      captureActionError(error, '场次确认失败，请稍后重试。');
    }
  }

  async function handleUnlock() {
    setActionError(null);
    try {
      await unlockMutation.mutateAsync({
        sceneId: scene.id,
        revision: scene.revision,
      });
      setUnlockOpen(false);
    } catch (error) {
      setUnlockOpen(false);
      captureActionError(error, '场次解锁失败，请重新读取后重试。');
    }
  }

  async function handleDelete() {
    setActionError(null);
    try {
      await deleteMutation.mutateAsync({
        sceneId: scene.id,
        revision: scene.revision,
      });
      setDeleteOpen(false);
    } catch (error) {
      setDeleteOpen(false);
      captureActionError(error, '场次删除失败，请重新读取后重试。');
    }
  }

  async function handleGenerateScripts() {
    if (!scene.confirmed) {
      return;
    }
    setActionError(null);
    try {
      const keyScope = `script-generate:${scene.id}`;
      const job = await generateScriptsMutation.mutateAsync({
        sceneId: scene.id,
        revision: scene.revision,
        idempotencyKey: actionKeys.getKey(
          keyScope,
          `${scene.id}:${scene.revision}`,
        ),
      });
      actionKeys.clear(keyScope);
      onTrackJob(getJobIdentifier(job), '生成分镜脚本');
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        actionKeys.clear(`script-generate:${scene.id}`);
      }
      captureActionError(error, '分镜脚本生成任务未创建，请稍后重试。');
    }
  }

  async function handleRegeneratePreview() {
    if (rowBusy) {
      return;
    }
    setActionError(null);
    try {
      const keyScope = `regenerate-preview:${scene.id}`;
      const data = await regenerateMutation.mutateAsync({
        payload: { revision: scene.revision, confirm: false },
        idempotencyKey: actionKeys.getKey(
          keyScope,
          `${scene.id}:${scene.revision}:preview`,
        ),
      });
      actionKeys.clear(keyScope);
      if (data.requiresConfirmation) {
        setRegeneratePreview(data);
        return;
      }
      const jobId = extractJobId(data);
      if (jobId) {
        onTrackJob(jobId, '重新生成场次');
      }
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        actionKeys.clear(`regenerate-preview:${scene.id}`);
      }
      captureActionError(error, '重新生成场次的影响范围读取失败，请稍后重试。');
    }
  }

  async function handleRegenerateConfirm() {
    setActionError(null);
    try {
      const keyScope = `regenerate:${scene.id}`;
      const data = await regenerateMutation.mutateAsync({
        payload: { revision: sceneRef.current.revision, confirm: true },
        idempotencyKey: actionKeys.getKey(
          keyScope,
          `${scene.id}:${sceneRef.current.revision}:confirm`,
        ),
      });
      actionKeys.clear(keyScope);
      const jobId = extractJobId(data);
      if (jobId) {
        onTrackJob(jobId, '重新生成场次');
      }
      setRegeneratePreview(null);
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        actionKeys.clear(`regenerate:${scene.id}`);
      }
      setRegeneratePreview(null);
      captureActionError(error, '场次重新生成任务未创建，请重新读取后重试。');
    }
  }

  function handleLoadLatest() {
    const latest = conflictScene ?? sceneRef.current;
    setDraft(draftFromScene(latest));
    setSaveError(null);
    setConflictScene(null);
    setSavePaused(false);
    setStatus('idle');
  }

  function handleRetrySave() {
    setSaveError(null);
    setConflictScene(null);
    setSavePaused(false);
    setStatus('dirty');
  }

  const fieldsDisabled = scene.confirmed || confirmMutation.isPending;
  const saveTone = scene.confirmed
    ? 'bg-faint'
    : saving
      ? 'animate-pulse bg-accent'
      : saveError
        ? 'bg-danger'
        : patchResult.validationError
          ? 'bg-warning'
          : rowBusy
            ? 'bg-warning'
            : 'bg-success';
  const saveLabel = scene.confirmed
    ? '已锁定'
    : saving
      ? '保存中'
      : saveError
        ? '保存失败'
        : patchResult.validationError
          ? '待修正'
          : rowBusy
            ? '未保存'
            : status === 'saved'
              ? '已保存'
              : '已同步';

  const previewImpact = regeneratePreview
    ? impactFromRegenerate(regeneratePreview)
    : null;
  const showErrorRow = Boolean(
    patchResult.validationError || saveError || actionError,
  );

  return (
    <>
      <tr
        id={`scene-row-${scene.id}`}
        data-testid={`scene-row-${scene.id}`}
        className={
          highlighted
            ? 'bg-accent-soft/40 ring-2 ring-inset ring-accent/25'
            : scene.confirmed
              ? 'bg-subtle/35'
              : 'bg-surface'
        }
      >
        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <input
            type="number"
            min={1}
            step={1}
            inputMode="numeric"
            aria-label="场次号"
            value={draft.number}
            disabled={fieldsDisabled}
            onChange={(event) => updateField('number', event.target.value)}
            className="h-8 w-16 rounded border border-transparent bg-transparent px-2 text-center text-[12px] font-medium tabular-nums text-ink hover:border-line focus:border-accent focus:bg-surface disabled:cursor-not-allowed disabled:text-muted"
          />
          <div
            aria-live="polite"
            data-testid={`scene-save-status-${scene.id}`}
            className="mt-1 flex items-center gap-1 text-[10px] text-faint"
          >
            <span className={`h-1.5 w-1.5 rounded-full ${saveTone}`} />
            <span>{saveLabel}</span>
          </div>
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <input
            ref={titleInputRef}
            type="text"
            aria-label="场次标题"
            value={draft.title}
            maxLength={200}
            disabled={fieldsDisabled}
            placeholder="填写标题"
            onChange={(event) => updateField('title', event.target.value)}
            className={CELL_INPUT_CLASS}
          />
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <input
            type="text"
            aria-label="地点"
            value={draft.location}
            maxLength={200}
            disabled={fieldsDisabled}
            placeholder="未指定"
            onChange={(event) => updateField('location', event.target.value)}
            className={CELL_INPUT_CLASS}
          />
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <input
            type="text"
            aria-label="出场人物"
            value={draft.characters}
            disabled={fieldsDisabled}
            placeholder="用顿号或逗号分隔"
            onChange={(event) =>
              updateField('characters', event.target.value)
            }
            className={CELL_INPUT_CLASS}
          />
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <textarea
            aria-label="冲突"
            value={draft.conflict}
            rows={2}
            disabled={fieldsDisabled}
            placeholder="本场核心冲突"
            onChange={(event) => updateField('conflict', event.target.value)}
            className={CELL_TEXTAREA_CLASS}
          />
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <textarea
            aria-label="梗概"
            value={draft.summary}
            rows={2}
            disabled={fieldsDisabled}
            placeholder="剧情梗概"
            onChange={(event) => updateField('summary', event.target.value)}
            className={CELL_TEXTAREA_CLASS}
          />
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <span
            className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
              scene.confirmed
                ? 'bg-success/10 text-success'
                : 'bg-subtle text-muted'
            }`}
          >
            {scene.confirmed ? '已确认' : '待确认'}
          </span>
          <div className="mt-2">
            {scene.confirmed ? (
              <>
                <button
                  type="button"
                  onClick={() => void handleGenerateScripts()}
                  disabled={anyActionPending || reorderPending}
                  className={COMPACT_BUTTON_CLASS}
                >
                  {generateScriptsMutation.isPending ? '提交中' : '生成分镜'}
                </button>
                {scriptEstimate !== undefined && (
                  <p className="mt-1 text-[10px] text-faint">
                    预估 {scriptEstimate} 积分
                  </p>
                )}
              </>
            ) : (
              <span title="先确认剧本场次" className="block">
                <button
                  type="button"
                  disabled
                  className={`${COMPACT_BUTTON_CLASS} w-full`}
                >
                  生成分镜
                </button>
              </span>
            )}
          </div>
        </td>

        <td className="border-b border-line px-2.5 py-2.5 align-top">
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              aria-label="上移场次"
              title={
                scene.confirmed ? '先解锁场次' : index === 0 ? '已是第一场' : '上移'
              }
              disabled={
                scene.confirmed ||
                index === 0 ||
                actionLocked ||
                rowBusy
              }
              onClick={() => onMove(scene.id, -1)}
              className={COMPACT_ICON_BUTTON_CLASS}
            >
              ↑
            </button>
            <button
              type="button"
              aria-label="下移场次"
              title={
                scene.confirmed
                  ? '先解锁场次'
                  : index === total - 1
                    ? '已是最后一场'
                    : '下移'
              }
              disabled={
                scene.confirmed ||
                index === total - 1 ||
                actionLocked ||
                rowBusy
              }
              onClick={() => onMove(scene.id, 1)}
              className={COMPACT_ICON_BUTTON_CLASS}
            >
              ↓
            </button>
            <button
              type="button"
              onClick={() => void handleRegeneratePreview()}
              disabled={actionLocked || rowBusy}
              className={COMPACT_BUTTON_CLASS}
            >
              {regenerateMutation.isPending ? '处理中' : '重生成'}
            </button>
            {scene.confirmed ? (
              <button
                type="button"
                onClick={() => setUnlockOpen(true)}
                disabled={actionLocked}
                className={COMPACT_BUTTON_CLASS}
              >
                解锁场次
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleConfirm()}
                disabled={rowBusy || actionLocked}
                title={rowBusy ? '等待场次保存完成后再确认' : undefined}
                className={COMPACT_BUTTON_CLASS}
              >
                {confirmMutation.isPending ? '确认中' : '确认场次'}
              </button>
            )}
            <button
              type="button"
              onClick={() => setDeleteOpen(true)}
              disabled={scene.confirmed || rowBusy || actionLocked}
              title={scene.confirmed ? '先解锁场次' : undefined}
              className={DANGER_BUTTON_CLASS}
            >
              删除
            </button>
          </div>
        </td>
      </tr>

      {showErrorRow && (
        <tr>
          <td
            colSpan={8}
            className="border-b border-line bg-danger/[0.025] px-3 py-2"
          >
            <div className="space-y-1.5">
              {patchResult.validationError && (
                <p role="alert" className="text-xs leading-5 text-warning">
                  {patchResult.validationError}
                </p>
              )}
              {saveError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 text-xs leading-5 text-danger"
                >
                  <span>{saveError.message}</span>
                  <span className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={handleLoadLatest}
                      className="rounded border border-line bg-surface px-2 py-1 text-[11px] text-muted hover:text-ink"
                    >
                      载入最新版本
                    </button>
                    <button
                      type="button"
                      onClick={handleRetrySave}
                      className="rounded border border-line bg-surface px-2 py-1 text-[11px] text-muted hover:text-ink"
                    >
                      {saveError.conflict ? '保留草稿并重试' : '重试保存'}
                    </button>
                  </span>
                </div>
              )}
              {actionError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 text-xs leading-5 text-danger"
                >
                  <span>{actionError.message}</span>
                  <button
                    type="button"
                    onClick={() => void onRefreshScenes()}
                    className="rounded border border-line bg-surface px-2 py-1 text-[11px] text-muted hover:text-ink"
                  >
                    重新读取场次
                  </button>
                </div>
              )}
            </div>
          </td>
        </tr>
      )}

      {unlockOpen && (
        <ConfirmDialog
          title="解锁场次"
          description="解锁后可修改场次结构。已生成的脚本与产物不会自动删除。"
          confirmLabel="解锁"
          pending={unlockMutation.isPending}
          onConfirm={() => void handleUnlock()}
          onClose={() => setUnlockOpen(false)}
        />
      )}

      {deleteOpen && (
        <ConfirmDialog
          title="删除场次"
          description={`删除第 ${scene.number} 场「${
            scene.title || '未命名场次'
          }」？该场次下的脚本、子分镜、关键帧与视频会一并移除，操作无法撤销。`}
          confirmLabel="确认删除"
          pending={deleteMutation.isPending}
          danger
          onConfirm={() => void handleDelete()}
          onClose={() => setDeleteOpen(false)}
        />
      )}

      {regeneratePreview && previewImpact && (
        <ConfirmDialog
          title="重新生成场次"
          description={
            <div className="space-y-2">
              <p>
                重新生成会覆盖本场字段，并作废以下下游产物：
              </p>
              <dl className="grid grid-cols-4 gap-2 rounded border border-line bg-subtle/50 p-3 text-center">
                <div>
                  <dt className="text-[10px] text-faint">脚本</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {previewImpact.scriptCount}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-faint">子分镜</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {previewImpact.subshotCount}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-faint">关键帧</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {previewImpact.keyframeCount}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-faint">视频</dt>
                  <dd className="mt-0.5 text-sm font-medium tabular-nums">
                    {previewImpact.videoCount}
                  </dd>
                </div>
              </dl>
            </div>
          }
          confirmLabel="确认重新生成"
          pending={regenerateMutation.isPending}
          danger
          onConfirm={() => void handleRegenerateConfirm()}
          onClose={() => setRegeneratePreview(null)}
        />
      )}
    </>
  );
}
