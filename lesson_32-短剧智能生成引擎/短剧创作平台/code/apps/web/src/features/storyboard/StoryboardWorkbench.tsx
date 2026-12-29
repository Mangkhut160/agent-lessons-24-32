import { useQueries, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

import { useProjectAssets } from '@/features/assets/queries';
import {
  shouldDiscardIdempotencyKey,
  useStableIdempotencyKey,
} from '@/shared/api/idempotency';
import { Icon } from '@/shared/components/Icon';
import { usePointEstimates } from '@/shared/costs/queries';
import { flushRegisteredEditors } from '@/shared/editorFlushRegistry';
import { isActiveJob, useProjectJobs } from '@/shared/jobs/queries';

import { listScriptSubshots } from './api';
import {
  deriveJobTargets,
  filterScripts,
  formatStoryboardError,
  formatTimeRange,
  isRevisionConflict,
  parseDroppedAsset,
} from './logic';
import {
  invalidateStoryboardQueries,
  storyboardQueryKeys,
  useAttachKeyframeReference,
  useCreateSubshot,
  useGenerateKeyframe,
  useGenerateScripts,
  useGenerateVideo,
  usePatchScript,
  usePatchSubshot,
  useSceneScripts,
  useSetScriptLock,
  useSplitScript,
  useStoryboardCharacters,
  useStoryboardReferences,
  useStoryboardScenes,
} from './queries';
import {
  AssetPickerDialog,
  GenerateScriptDialog,
  KeyframeGenerateDialog,
  SplitScriptDialog,
  UnlockScriptDialog,
} from './StoryboardDialogs';
import {
  ScriptRow,
  StoryboardTableHeader,
  STORYBOARD_MIN_WIDTH,
} from './StoryboardRows';

import type { ScriptRowActions } from './StoryboardRows';
import type {
  DroppedStoryboardAsset,
  KeyframeDropMode,
  KeyframeGenerateInput,
  ScriptFilter,
  ScriptGenerateRequest,
  ScriptSplitRequest,
  StoryboardErrorView,
  StoryboardJob,
  StoryboardJobTarget,
  StoryboardJobTargets,
  StoryboardScene,
  StoryboardScript,
  StoryboardSubshot,
} from './types';
import { EMPTY_SUBSHOT_CREATE } from './types';
import type { Asset, Reference } from '@/shared/contracts';

const FILTERS: Array<{ value: ScriptFilter; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'pending', label: '待拆分' },
  { value: 'warning', label: '待修正' },
  { value: 'locked', label: '已锁定' },
  { value: 'video', label: '有视频' },
];

type NoticeTone = 'info' | 'success' | 'warning' | 'danger';

interface Notice {
  id: number;
  tone: NoticeTone;
  title: string;
  message?: string;
  details?: string[];
}

type NoticeInput = Omit<Notice, 'id'>;

const NOTICE_CLASS: Record<NoticeTone, string> = {
  info: 'border-info/25 bg-info/5 text-info',
  success: 'border-success/25 bg-success/5 text-success',
  warning: 'border-warning/30 bg-warning/5 text-warning',
  danger: 'border-danger/30 bg-danger/5 text-danger',
};

const JOB_TARGET_KINDS = new Set([
  'script.generate',
  'script.split',
  'keyframe.generate',
  'video.generate',
]);

const IMAGE_ASSET_FILTERS = { kind: 'image' };

interface KeyframeDialogTarget {
  script: StoryboardScript;
  subshot: StoryboardSubshot;
}

function jobTargetStorageKey(projectId: string): string {
  return `storyboard:job-targets:${projectId}`;
}

function readStoredJobTargets(projectId: string): StoryboardJobTargets {
  if (typeof window === 'undefined') {
    return {};
  }
  try {
    const raw = window.sessionStorage.getItem(jobTargetStorageKey(projectId));
    if (!raw) {
      return {};
    }
    const parsed = JSON.parse(raw) as unknown;
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      return {};
    }
    const result: StoryboardJobTargets = {};
    for (const [key, rawValue] of Object.entries(parsed)) {
      if (
        typeof rawValue !== 'object' ||
        rawValue === null ||
        Array.isArray(rawValue)
      ) {
        continue;
      }
      const item = rawValue as Record<string, unknown>;
      if (
        typeof item.jobId !== 'string' ||
        typeof item.kind !== 'string' ||
        !JOB_TARGET_KINDS.has(item.kind)
      ) {
        continue;
      }
      result[key] = {
        jobId: item.jobId,
        kind: item.kind as StoryboardJobTarget['kind'],
        ...(typeof item.sceneId === 'string' ? { sceneId: item.sceneId } : {}),
        ...(typeof item.scriptId === 'string'
          ? { scriptId: item.scriptId }
          : {}),
        ...(typeof item.subshotId === 'string'
          ? { subshotId: item.subshotId }
          : {}),
      };
    }
    return result;
  } catch {
    return {};
  }
}

function writeStoredJobTargets(
  projectId: string,
  targets: StoryboardJobTargets,
): void {
  if (typeof window === 'undefined') {
    return;
  }
  try {
    const entries = Object.entries(targets).slice(-80);
    window.sessionStorage.setItem(
      jobTargetStorageKey(projectId),
      JSON.stringify(Object.fromEntries(entries)),
    );
  } catch {
    // 会话存储不可用时只影响刷新恢复，不影响当前页面任务状态。
  }
}

function sceneDeepLink(projectId: string, sceneId: string): string {
  return `/p/${encodeURIComponent(projectId)}/script?scene=${encodeURIComponent(sceneId)}`;
}

export interface StoryboardWorkbenchProps {
  projectId: string;
  saveDelayMs?: number;
}

export function StoryboardWorkbench({
  projectId,
  saveDelayMs = 600,
}: StoryboardWorkbenchProps) {
  const queryClient = useQueryClient();
  const generationKeys = useStableIdempotencyKey('storyboard');
  const pointEstimates = usePointEstimates();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedSceneId = searchParams.get('scene') ?? '';
  const requestedScriptId = searchParams.get('script') ?? '';
  const requestedSubshotId = searchParams.get('subshot') ?? '';

  const scenesQuery = useStoryboardScenes(projectId);
  const scenes = scenesQuery.data ?? [];
  const selectedScene =
    scenes.find((scene) => scene.id === requestedSceneId) ?? scenes[0];
  const scriptsQuery = useSceneScripts(selectedScene?.id);
  const scripts = scriptsQuery.data ?? [];
  const charactersQuery = useStoryboardCharacters(projectId);
  const characters = charactersQuery.data ?? [];
  const referencesQuery = useStoryboardReferences(projectId);
  const jobsQuery = useProjectJobs(projectId);
  const jobs = jobsQuery.data ?? [];

  const [expandedScriptIds, setExpandedScriptIds] = useState<Set<string>>(
    new Set(),
  );
  const [highlightScriptId, setHighlightScriptId] = useState<string | null>(
    null,
  );
  const [filter, setFilter] = useState<ScriptFilter>('all');
  const [jobTargets, setJobTargets] = useState<StoryboardJobTargets>(() =>
    readStoredJobTargets(projectId),
  );
  const [pendingKeys, setPendingKeys] = useState<Set<string>>(new Set());
  const [notices, setNotices] = useState<Notice[]>([]);
  const [lastGenerationWarnings, setLastGenerationWarnings] = useState<
    Record<string, string[]>
  >({});
  const [generateOpen, setGenerateOpen] = useState(false);
  const [generateError, setGenerateError] =
    useState<StoryboardErrorView | null>(null);
  const [splitScriptId, setSplitScriptId] = useState<string | null>(null);
  const [splitError, setSplitError] = useState<StoryboardErrorView | null>(
    null,
  );
  const [unlockScriptId, setUnlockScriptId] = useState<string | null>(null);
  const [unlockError, setUnlockError] =
    useState<StoryboardErrorView | null>(null);
  const [assetPickerTarget, setAssetPickerTarget] =
    useState<KeyframeDialogTarget | null>(null);
  const [assetPickerError, setAssetPickerError] =
    useState<StoryboardErrorView | null>(null);
  const [keyframeGenerateTarget, setKeyframeGenerateTarget] =
    useState<KeyframeDialogTarget | null>(null);
  const [keyframeGenerateError, setKeyframeGenerateError] =
    useState<StoryboardErrorView | null>(null);

  const noticeIdRef = useRef(0);
  const sceneInitRef = useRef<string | null>(null);
  const previousScriptCountRef = useRef(0);
  const previousActiveJobsRef = useRef<Set<string>>(new Set());

  const effectiveJobTargets = useMemo(
    () => deriveJobTargets(jobs, jobTargets),
    [jobs, jobTargets],
  );
  const referencesByTarget = useMemo(() => {
    const result = new Map<string, Reference[]>();
    for (const reference of referencesQuery.data?.effective ?? []) {
      const current = result.get(reference.targetId) ?? [];
      current.push(reference);
      result.set(reference.targetId, current);
    }
    return result;
  }, [referencesQuery.data?.effective]);

  const subshotQueries = useQueries({
    queries: scripts.map((script) => ({
      queryKey: storyboardQueryKeys.subshots(script.id),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        listScriptSubshots(script.id, signal),
      enabled: expandedScriptIds.has(script.id),
      staleTime: 2_000,
    })),
  });

  const loadedSubshots = useMemo(
    () =>
      scripts.flatMap((_script, index) => subshotQueries[index]?.data ?? []),
    [scripts, subshotQueries],
  );

  const generateScriptsMutation = useGenerateScripts(
    projectId,
    selectedScene?.id,
  );
  const patchScriptMutation = usePatchScript(selectedScene?.id);
  const lockMutation = useSetScriptLock(selectedScene?.id);
  const splitMutation = useSplitScript(projectId, selectedScene?.id);
  const createSubshotMutation = useCreateSubshot(selectedScene?.id);
  const patchSubshotMutation = usePatchSubshot(selectedScene?.id);
  const generateKeyframeMutation = useGenerateKeyframe(projectId);
  const generateVideoMutation = useGenerateVideo(
    projectId,
    selectedScene?.id,
  );
  const attachReferenceMutation = useAttachKeyframeReference(
    selectedScene?.id,
  );
  const imageAssetsQuery = useProjectAssets(
    assetPickerTarget || keyframeGenerateTarget ? projectId : undefined,
    IMAGE_ASSET_FILTERS,
  );
  const imageAssets = imageAssetsQuery.data ?? [];

  function pushNotice(input: NoticeInput): void {
    noticeIdRef.current += 1;
    const notice: Notice = { id: noticeIdRef.current, ...input };
    setNotices((current) => [...current.slice(-2), notice]);
  }

  function pushErrorNotice(error: unknown): void {
    const view = formatStoryboardError(error);
    pushNotice({
      tone: isRevisionConflict(error) ? 'warning' : 'danger',
      title: view.title,
      message: view.message,
      details: view.details,
    });
  }

  async function flushScriptSubshots(scriptId: string): Promise<boolean> {
    const keys = loadedSubshots
      .filter((subshot) => subshot.scriptId === scriptId)
      .map((subshot) => `subshot:${subshot.id}`);
    return flushRegisteredEditors(keys);
  }

  function setPending(key: string, pending: boolean): void {
    setPendingKeys((current) => {
      const next = new Set(current);
      if (pending) {
        next.add(key);
      } else {
        next.delete(key);
      }
      return next;
    });
  }

  function registerJobTarget(
    job: StoryboardJob,
    target: Omit<StoryboardJobTarget, 'jobId'>,
  ): void {
    setJobTargets((current) => ({
      ...current,
      [job.id]: { jobId: job.id, ...target },
    }));
  }

  useEffect(() => {
    setJobTargets(readStoredJobTargets(projectId));
    setExpandedScriptIds(new Set());
    setHighlightScriptId(null);
    setFilter('all');
    setPendingKeys(new Set());
    setNotices([]);
    setLastGenerationWarnings({});
    setSplitScriptId(null);
    setUnlockScriptId(null);
    setGenerateOpen(false);
    setAssetPickerTarget(null);
    setKeyframeGenerateTarget(null);
    setAssetPickerError(null);
    setKeyframeGenerateError(null);
    sceneInitRef.current = null;
    previousScriptCountRef.current = 0;
    previousActiveJobsRef.current = new Set();
  }, [projectId]);

  useEffect(() => {
    writeStoredJobTargets(projectId, jobTargets);
  }, [jobTargets, projectId]);

  useEffect(() => {
    sceneInitRef.current = null;
    previousScriptCountRef.current = 0;
    setExpandedScriptIds(new Set());
    setHighlightScriptId(null);
    setFilter('all');
    setLastGenerationWarnings({});
    setSplitError(null);
    setUnlockError(null);
    setGenerateError(null);
    setAssetPickerTarget(null);
    setKeyframeGenerateTarget(null);
  }, [selectedScene?.id]);

  useEffect(() => {
    if (!selectedScene || scriptsQuery.isLoading) {
      return;
    }

    if (sceneInitRef.current !== selectedScene.id) {
      sceneInitRef.current = selectedScene.id;
      const requested = scripts.some(
        (script) => script.id === requestedScriptId,
      )
        ? requestedScriptId
        : null;
      if (requested) {
        setExpandedScriptIds(new Set([requested]));
        setHighlightScriptId(requested);
      } else if (scripts[0]) {
        setExpandedScriptIds(new Set([scripts[0].id]));
      }
    } else if (
      previousScriptCountRef.current === 0 &&
      scripts.length > 0 &&
      expandedScriptIds.size === 0
    ) {
      setExpandedScriptIds(new Set([scripts[0].id]));
    }
    previousScriptCountRef.current = scripts.length;
  }, [
    selectedScene,
    scriptsQuery.isLoading,
    scripts,
    requestedScriptId,
    expandedScriptIds.size,
  ]);

  useEffect(() => {
    if (!requestedScriptId || scriptsQuery.isLoading) {
      return;
    }
    if (!scripts.some((script) => script.id === requestedScriptId)) {
      return;
    }
    setExpandedScriptIds((current) => {
      if (current.has(requestedScriptId)) {
        return current;
      }
      const next = new Set(current);
      next.add(requestedScriptId);
      return next;
    });
    setHighlightScriptId(requestedScriptId);
  }, [requestedScriptId, scripts, scriptsQuery.isLoading]);

  useEffect(() => {
    if (!requestedSubshotId || scripts.length === 0) {
      return;
    }
    const scriptIndex = subshotQueries.findIndex((query) =>
      query.data?.some((subshot) => subshot.id === requestedSubshotId),
    );
    const targetScript = scripts[scriptIndex];
    if (!targetScript) {
      return;
    }
    setExpandedScriptIds((current) => {
      if (current.has(targetScript.id)) {
        return current;
      }
      const next = new Set(current);
      next.add(targetScript.id);
      return next;
    });
    setHighlightScriptId(targetScript.id);
    const timer = window.setTimeout(() => {
      document
        .getElementById(`subshot-row-${requestedSubshotId}`)
        ?.scrollIntoView({ block: 'center' });
    }, 0);
    return () => window.clearTimeout(timer);
  }, [requestedSubshotId, scripts, subshotQueries]);

  useEffect(() => {
    if (!highlightScriptId) {
      return;
    }
    const target = document.getElementById(`script-row-${highlightScriptId}`);
    if (target && typeof target.scrollIntoView === 'function') {
      target.scrollIntoView({ block: 'center' });
    }
  }, [highlightScriptId, scripts.length]);

  useEffect(() => {
    const activeIds = new Set(
      jobs.filter((job) => isActiveJob(job)).map((job) => job.id),
    );
    const finished = [...previousActiveJobsRef.current].some(
      (jobId) => !activeIds.has(jobId),
    );
    previousActiveJobsRef.current = activeIds;
    if (finished) {
      void invalidateStoryboardQueries(queryClient, projectId);
    }
  }, [jobs, projectId, queryClient]);

  const filteredScripts = useMemo(() => {
    const filtered = filterScripts(scripts, filter);
    if (
      highlightScriptId &&
      !filtered.some((script) => script.id === highlightScriptId)
    ) {
      const highlighted = scripts.find(
        (script) => script.id === highlightScriptId,
      );
      if (highlighted) {
        return [highlighted, ...filtered];
      }
    }
    return filtered;
  }, [scripts, filter, highlightScriptId]);

  const activeJobCount = jobs.filter((job) => isActiveJob(job)).length;
  const totalSubshotCount = scripts.reduce(
    (sum, script) => sum + script.subshotCount,
    0,
  );
  const loadedFrameCount = loadedSubshots.filter(
    (subshot) => subshot.firstFrameVersionId,
  ).length;
  const lockedCount = scripts.filter((script) => script.locked).length;
  const videoCount = scripts.filter((script) =>
    Boolean(script.currentVideoVersionId),
  ).length;

  const splitTarget =
    scripts.find((script) => script.id === splitScriptId) ?? null;
  const unlockTarget =
    scripts.find((script) => script.id === unlockScriptId) ?? null;

  function updateDeepLink(sceneId: string, scriptId?: string | null): void {
    const next = new URLSearchParams(searchParams);
    next.set('scene', sceneId);
    next.delete('subshot');
    if (scriptId) {
      next.set('script', scriptId);
    } else {
      next.delete('script');
    }
    setSearchParams(next, { replace: true });
  }

  function handleSelectScene(scene: StoryboardScene): void {
    sceneInitRef.current = null;
    previousScriptCountRef.current = 0;
    setExpandedScriptIds(new Set());
    setHighlightScriptId(null);
    setFilter('all');
    updateDeepLink(scene.id, null);
  }

  function handleSelectScript(scriptId: string): void {
    if (!selectedScene) {
      return;
    }
    setFilter('all');
    setExpandedScriptIds((current) => new Set(current).add(scriptId));
    setHighlightScriptId(scriptId);
    updateDeepLink(selectedScene.id, scriptId);
  }

  function handleToggleExpand(script: StoryboardScript): void {
    if (!selectedScene) {
      return;
    }
    const currentlyExpanded = expandedScriptIds.has(script.id);
    setExpandedScriptIds((current) => {
      const next = new Set(current);
      if (currentlyExpanded) {
        next.delete(script.id);
      } else {
        next.add(script.id);
      }
      return next;
    });
    if (currentlyExpanded) {
      if (highlightScriptId === script.id) {
        setHighlightScriptId(null);
      }
      if (requestedScriptId === script.id) {
        updateDeepLink(selectedScene.id, null);
      }
    } else {
      setHighlightScriptId(script.id);
      updateDeepLink(selectedScene.id, script.id);
    }
  }

  async function handleGenerateScripts(input: {
    prompt?: string;
    targetDuration?: number;
  }): Promise<void> {
    if (!selectedScene) {
      return;
    }
    setGenerateError(null);
    try {
      const payload: ScriptGenerateRequest = {
        sceneId: selectedScene.id,
        revision: selectedScene.revision,
        ...(input.prompt ? { prompt: input.prompt } : {}),
        ...(input.targetDuration !== undefined
          ? { targetDuration: input.targetDuration }
          : {}),
      };
      const keyScope = `script-generate:${selectedScene.id}`;
      const job = await generateScriptsMutation.mutateAsync({
        payload,
        idempotencyKey: generationKeys.getKey(
          keyScope,
          JSON.stringify(payload),
        ),
      });
      generationKeys.clear(keyScope);
      registerJobTarget(job, {
        kind: 'script.generate',
        sceneId: selectedScene.id,
      });
      setGenerateOpen(false);
      pushNotice({
        tone: 'info',
        title: '脚本生成任务已排队',
        message: `完成后脚本会写入第 ${selectedScene.number} 场。`,
      });
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        generationKeys.clear(`script-generate:${selectedScene.id}`);
      }
      setGenerateError(formatStoryboardError(error));
    }
  }

  async function handleSaveContent(
    scriptId: string,
    payload: Parameters<ScriptRowActions['onSaveContent']>[1],
  ): Promise<StoryboardScript> {
    return patchScriptMutation.mutateAsync({ scriptId, payload });
  }

  async function handleSaveSubshot(
    subshotId: string,
    payload: Parameters<ScriptRowActions['onSaveSubshot']>[1],
  ): Promise<StoryboardSubshot> {
    return patchSubshotMutation.mutateAsync({ subshotId, payload });
  }

  async function runLock(
    script: StoryboardScript,
    locked: boolean,
  ): Promise<boolean> {
    const pendingKey = `lock:${script.id}`;
    if (pendingKeys.has(pendingKey)) {
      return false;
    }
    if (locked && !(await flushScriptSubshots(script.id))) {
      pushNotice({
        tone: 'warning',
        title: '子分镜草稿尚未保存',
        message: '请先处理子分镜的保存冲突后再锁定脚本。',
      });
      return false;
    }
    setPending(pendingKey, true);
    try {
      const updated = await lockMutation.mutateAsync({ script, locked });
      setUnlockScriptId(null);
      setUnlockError(null);
      pushNotice({
        tone: 'success',
        title: locked ? '脚本已锁定' : '脚本已解锁',
        message: `脚本 ${updated.number} ${
          locked ? '已禁止拆分与重抽。' : '现在可以继续编辑与返修。'
        }`,
      });
      return true;
    } catch (error) {
      const view = formatStoryboardError(error);
      if (!locked && unlockScriptId === script.id) {
        setUnlockError(view);
      } else {
        pushErrorNotice(error);
      }
      return false;
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function handleLock(script: StoryboardScript): Promise<void> {
    await runLock(script, true);
  }

  function handleRequestUnlock(script: StoryboardScript): void {
    setUnlockError(null);
    setUnlockScriptId(script.id);
  }

  function handleOpenSplit(script: StoryboardScript): void {
    setSplitError(null);
    setSplitScriptId(script.id);
  }

  async function handleConfirmSplit(
    input: Pick<
      ScriptSplitRequest,
      'mode' | 'generateFirstFrames' | 'targetDuration'
    >,
  ): Promise<void> {
    if (!splitTarget) {
      return;
    }
    const pendingKey = `split:${splitTarget.id}`;
    if (pendingKeys.has(pendingKey)) {
      return;
    }
    if (!(await flushScriptSubshots(splitTarget.id))) {
      pushNotice({
        tone: 'warning',
        title: '子分镜草稿尚未保存',
        message: '请先处理子分镜的保存冲突后再拆分。',
      });
      return;
    }
    setPending(pendingKey, true);
    setSplitError(null);
    try {
      const payload: ScriptSplitRequest = {
        revision: splitTarget.revision,
        mode: input.mode,
        generateFirstFrames: input.generateFirstFrames,
        ...(input.targetDuration !== undefined
          ? { targetDuration: input.targetDuration }
          : {}),
      };
      const keyScope = `split:${splitTarget.id}`;
      const job = await splitMutation.mutateAsync({
        scriptId: splitTarget.id,
        payload,
        idempotencyKey: generationKeys.getKey(
          keyScope,
          JSON.stringify(payload),
        ),
      });
      generationKeys.clear(keyScope);
      registerJobTarget(job, {
        kind: 'script.split',
        scriptId: splitTarget.id,
      });
      setExpandedScriptIds((current) => new Set(current).add(splitTarget.id));
      setSplitScriptId(null);
      pushNotice({
        tone: 'info',
        title: '拆分子分镜任务已排队',
        message:
          input.mode === 'replace' && splitTarget.subshotCount > 0
            ? `将替换现有 ${splitTarget.subshotCount} 个子分镜。`
            : '完成后子分镜会出现在脚本下方。',
      });
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        generationKeys.clear(`split:${splitTarget.id}`);
      }
      setSplitError(formatStoryboardError(error));
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function handleAddSubshot(script: StoryboardScript): Promise<void> {
    const pendingKey = `add-subshot:${script.id}`;
    if (pendingKeys.has(pendingKey)) {
      return;
    }
    setPending(pendingKey, true);
    try {
      const created = await createSubshotMutation.mutateAsync({
        scriptId: script.id,
        payload: {
          ...EMPTY_SUBSHOT_CREATE,
          revision: script.revision,
        },
      });
      setExpandedScriptIds((current) => new Set(current).add(script.id));
      pushNotice({
        tone: 'success',
        title: '已添加子分镜',
        message: `默认时间区间为 ${formatTimeRange(created.start, created.end)}。`,
      });
    } catch (error) {
      pushErrorNotice(error);
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function handleGenerateKeyframe(
    script: StoryboardScript,
    subshot: StoryboardSubshot,
    input: KeyframeGenerateInput,
  ): Promise<boolean> {
    if (!selectedScene?.confirmed) {
      pushNotice({
        tone: 'warning',
        title: '场次尚未确认',
        message: '请先在剧本工作台确认场次。',
      });
      return false;
    }
    if (script.locked) {
      pushNotice({
        tone: 'warning',
        title: '脚本已锁定',
        message: '请先解锁再生成或重抽关键帧。',
      });
      return false;
    }
    const pendingKey = `keyframe:${subshot.id}`;
    if (pendingKeys.has(pendingKey)) {
      return false;
    }
    setPending(pendingKey, true);
    setKeyframeGenerateError(null);
    try {
      const payload = {
        revision: subshot.revision,
        isFirst: input.isFirst,
        prompt: input.prompt,
        references: input.references.map((reference) => ({
          assetId: reference.assetId,
          assetVersionId: reference.assetVersionId,
          role: reference.role,
        })),
        count: 1,
      };
      const keyScope = `keyframe:${subshot.id}`;
      const job = await generateKeyframeMutation.mutateAsync({
        subshotId: subshot.id,
        payload,
        idempotencyKey: generationKeys.getKey(
          keyScope,
          JSON.stringify(payload),
        ),
      });
      generationKeys.clear(keyScope);
      registerJobTarget(job, {
        kind: 'keyframe.generate',
        scriptId: script.id,
        subshotId: subshot.id,
      });
      pushNotice({
        tone: 'info',
        title: input.isFirst && subshot.firstFrameVersionId
          ? '首帧重抽任务已排队'
          : input.isFirst
            ? '首帧生成任务已排队'
            : '参考帧生成任务已排队',
        message: `脚本 ${script.number} · 子镜 ${subshot.number} · ${
          input.references.length > 0 ? '参考图生图' : '文生图'
        }`,
      });
      setKeyframeGenerateTarget(null);
      return true;
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        generationKeys.clear(`keyframe:${subshot.id}`);
      }
      setKeyframeGenerateError(formatStoryboardError(error));
      return false;
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function handleSaveScriptCharacters(
    script: StoryboardScript,
    characterIds: string[],
  ): Promise<boolean> {
    try {
      await patchScriptMutation.mutateAsync({
        scriptId: script.id,
        payload: {
          revision: script.revision,
          characterIds,
        },
      });
      pushNotice({
        tone: 'success',
        title: '出场人物已更新',
        message: `脚本 ${script.number} 的默认人物已保存。`,
      });
      return true;
    } catch (error) {
      pushErrorNotice(error);
      return false;
    }
  }

  function handlePickKeyframe(
    script: StoryboardScript,
    subshot: StoryboardSubshot,
  ): void {
    setAssetPickerError(null);
    setAssetPickerTarget({ script, subshot });
  }

  function handleOpenKeyframeGenerate(
    script: StoryboardScript,
    subshot: StoryboardSubshot,
  ): void {
    setKeyframeGenerateError(null);
    setKeyframeGenerateTarget({ script, subshot });
  }

  async function handleGenerateVideo(script: StoryboardScript): Promise<void> {
    if (!selectedScene?.confirmed) {
      pushNotice({
        tone: 'warning',
        title: '场次尚未确认',
        message: '请先在剧本工作台确认场次。',
      });
      return;
    }
    const pendingKey = `video:${script.id}`;
    if (pendingKeys.has(pendingKey)) {
      return;
    }
    if (!(await flushScriptSubshots(script.id))) {
      pushNotice({
        tone: 'warning',
        title: '子分镜草稿尚未保存',
        message: '请先处理子分镜的保存冲突后再生成视频。',
      });
      return;
    }
    setPending(pendingKey, true);
    try {
      const payload = {
        revision: script.revision,
        useSubshotFirstFrames: true,
      };
      const keyScope = `video:${script.id}`;
      const job = await generateVideoMutation.mutateAsync({
        scriptId: script.id,
        payload,
        idempotencyKey: generationKeys.getKey(
          keyScope,
          JSON.stringify(payload),
        ),
      });
      generationKeys.clear(keyScope);
      registerJobTarget(job, {
        kind: 'video.generate',
        scriptId: script.id,
      });
      const warnings = job.warnings ?? [];
      setLastGenerationWarnings((current) => ({
        ...current,
        [script.id]: warnings,
      }));
      pushNotice({
        tone: warnings.length > 0 ? 'warning' : 'info',
        title: '视频生成任务已排队',
        message:
          warnings.length > 0
            ? '任务已创建；以下风险提示不阻断生成。'
            : '服务端已通过时间轴与引用校验。',
        details: warnings,
      });
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        generationKeys.clear(`video:${script.id}`);
      }
      pushErrorNotice(error);
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function attachKeyframeAsset(
    script: StoryboardScript,
    subshot: StoryboardSubshot,
    asset: DroppedStoryboardAsset,
    mode: KeyframeDropMode,
    source: 'drop' | 'picker',
  ): Promise<boolean> {
    if (!selectedScene?.confirmed) {
      pushNotice({
        tone: 'warning',
        title: '场次尚未确认',
        message: '请先确认场次后再从素材库挂载关键帧。',
      });
      return false;
    }
    if (script.locked) {
      pushNotice({
        tone: 'warning',
        title: '脚本已锁定',
        message: '请先解锁后再替换或追加关键帧。',
      });
      return false;
    }

    const pendingKey = `reference:${subshot.id}`;
    if (pendingKeys.has(pendingKey)) {
      return false;
    }
    setPending(pendingKey, true);
    if (source === 'picker') {
      setAssetPickerError(null);
    }
    try {
      await attachReferenceMutation.mutateAsync({
        asset,
        subshot,
        mode,
      });
      pushNotice({
        tone: 'success',
        title: mode === 'replace' ? '已替换首帧' : '已追加参考帧',
        message:
          mode === 'replace'
            ? `${asset.name} 已设为子镜 ${subshot.number} 首帧，旧首帧保留为参考帧。`
            : `${asset.name} 已追加到子镜 ${subshot.number} 的参考帧。`,
      });
      if (source === 'picker') {
        setAssetPickerTarget(null);
      }
      return true;
    } catch (error) {
      if (source === 'picker') {
        setAssetPickerError(formatStoryboardError(error));
      } else {
        pushErrorNotice(error);
      }
      return false;
    } finally {
      setPending(pendingKey, false);
    }
  }

  async function handleDropAsset(
    script: StoryboardScript,
    subshot: StoryboardSubshot,
    rawPayload: string,
    mode: KeyframeDropMode,
  ): Promise<void> {
    const parsed = parseDroppedAsset(rawPayload);
    if (!parsed.ok) {
      pushNotice({
        tone: 'danger',
        title: '素材拖入失败',
        message: parsed.message,
      });
      return;
    }
    await attachKeyframeAsset(script, subshot, parsed.asset, mode, 'drop');
  }

  async function handleConfirmAssetPicker(
    asset: Asset,
    mode: KeyframeDropMode,
  ): Promise<void> {
    const target = assetPickerTarget;
    if (!target) {
      return;
    }
    const versionId =
      asset.currentVersionId ??
      asset.thumbnailVersionId ??
      asset.versions?.[0]?.id;
    if (!versionId) {
      setAssetPickerError({
        code: null,
        title: '素材不可用',
        message: '该素材没有可用版本，请选择其他图片。',
        details: [],
      });
      return;
    }
    const name =
      asset.group === 'portrait' && asset.description.trim()
        ? asset.description.trim()
        : asset.originalName?.trim() || asset.description.trim() || '未命名素材';
    await attachKeyframeAsset(
      target.script,
      target.subshot,
      {
        assetId: asset.id,
        assetVersionId: versionId,
        kind: asset.kind,
        name,
        thumbnailUrl: asset.thumbnailUrl ?? '',
      },
      mode,
      'picker',
    );
  }

  const actions: ScriptRowActions = {
    onSaveContent: handleSaveContent,
    onSaveSubshot: handleSaveSubshot,
    onOpenSplit: handleOpenSplit,
    onRequestUnlock: handleRequestUnlock,
    onLock: handleLock,
    onGenerateVideo: handleGenerateVideo,
    onAddSubshot: handleAddSubshot,
    onSaveScriptCharacters: handleSaveScriptCharacters,
    onPickKeyframe: handlePickKeyframe,
    onOpenKeyframeGenerate: handleOpenKeyframeGenerate,
    onDropAsset: handleDropAsset,
  };

  const editingDisabled = !selectedScene?.confirmed;
  const scriptWorkspaceUrl = selectedScene
    ? sceneDeepLink(projectId, selectedScene.id)
    : `/p/${encodeURIComponent(projectId)}/script`;

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-canvas">
      <header className="shrink-0 border-b border-line bg-surface">
        <div className="flex items-center gap-4 px-5 py-3">
          <div className="w-44 shrink-0">
            <h1 className="text-base font-semibold text-ink">分镜工作台</h1>
            <p className="mt-0.5 truncate text-[11px] text-faint">
              {selectedScene
                ? `第 ${selectedScene.number} 场 · ${selectedScene.title}`
                : '请选择场次'}
            </p>
          </div>
          <nav
            aria-label="场次切换"
            className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto"
          >
            {scenes.map((scene) => {
              const active = scene.id === selectedScene?.id;
              return (
                <button
                  key={scene.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => handleSelectScene(scene)}
                  title={`${scene.title}${scene.confirmed ? '（已确认）' : '（待确认）'}`}
                  className={`flex h-8 shrink-0 items-center gap-1.5 rounded px-2.5 text-xs transition-colors ${
                    active
                      ? 'bg-accent-soft font-medium text-accent'
                      : 'text-muted hover:bg-subtle hover:text-ink'
                  }`}
                >
                  <span className="tabular-nums">
                    {String(scene.number).padStart(2, '0')}
                  </span>
                  <span className="max-w-[120px] truncate">{scene.title}</span>
                  <span
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                      scene.confirmed ? 'bg-success' : 'bg-warning'
                    }`}
                  />
                </button>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-3 border-t border-line/70 px-5 py-2">
          <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto">
            <span className="shrink-0 text-[10px] text-faint">脚本</span>
            {scripts.length === 0 ? (
              <span className="text-[11px] text-faint">暂无</span>
            ) : (
              scripts.map((script) => {
                const active = script.id === highlightScriptId;
                return (
                  <button
                    key={script.id}
                    type="button"
                    onClick={() => handleSelectScript(script.id)}
                    aria-pressed={active}
                    className={`h-7 shrink-0 rounded border px-2 text-[11px] tabular-nums ${
                      active
                        ? 'border-accent/40 bg-accent-soft font-medium text-accent'
                        : 'border-line bg-surface text-muted hover:border-faint hover:text-ink'
                    }`}
                  >
                    #{String(script.number).padStart(2, '0')}
                  </button>
                );
              })
            )}
          </div>

          <div
            className="flex shrink-0 items-center gap-0.5 rounded border border-line bg-surface p-0.5"
            aria-label="脚本筛选"
          >
            {FILTERS.map((item) => (
              <button
                key={item.value}
                type="button"
                aria-pressed={filter === item.value}
                onClick={() => setFilter(item.value)}
                className={`h-6 rounded px-2 text-[10px] ${
                  filter === item.value
                    ? 'bg-accent-soft font-medium text-accent'
                    : 'text-muted hover:bg-subtle hover:text-ink'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {activeJobCount > 0 && (
            <span
              role="status"
              className="shrink-0 rounded bg-accent-soft px-2 py-1 text-[10px] font-medium text-accent"
            >
              {activeJobCount} 个任务进行中
            </span>
          )}

          <button
            type="button"
            onClick={() => {
              setGenerateError(null);
              setGenerateOpen(true);
            }}
            disabled={!selectedScene?.confirmed}
            title={
              selectedScene?.confirmed
                ? '生成或追加分镜脚本'
                : '场次确认后才能生成分镜脚本'
            }
            className="flex h-7 shrink-0 items-center gap-1 rounded bg-accent px-2.5 text-[11px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="plus" className="h-3.5 w-3.5" />
            生成分镜脚本
          </button>
        </div>
      </header>

      {selectedScene && !selectedScene.confirmed && (
        <div
          role="status"
          className="flex shrink-0 items-center gap-2 border-b border-warning/25 bg-warning/5 px-5 py-2 text-xs text-warning"
        >
          <span>场次尚未确认，当前分镜表只读，确认后才能生成或编辑。</span>
          <Link
            to={scriptWorkspaceUrl}
            className="font-medium underline underline-offset-2"
          >
            去剧本工作台确认
          </Link>
        </div>
      )}

      {notices.length > 0 && (
        <div className="max-h-36 shrink-0 space-y-1 overflow-y-auto border-b border-line bg-canvas px-4 py-2">
          {notices.map((notice) => (
            <div
              key={notice.id}
              role={notice.tone === 'danger' ? 'alert' : 'status'}
              className={`flex items-start gap-3 rounded border px-3 py-2 text-xs ${NOTICE_CLASS[notice.tone]}`}
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">{notice.title}</p>
                {notice.message && (
                  <p className="mt-0.5 text-[11px] leading-4 opacity-90">
                    {notice.message}
                  </p>
                )}
                {notice.details && notice.details.length > 0 && (
                  <ul className="mt-1 space-y-0.5 text-[11px] leading-4 opacity-90">
                    {notice.details.map((detail) => (
                      <li key={detail}>· {detail}</li>
                    ))}
                  </ul>
                )}
              </div>
              <button
                type="button"
                onClick={() =>
                  setNotices((current) =>
                    current.filter((item) => item.id !== notice.id),
                  )
                }
                aria-label={`关闭提示：${notice.title}`}
                className="rounded p-0.5 opacity-70 hover:bg-surface/60 hover:opacity-100"
              >
                <Icon name="close" className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-hidden">
        {scenesQuery.isLoading && (
          <div
            role="status"
            className="flex h-full items-center justify-center text-sm text-faint"
          >
            正在读取场次…
          </div>
        )}

        {scenesQuery.isError && (
          <div
            role="alert"
            className="flex h-full flex-col items-center justify-center px-6 text-center"
          >
            <p className="text-sm font-medium text-danger">场次读取失败</p>
            <p className="mt-1.5 text-xs text-muted">
              {scenesQuery.error.message || '请确认后端服务可用后重试。'}
            </p>
            <button
              type="button"
              onClick={() => void scenesQuery.refetch()}
              className="mt-4 rounded border border-line bg-surface px-3 py-1.5 text-xs text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        )}

        {!scenesQuery.isLoading &&
          !scenesQuery.isError &&
          scenes.length === 0 && (
            <div className="flex h-full flex-col items-center justify-center px-6 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-subtle text-faint">
                <Icon name="storyboard" className="h-6 w-6" />
              </span>
              <h2 className="mt-3 text-sm font-medium text-ink">还没有场次</h2>
              <Link
                to={`/p/${encodeURIComponent(projectId)}/script`}
                className="mt-4 rounded bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-accent/90"
              >
                去写剧本
              </Link>
            </div>
          )}

        {selectedScene && scriptsQuery.isLoading && (
          <div
            role="status"
            className="flex h-full items-center justify-center text-sm text-faint"
          >
            正在读取分镜脚本…
          </div>
        )}

        {selectedScene && scriptsQuery.isError && (
          <div
            role="alert"
            className="flex h-full flex-col items-center justify-center px-6 text-center"
          >
            <p className="text-sm font-medium text-danger">分镜脚本读取失败</p>
            <p className="mt-1.5 text-xs text-muted">
              {scriptsQuery.error.message || '请重试。'}
            </p>
            <button
              type="button"
              onClick={() => void scriptsQuery.refetch()}
              className="mt-4 rounded border border-line bg-surface px-3 py-1.5 text-xs text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        )}

        {selectedScene &&
          !scriptsQuery.isLoading &&
          !scriptsQuery.isError &&
          scripts.length === 0 && (
            <div className="flex h-full flex-col items-center justify-center px-6 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-subtle text-faint">
                <Icon name="script" className="h-6 w-6" />
              </span>
              <h2 className="mt-3 text-sm font-medium text-ink">还没有分镜脚本</h2>
              {!selectedScene.confirmed && (
                <p className="mt-1.5 text-xs text-warning">场次尚未确认</p>
              )}
              {selectedScene.confirmed ? (
                <button
                  type="button"
                  onClick={() => {
                    setGenerateError(null);
                    setGenerateOpen(true);
                  }}
                  className="mt-4 rounded bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-accent/90"
                >
                  生成分镜脚本
                </button>
              ) : (
                <Link
                  to={scriptWorkspaceUrl}
                  className="mt-4 text-xs font-medium text-accent hover:underline"
                >
                  去剧本工作台确认场次
                </Link>
              )}
            </div>
          )}

        {selectedScene &&
          !scriptsQuery.isLoading &&
          !scriptsQuery.isError &&
          scripts.length > 0 && (
            <div
              role="table"
              aria-label="分镜工作表"
              className="h-full overflow-auto bg-surface"
            >
              <div className={STORYBOARD_MIN_WIDTH}>
                <div role="rowgroup" className="sticky top-0 z-20">
                  <StoryboardTableHeader />
                </div>
                <div role="rowgroup">
                  {filteredScripts.length === 0 && (
                    <div
                      role="row"
                      className={`${STORYBOARD_MIN_WIDTH} flex items-center justify-between border-b border-line px-5 py-8 text-xs text-faint`}
                    >
                      <span>当前筛选下没有脚本。</span>
                      <button
                        type="button"
                        onClick={() => setFilter('all')}
                        className="rounded border border-line bg-surface px-2.5 py-1 text-[11px] text-muted hover:text-ink"
                      >
                        清除筛选
                      </button>
                    </div>
                  )}
                  {filteredScripts.map((script) => {
                    const scriptIndex = scripts.findIndex(
                      (item) => item.id === script.id,
                    );
                    const subshotQuery =
                      scriptIndex >= 0 ? subshotQueries[scriptIndex] : undefined;
                    const expanded = expandedScriptIds.has(script.id);
                    return (
                      <ScriptRow
                        key={script.id}
                        scene={selectedScene}
                        script={script}
                        characters={characters}
                        expanded={expanded}
                        highlighted={highlightScriptId === script.id}
                        subshots={subshotQuery?.data}
                        subshotsLoading={expanded && Boolean(subshotQuery?.isLoading)}
                        subshotsError={Boolean(subshotQuery?.isError)}
                        disableEditing={editingDisabled}
                        saveDelayMs={saveDelayMs}
                        jobs={jobs}
                        jobTargets={effectiveJobTargets}
                        lastGenerationWarnings={
                          lastGenerationWarnings[script.id] ?? []
                        }
                        pendingKeys={pendingKeys}
                        referencesByTarget={referencesByTarget}
                        keyframeEstimate={
                          pointEstimates.data?.['keyframe.generate']
                        }
                        videoEstimate={
                          pointEstimates.data?.['video.generate']
                        }
                        onToggleExpand={() => handleToggleExpand(script)}
                        onRetrySubshots={() => void subshotQuery?.refetch()}
                        actions={actions}
                      />
                    );
                  })}
                </div>
              </div>
            </div>
          )}
      </div>

      <footer className="flex h-8 shrink-0 items-center gap-4 overflow-x-auto border-t border-line bg-surface px-4 text-[11px] text-faint">
        <span>
          脚本 <strong className="font-medium text-ink">{scripts.length}</strong>
        </span>
        <span>
          子分镜{' '}
          <strong className="font-medium text-ink">{totalSubshotCount}</strong>
        </span>
        <span>
          已加载首帧{' '}
          <strong className="font-medium text-ink">{loadedFrameCount}</strong>{' '}
          / {loadedSubshots.length}
        </span>
        <span>
          已锁定 <strong className="font-medium text-ink">{lockedCount}</strong>
        </span>
        <span>
          已出视频 <strong className="font-medium text-ink">{videoCount}</strong>
        </span>
        <span className="ml-auto">展开 {expandedScriptIds.size} 个脚本</span>
      </footer>

      {generateOpen && selectedScene && (
        <GenerateScriptDialog
          scene={selectedScene}
          estimatedPoints={pointEstimates.data?.['script.generate']}
          pending={generateScriptsMutation.isPending}
          error={generateError}
          onClose={() => {
            if (!generateScriptsMutation.isPending) {
              setGenerateOpen(false);
              setGenerateError(null);
            }
          }}
          onConfirm={(input) => void handleGenerateScripts(input)}
        />
      )}

      {splitTarget && (
        <SplitScriptDialog
          key={splitTarget.id}
          script={splitTarget}
          estimatedPoints={pointEstimates.data?.['script.split']}
          pending={pendingKeys.has(`split:${splitTarget.id}`)}
          error={splitError}
          onClose={() => {
            if (!pendingKeys.has(`split:${splitTarget.id}`)) {
              setSplitScriptId(null);
              setSplitError(null);
            }
          }}
          onConfirm={(input) => void handleConfirmSplit(input)}
        />
      )}

      {unlockTarget && (
        <UnlockScriptDialog
          key={unlockTarget.id}
          script={unlockTarget}
          pending={pendingKeys.has(`lock:${unlockTarget.id}`)}
          error={unlockError}
          onClose={() => {
            if (!pendingKeys.has(`lock:${unlockTarget.id}`)) {
              setUnlockScriptId(null);
              setUnlockError(null);
            }
          }}
          onConfirm={() => void runLock(unlockTarget, false)}
        />
      )}

      {assetPickerTarget && (
        <AssetPickerDialog
          subshotNumber={assetPickerTarget.subshot.number}
          assets={imageAssets}
          loading={imageAssetsQuery.isLoading}
          assetsError={imageAssetsQuery.isError}
          pending={pendingKeys.has(
            `reference:${assetPickerTarget.subshot.id}`,
          )}
          error={assetPickerError}
          onRetryAssets={() => void imageAssetsQuery.refetch()}
          onClose={() => {
            if (
              !pendingKeys.has(`reference:${assetPickerTarget.subshot.id}`)
            ) {
              setAssetPickerTarget(null);
              setAssetPickerError(null);
            }
          }}
          onConfirm={(asset, mode) =>
            void handleConfirmAssetPicker(asset, mode)
          }
        />
      )}

      {keyframeGenerateTarget && (
        <KeyframeGenerateDialog
          key={`${keyframeGenerateTarget.script.id}:${keyframeGenerateTarget.subshot.id}`}
          subshot={keyframeGenerateTarget.subshot}
          assets={imageAssets}
          loading={imageAssetsQuery.isLoading}
          assetsError={imageAssetsQuery.isError}
          pending={pendingKeys.has(
            `keyframe:${keyframeGenerateTarget.subshot.id}`,
          )}
          error={keyframeGenerateError}
          onRetryAssets={() => void imageAssetsQuery.refetch()}
          onClose={() => {
            if (
              !pendingKeys.has(
                `keyframe:${keyframeGenerateTarget.subshot.id}`,
              )
            ) {
              setKeyframeGenerateTarget(null);
              setKeyframeGenerateError(null);
            }
          }}
          onConfirm={(input) =>
            void handleGenerateKeyframe(
              keyframeGenerateTarget.script,
              keyframeGenerateTarget.subshot,
              input,
            )
          }
        />
      )}
    </div>
  );
}

export function StoryboardPage() {
  const { projectId } = useParams<{ projectId: string }>();
  if (!projectId) {
    return null;
  }
  return <StoryboardWorkbench projectId={projectId} />;
}
