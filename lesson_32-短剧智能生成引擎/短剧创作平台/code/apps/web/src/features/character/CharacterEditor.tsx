import { useRef, useState } from 'react';
import type {
  FormEvent,
  KeyboardEvent as ReactKeyboardEvent,
} from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { ApiError } from '@/shared/api/client';
import {
  shouldDiscardIdempotencyKey,
  useStableIdempotencyKey,
} from '@/shared/api/idempotency';
import { usePointEstimates } from '@/shared/costs/queries';
import { ErrorCode } from '@/shared/contracts';
import { Icon } from '@/shared/components/Icon';

import { PortraitImage } from './PortraitImage';
import { PortraitImpactDialog } from './PortraitImpactDialog';
import { CharacterStatusBadge } from './StatusBadge';
import {
  createCharacterVariant,
  uploadCharacterPortrait,
} from './api';
import {
  characterQueryKeys,
  useCancelCharacterJob,
  useCharacterJob,
  useGeneratePortraits,
  usePatchCharacter,
  usePortraitImpact,
  useSelectPortrait,
} from './queries';
import {
  CharacterStatus,
  CurrentPortraitRequestReplacementMode,
  JobState,
  assetVersionUrl,
  isActiveJobState,
} from './types';

import type {
  CharacterJob,
  CharacterPortraitVersion,
  CharacterView,
  PortraitRun,
} from './types';

interface CharacterEditorProps {
  projectId: string;
  character: CharacterView;
  portraitRun: PortraitRun | undefined;
  onPortraitRunStarted: (characterId: string, run: PortraitRun) => void;
}

const REVISION_CONFLICT_MESSAGE =
  '角色已被其他操作更新，已载入最新版本；未保存的编辑仍保留，请确认后再次提交。';

function normalizeAliases(values: string[]): string[] {
  const result: string[] = [];
  for (const value of values) {
    const trimmed = value.trim();
    if (trimmed && !result.includes(trimmed)) {
      result.push(trimmed);
    }
  }
  return result;
}

function sameStringArray(left: string[], right: string[]): boolean {
  return (
    left.length === right.length &&
    left.every((value, index) => value === right[index])
  );
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return '时间未知';
  }
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date);
}

function isRevisionConflict(error: Error): boolean {
  return (
    error instanceof ApiError && error.code === ErrorCode.REVISION_CONFLICT
  );
}

function getErrorMessage(error: Error, fallback: string): string {
  return error.message || fallback;
}

function jobStateLabel(job: CharacterJob): string {
  if (isActiveJobState(job.state) && job.cancelRequested) {
    return '取消中';
  }
  if (job.state === JobState.queued) {
    return '排队中';
  }
  if (job.state === JobState.running) {
    return `生成中 ${job.progress}%`;
  }
  if (job.state === JobState.succeeded) {
    return '生成完成';
  }
  if (job.state === JobState.failed) {
    return '生成失败';
  }
  return '已取消';
}

function jobStateTone(job: CharacterJob): string {
  if (job.state === JobState.succeeded) {
    return 'bg-success/10 text-success';
  }
  if (job.state === JobState.failed) {
    return 'bg-danger/10 text-danger';
  }
  if (job.state === JobState.canceled) {
    return 'bg-subtle text-muted';
  }
  return 'bg-accent-soft text-accent';
}

export function CharacterEditor({
  projectId,
  character,
  portraitRun,
  onPortraitRunStarted,
}: CharacterEditorProps) {
  const [name, setName] = useState(character.name);
  const [aliases, setAliases] = useState<string[]>(character.aliases);
  const [description, setDescription] = useState(character.description);
  const [aliasInput, setAliasInput] = useState('');
  const [nameError, setNameError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [portraitError, setPortraitError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadPending, setUploadPending] = useState(false);
  const [variantName, setVariantName] = useState('');
  const [variantDescription, setVariantDescription] = useState('');
  const [variantError, setVariantError] = useState<string | null>(null);
  const [variantPending, setVariantPending] = useState(false);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [revisionConflictNotice, setRevisionConflictNotice] = useState<
    string | null
  >(null);
  const [pendingVersion, setPendingVersion] =
    useState<CharacterPortraitVersion | null>(null);
  const portraitFileRef = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  const portraitKeys = useStableIdempotencyKey(
    `portrait-${character.id}`,
  );
  const pointEstimates = usePointEstimates();
  const portraitEstimate = pointEstimates.data?.['portrait.generate'];

  const patchMutation = usePatchCharacter(projectId);
  const selectMutation = useSelectPortrait(projectId);
  const generateMutation = useGeneratePortraits(projectId);
  const cancelMutation = useCancelCharacterJob(projectId);
  const impactQuery = usePortraitImpact(character.id, Boolean(pendingVersion));
  const jobQuery = useCharacterJob(portraitRun?.jobId);
  const job = jobQuery.data ?? null;
  const isPatchPending = patchMutation.isPending;
  const isStatusPending =
    isPatchPending && patchMutation.variables?.payload.status !== undefined;
  const isSavePending = isPatchPending && !isStatusPending;

  const currentVersion = character.portraitVersions.find(
    (version) => version.id === character.currentVersionId,
  );
  const normalizedDraftAliases = normalizeAliases(aliases);
  const isDirty =
    name.trim() !== character.name ||
    description !== character.description ||
    !sameStringArray(normalizedDraftAliases, character.aliases);
  const descriptionTooLong = description.length > 1000;
  const isJobActive = job ? isActiveJobState(job.state) : false;
  const isGeneratePending =
    generateMutation.isPending ||
    (Boolean(portraitRun) && (!job || isJobActive));
  const generateDisabled =
    isGeneratePending ||
    isPatchPending ||
    selectMutation.isPending ||
    descriptionTooLong;
  const generateLabel = isGeneratePending
    ? '正在生成'
    : job &&
        (job.state === JobState.failed || job.state === JobState.canceled)
      ? '重新生成'
      : '生成定妆照';

  function clearSaveFeedback() {
    setSaveNotice(null);
    setSaveError(null);
  }

  function addAliases() {
    const incoming = aliasInput
      .split(/[,，、\n]/)
      .map((value) => value.trim())
      .filter(Boolean);
    if (incoming.length === 0) {
      return;
    }
    setAliases((current) => normalizeAliases([...current, ...incoming]));
    setAliasInput('');
    clearSaveFeedback();
  }

  function handleAliasKeyDown(event: ReactKeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
      event.preventDefault();
      addAliases();
    }
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (patchMutation.isPending) {
      return;
    }
    const trimmedName = name.trim();
    if (!trimmedName) {
      setNameError('请输入角色名称');
      return;
    }
    if (trimmedName.length > 200) {
      setNameError('角色名称不能超过 200 个字符');
      return;
    }
    if (descriptionTooLong) {
      setSaveError('角色描述不能超过 1000 个字符');
      return;
    }

    setNameError(null);
    clearSaveFeedback();
    setRevisionConflictNotice(null);
    try {
      const updated = await patchMutation.mutateAsync({
        characterId: character.id,
        payload: {
          revision: character.revision,
          name: trimmedName,
          aliases: normalizedDraftAliases,
          description,
        },
      });
      setName(updated.name);
      setAliases(updated.aliases);
      setDescription(updated.description);
      setSaveNotice('角色信息已保存');
    } catch (error) {
      if (error instanceof Error) {
        if (isRevisionConflict(error)) {
          setRevisionConflictNotice(REVISION_CONFLICT_MESSAGE);
        } else {
          setSaveError(getErrorMessage(error, '角色信息保存失败，请重试。'));
        }
      } else {
        setSaveError('角色信息保存失败，请重试。');
      }
    }
  }

  async function handleToggleStatus() {
    if (patchMutation.isPending) {
      return;
    }
    setStatusError(null);
    setRevisionConflictNotice(null);
    const nextStatus =
      character.status === CharacterStatus.active
        ? CharacterStatus.disabled
        : CharacterStatus.active;
    try {
      await patchMutation.mutateAsync({
        characterId: character.id,
        payload: {
          revision: character.revision,
          status: nextStatus,
        },
      });
    } catch (error) {
      if (error instanceof Error) {
        if (isRevisionConflict(error)) {
          setRevisionConflictNotice(REVISION_CONFLICT_MESSAGE);
        } else {
          setStatusError(
            getErrorMessage(error, '角色状态更新失败，请重试。'),
          );
        }
      } else {
        setStatusError('角色状态更新失败，请重试。');
      }
    }
  }

  async function handleGeneratePortraits() {
    if (generateDisabled) {
      return;
    }
    setPortraitError(null);
    setRevisionConflictNotice(null);
    try {
      const response = await generateMutation.mutateAsync({
        characterId: character.id,
        payload: {
          revision: character.revision,
          prompt: description.trim() ? description : null,
        },
        idempotencyKey: portraitKeys.getKey(
          'portrait',
          `${character.revision}:${description.trim()}`,
        ),
      });
      portraitKeys.clear('portrait');
      onPortraitRunStarted(character.id, {
        jobId: response.jobId,
        candidateCount:
          typeof response.candidateCount === 'number'
            ? response.candidateCount
            : null,
      });
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        portraitKeys.clear('portrait');
      }
      if (error instanceof Error) {
        if (isRevisionConflict(error)) {
          setRevisionConflictNotice(REVISION_CONFLICT_MESSAGE);
        } else {
          setPortraitError(
            getErrorMessage(error, '定妆生成任务提交失败，请重试。'),
          );
        }
      } else {
        setPortraitError('定妆生成任务提交失败，请重试。');
      }
    }
  }

  async function handleCancelPortrait() {
    if (!portraitRun || cancelMutation.isPending) {
      return;
    }
    setPortraitError(null);
    try {
      await cancelMutation.mutateAsync(portraitRun.jobId);
    } catch (error) {
      if (error instanceof Error) {
        setPortraitError(getErrorMessage(error, '取消生成失败，请重试。'));
      } else {
        setPortraitError('取消生成失败，请重试。');
      }
    }
  }

  async function submitPortraitSelection(
    version: CharacterPortraitVersion,
    mode: CurrentPortraitRequestReplacementMode,
  ) {
    setSelectionError(null);
    setRevisionConflictNotice(null);
    try {
      await selectMutation.mutateAsync({
        characterId: character.id,
        payload: {
          revision: character.revision,
          assetVersionId: version.id,
          replacementMode: mode,
        },
      });
      setPendingVersion(null);
    } catch (error) {
      if (error instanceof Error && isRevisionConflict(error)) {
        setRevisionConflictNotice(REVISION_CONFLICT_MESSAGE);
        setSelectionError(REVISION_CONFLICT_MESSAGE);
      } else if (error instanceof Error) {
        setSelectionError(
          getErrorMessage(error, '切换当前定妆图失败，请重试。'),
        );
      } else {
        setSelectionError('切换当前定妆图失败，请重试。');
      }
    }
  }

  function handleRequestSelectVersion(version: CharacterPortraitVersion) {
    if (version.id === character.currentVersionId) {
      return;
    }
    setSelectionError(null);
    if (!character.currentVersionId) {
      void submitPortraitSelection(
        version,
        CurrentPortraitRequestReplacementMode.markStale,
      );
      return;
    }
    setPendingVersion(version);
  }

  function handleCloseImpactDialog() {
    if (selectMutation.isPending) {
      return;
    }
    setPendingVersion(null);
    setSelectionError(null);
  }

  async function handleUploadPortrait(file: File) {
    setUploadError(null);
    setPortraitError(null);
    setUploadPending(true);
    try {
      const asset = await uploadCharacterPortrait(
        projectId,
        character.id,
        file,
      );
      const uploadedVersion =
        asset.versions?.find(
          (version) => version.id === asset.currentVersionId,
        ) ?? asset.versions?.[0];
      if (!uploadedVersion) {
        throw new Error('上传素材未生成可用版本');
      }
      await queryClient.invalidateQueries({
        queryKey: characterQueryKeys.list(projectId),
      });
      handleRequestSelectVersion(uploadedVersion);
    } catch (error) {
      setUploadError(
        error instanceof Error
          ? getErrorMessage(error, '定妆图上传失败，请检查文件后重试。')
          : '定妆图上传失败，请检查文件后重试。',
      );
    } finally {
      setUploadPending(false);
    }
  }

  async function handleCreateVariant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = variantName.trim();
    if (!trimmedName) {
      setVariantError('请输入造型名称');
      return;
    }
    setVariantError(null);
    setVariantPending(true);
    try {
      await createCharacterVariant(character.id, {
        name: trimmedName,
        description: variantDescription.trim(),
        currentVersionId: character.currentVersionId,
        revision: character.revision,
      });
      setVariantName('');
      setVariantDescription('');
      await queryClient.invalidateQueries({
        queryKey: characterQueryKeys.list(projectId),
      });
    } catch (error) {
      setVariantError(
        error instanceof Error
          ? getErrorMessage(error, '造型变体创建失败，请重试。')
          : '造型变体创建失败，请重试。',
      );
    } finally {
      setVariantPending(false);
    }
  }

  const stats = [
    { label: '出场场次', value: character.sceneCount },
    { label: '子分镜', value: character.subshotCount },
    { label: '已出视频', value: character.videoCount },
  ];

  return (
    <>
      <div className="bg-canvas">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line bg-surface px-6 py-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-xl font-semibold text-ink">
                {character.name}
              </h2>
              <CharacterStatusBadge status={character.status} />
            </div>
            <p className="mt-1 text-xs text-faint">
              出场顺序 #{character.appearanceOrder}
              <span className="mx-1.5">·</span>
              更新于 {formatDate(character.updatedAt)}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleToggleStatus()}
            disabled={isPatchPending}
            className={`h-9 shrink-0 rounded border px-4 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${
              character.status === CharacterStatus.active
                ? 'border-line bg-surface text-muted hover:border-faint hover:text-ink'
                : 'border-accent/30 bg-accent-soft text-accent hover:bg-accent-soft/80'
            }`}
          >
            {isStatusPending
              ? '正在更新'
              : character.status === CharacterStatus.active
                ? '停用角色'
                : '激活角色'}
          </button>
        </header>

        {revisionConflictNotice && (
          <div
            role="alert"
            className="border-b border-warning/30 bg-warning/5 px-6 py-3 text-xs leading-5 text-warning"
          >
            {revisionConflictNotice}
          </div>
        )}

        {statusError && (
          <div
            role="alert"
            className="border-b border-danger/20 bg-danger/5 px-6 py-2.5 text-xs text-danger"
          >
            {statusError}
          </div>
        )}

        <dl
          aria-label="角色统计"
          className="grid grid-cols-3 border-b border-line bg-surface"
        >
          {stats.map((stat, index) => (
            <div
              key={stat.label}
              className={`min-w-0 px-6 py-4 ${
                index > 0 ? 'border-l border-line' : ''
              }`}
            >
              <dt className="text-[11px] text-faint">{stat.label}</dt>
              <dd className="mt-1 truncate text-xl font-semibold tabular-nums text-ink">
                {stat.value}
              </dd>
            </div>
          ))}
        </dl>

        <section
          aria-labelledby={`portrait-section-${character.id}`}
          className="border-b border-line bg-surface px-6 py-6"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3
                id={`portrait-section-${character.id}`}
                className="text-sm font-semibold text-ink"
              >
                定妆图
              </h3>
              <p className="mt-0.5 text-xs text-faint">
                当前版本：
                {character.currentVersionId
                  ? currentVersion
                    ? `v${currentVersion.versionNo}`
                    : '已选择'
                  : '未选择'}
                <span className="mx-1.5">·</span>
                版本栈 {character.portraitVersions.length}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <input
                ref={portraitFileRef}
                type="file"
                accept="image/*"
                disabled={uploadPending || isPatchPending}
                className="sr-only"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = '';
                  if (file) {
                    void handleUploadPortrait(file);
                  }
                }}
              />
              <button
                type="button"
                onClick={() => portraitFileRef.current?.click()}
                disabled={uploadPending || isPatchPending}
                className="h-9 shrink-0 rounded border border-line bg-surface px-3 text-sm text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
              >
                {uploadPending ? '正在上传' : '上传定妆图'}
              </button>
              {portraitEstimate !== undefined && (
                <span className="text-[11px] text-faint">
                  预估 {portraitEstimate} 积分
                </span>
              )}
              <button
                type="button"
                onClick={() => void handleGeneratePortraits()}
                disabled={generateDisabled}
                className="h-9 shrink-0 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {generateLabel}
              </button>
            </div>
          </div>

          {portraitRun && (
            <div className="mt-4 rounded-md border border-line bg-canvas px-4 py-3">
              {jobQuery.isLoading && !job && (
                <p role="status" className="text-xs text-muted">
                  正在读取生成任务状态
                </p>
              )}

              {jobQuery.isError && !job && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 text-xs text-danger"
                >
                  <span>任务状态读取失败</span>
                  <button
                    type="button"
                    onClick={() => void jobQuery.refetch()}
                    className="rounded border border-line bg-surface px-2.5 py-1 text-[11px] text-muted hover:text-ink"
                  >
                    重新读取
                  </button>
                </div>
              )}

              {job && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${jobStateTone(job)}`}
                      >
                        {jobStateLabel(job)}
                      </span>
                      {portraitRun.candidateCount !== null && (
                        <span className="text-[11px] text-muted">
                          {portraitRun.candidateCount} 张候选
                        </span>
                      )}
                    </div>
                    {isActiveJobState(job.state) && (
                      <button
                        type="button"
                        onClick={() => void handleCancelPortrait()}
                        disabled={
                          cancelMutation.isPending || job.cancelRequested
                        }
                        className="rounded border border-line bg-surface px-2.5 py-1 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {job.cancelRequested || cancelMutation.isPending
                          ? '取消中'
                          : '取消生成'}
                      </button>
                    )}
                  </div>

                  {isActiveJobState(job.state) && (
                    <div
                      role="progressbar"
                      aria-label="生成定妆进度"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.min(100, Math.max(0, job.progress))}
                      className="h-1.5 overflow-hidden rounded-full bg-subtle"
                    >
                      <div
                        className="h-full rounded-full bg-accent transition-[width]"
                        style={{
                          width: `${Math.min(100, Math.max(0, job.progress))}%`,
                        }}
                      />
                    </div>
                  )}

                  {job.errorMessage && (
                    <p className="text-xs leading-5 text-danger">
                      {job.errorMessage}
                    </p>
                  )}

                  {job.state === JobState.succeeded && (
                    <p role="status" className="text-xs text-success">
                      新版本已加入版本栈
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {portraitError && (
            <div
              role="alert"
              className="mt-4 rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
            >
              {portraitError}
            </div>
          )}

          {uploadError && (
            <div
              role="alert"
              className="mt-4 rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
            >
              {uploadError}
            </div>
          )}

          {selectionError && !pendingVersion && (
            <div
              role="alert"
              className="mt-4 rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
            >
              {selectionError}
            </div>
          )}

          <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(220px,300px)_minmax(0,1fr)]">
            <div className="w-full max-w-[300px] overflow-hidden rounded-lg border border-line bg-subtle xl:max-w-none">
              <div className="aspect-[3/4] w-full">
                {character.currentVersionId ? (
                  <PortraitImage
                    src={assetVersionUrl(
                      character.currentVersionId,
                      'content',
                    )}
                    alt={`${character.name} 当前定妆图`}
                    loading="eager"
                  />
                ) : (
                  <div className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center text-faint">
                    <Icon name="characters" className="h-9 w-9" />
                    <span className="text-xs">尚未选定当前定妆图</span>
                  </div>
                )}
              </div>
              {character.currentVersionId && (
                <div className="flex items-center justify-between border-t border-line bg-surface px-3 py-2 text-xs">
                  <span className="font-medium text-ink">
                    {currentVersion
                      ? `当前版本 v${currentVersion.versionNo}`
                      : '当前版本'}
                  </span>
                  {currentVersion && (
                    <span className="text-faint">
                      {formatDate(currentVersion.createdAt)}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="min-w-0">
              <h4 className="text-xs font-medium text-muted">版本栈</h4>
              {character.portraitVersions.length === 0 ? (
                <div className="mt-2 flex min-h-32 items-center justify-center rounded-lg border border-dashed border-line bg-canvas px-4 text-xs text-faint">
                  暂无定妆版本
                </div>
              ) : (
                <ol className="mt-2 grid grid-cols-2 gap-3 2xl:grid-cols-3">
                  {character.portraitVersions.map((version) => {
                    const isCurrent =
                      version.id === character.currentVersionId;
                    const previewUrl = version.thumbnailKey
                      ? assetVersionUrl(version.id, 'thumbnail')
                      : version.storageKey
                        ? assetVersionUrl(version.id, 'content')
                        : null;
                    const disabled =
                      isCurrent ||
                      isGeneratePending ||
                      selectMutation.isPending;
                    return (
                      <li key={version.id}>
                        <button
                          type="button"
                          onClick={() => handleRequestSelectVersion(version)}
                          disabled={disabled}
                          aria-label={
                            isCurrent
                              ? `版本 v${version.versionNo}，当前定妆图`
                              : `将版本 v${version.versionNo} 设为当前定妆图`
                          }
                          className={`block w-full overflow-hidden rounded-md border text-left transition-colors disabled:cursor-default ${
                            isCurrent
                              ? 'border-accent bg-surface'
                              : 'border-line bg-surface hover:border-faint disabled:opacity-60'
                          }`}
                        >
                          <div className="aspect-[3/4] w-full bg-subtle">
                            <PortraitImage
                              src={previewUrl}
                              alt={`版本 v${version.versionNo} 缩略图`}
                              loading="lazy"
                            />
                          </div>
                          <div className="border-t border-line px-2.5 py-2">
                            <div className="flex items-center justify-between gap-1">
                              <span className="text-xs font-medium text-ink">
                                v{version.versionNo}
                              </span>
                              {isCurrent && (
                                <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent">
                                  当前
                                </span>
                              )}
                            </div>
                            <p className="mt-1 truncate text-[10px] text-faint">
                              {formatDate(version.createdAt)}
                            </p>
                            {!isCurrent && (
                              <p className="mt-1 text-[11px] font-medium text-accent">
                                {isGeneratePending ? '生成中' : '设为当前'}
                              </p>
                            )}
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ol>
              )}
            </div>
          </div>
        </section>

        <section
          aria-labelledby={`variants-section-${character.id}`}
          className="border-b border-line bg-surface px-6 py-6"
        >
          <div className="flex items-center justify-between gap-3">
            <h3
              id={`variants-section-${character.id}`}
              className="text-sm font-semibold text-ink"
            >
              造型变体
            </h3>
            <span className="text-xs text-faint">
              {character.variants.length} 个
            </span>
          </div>
          {character.variants.length === 0 ? (
            <p className="mt-3 text-xs text-faint">暂无造型变体</p>
          ) : (
            <ul className="mt-3 flex flex-wrap gap-2">
              {character.variants.map((variant) => (
                <li
                  key={variant.id}
                  className="rounded border border-line bg-canvas px-3 py-2"
                >
                  <p className="text-xs font-medium text-ink">
                    {variant.name}
                  </p>
                  {variant.description && (
                    <p className="mt-1 max-w-xs text-[11px] text-faint">
                      {variant.description}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
          <form
            onSubmit={(event) => void handleCreateVariant(event)}
            className="mt-4 flex max-w-2xl flex-wrap items-end gap-2"
          >
            <label className="min-w-[180px] flex-1">
              <span className="mb-1 block text-[11px] text-faint">造型名称</span>
              <input
                type="text"
                value={variantName}
                maxLength={200}
                disabled={variantPending}
                onChange={(event) => setVariantName(event.target.value)}
                className="h-8 w-full rounded border border-line bg-surface px-2.5 text-xs focus:border-accent"
              />
            </label>
            <label className="min-w-[220px] flex-[2]">
              <span className="mb-1 block text-[11px] text-faint">造型描述</span>
              <input
                type="text"
                value={variantDescription}
                disabled={variantPending}
                onChange={(event) =>
                  setVariantDescription(event.target.value)
                }
                className="h-8 w-full rounded border border-line bg-surface px-2.5 text-xs focus:border-accent"
              />
            </label>
            <button
              type="submit"
              disabled={variantPending || !variantName.trim()}
              className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:border-faint hover:text-ink disabled:opacity-50"
            >
              {variantPending ? '正在创建' : '新增造型'}
            </button>
          </form>
          {variantError && (
            <p role="alert" className="mt-2 text-xs text-danger">
              {variantError}
            </p>
          )}
        </section>

        <form
          onSubmit={(event) => void handleSave(event)}
          noValidate
          className="border-b border-line bg-surface px-6 py-6"
        >
          <div className="flex items-center justify-between gap-4">
            <h3 className="text-sm font-semibold text-ink">角色信息</h3>
            {saveNotice && (
              <span role="status" className="text-xs text-success">
                {saveNotice}
              </span>
            )}
          </div>

          <div className="mt-4 grid gap-5">
            <div className="max-w-md">
              <label
                htmlFor={`character-name-${character.id}`}
                className="mb-1.5 block text-[13px] font-medium text-ink"
              >
                角色名称
              </label>
              <input
                id={`character-name-${character.id}`}
                type="text"
                value={name}
                maxLength={200}
                disabled={isPatchPending}
                aria-invalid={Boolean(nameError)}
                aria-describedby={
                  nameError ? `character-name-error-${character.id}` : undefined
                }
                onChange={(event) => {
                  setName(event.target.value);
                  if (nameError) {
                    setNameError(null);
                  }
                  clearSaveFeedback();
                }}
                className="h-9 w-full rounded border border-line bg-surface px-3 text-sm text-ink focus:border-accent disabled:bg-subtle"
              />
              {nameError && (
                <p
                  id={`character-name-error-${character.id}`}
                  className="mt-1.5 text-xs text-danger"
                >
                  {nameError}
                </p>
              )}
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between gap-3">
                <span className="text-[13px] font-medium text-ink">别名</span>
                <span className="text-[11px] text-faint">
                  {aliases.length} 个
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {aliases.length === 0 && (
                  <span className="text-xs text-faint">暂无别名</span>
                )}
                {aliases.map((alias) => (
                  <span
                    key={alias}
                    className="inline-flex items-center gap-1 rounded bg-subtle px-2 py-1 text-xs text-ink"
                  >
                    {alias}
                    <button
                      type="button"
                      onClick={() => {
                        setAliases((current) =>
                          current.filter((item) => item !== alias),
                        );
                        clearSaveFeedback();
                      }}
                      disabled={isPatchPending}
                      aria-label={`移除别名 ${alias}`}
                      className="rounded p-0.5 text-faint hover:bg-surface hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <Icon name="close" className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
              <div className="mt-2 flex max-w-md gap-2">
                <input
                  type="text"
                  value={aliasInput}
                  disabled={isPatchPending}
                  onChange={(event) => setAliasInput(event.target.value)}
                  onKeyDown={handleAliasKeyDown}
                  aria-label="添加别名"
                  placeholder="添加别名"
                  className="h-9 min-w-0 flex-1 rounded border border-line bg-surface px-3 text-sm text-ink placeholder:text-faint focus:border-accent disabled:bg-subtle"
                />
                <button
                  type="button"
                  onClick={addAliases}
                  disabled={!aliasInput.trim() || isPatchPending}
                  className="h-9 shrink-0 rounded border border-line bg-surface px-3 text-sm text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
                >
                  添加
                </button>
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between gap-3">
                <label
                  htmlFor={`character-description-${character.id}`}
                  className="text-[13px] font-medium text-ink"
                >
                  角色描述
                </label>
                <span
                  className={`text-[11px] tabular-nums ${
                    descriptionTooLong ? 'text-danger' : 'text-faint'
                  }`}
                >
                  {description.length}/1000
                </span>
              </div>
              <textarea
                id={`character-description-${character.id}`}
                value={description}
                rows={5}
                maxLength={1000}
                disabled={isPatchPending}
                onChange={(event) => {
                  setDescription(event.target.value);
                  clearSaveFeedback();
                }}
                className="w-full resize-y rounded border border-line bg-surface px-3 py-2.5 text-sm leading-6 text-ink focus:border-accent disabled:bg-subtle"
              />
              {descriptionTooLong && (
                <p className="mt-1.5 text-xs text-danger">
                  角色描述不能超过 1000 个字符
                </p>
              )}
            </div>
          </div>

          {saveError && (
            <div
              role="alert"
              className="mt-4 rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
            >
              {saveError}
            </div>
          )}

          <div className="mt-5 flex justify-end">
            <button
              type="submit"
              disabled={
                !isDirty || isPatchPending || descriptionTooLong
              }
              className="h-9 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSavePending ? '正在保存' : '保存修改'}
            </button>
          </div>
        </form>

        <section
          aria-labelledby={`appearances-section-${character.id}`}
          className="bg-surface px-6 py-6"
        >
          <div className="flex items-center justify-between gap-3">
            <h3
              id={`appearances-section-${character.id}`}
              className="text-sm font-semibold text-ink"
            >
              出场场次
            </h3>
            <span className="text-xs text-faint">
              {character.appearances.length} 场
            </span>
          </div>
          {character.appearances.length === 0 ? (
            <p className="mt-3 text-xs text-faint">暂无出场场次</p>
          ) : (
            <ul className="mt-3 grid gap-2 lg:grid-cols-2">
              {character.appearances.map((appearance) => (
                <li key={appearance.sceneId}>
                  <Link
                    to={`/p/${encodeURIComponent(projectId)}/script?scene=${encodeURIComponent(
                      appearance.sceneId,
                    )}`}
                    aria-label={`前往第 ${appearance.sceneNumber} 场 ${appearance.sceneTitle}`}
                    className="flex items-center justify-between gap-3 rounded-md border border-line bg-surface px-3 py-2.5 transition-colors hover:border-faint"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium text-ink">
                        第 {appearance.sceneNumber} 场 · {appearance.sceneTitle}
                      </p>
                      <p className="mt-0.5 text-[11px] text-faint">
                        子分镜 {appearance.subshotCount}
                      </p>
                    </div>
                    <Icon
                      name="chevron-right"
                      className="h-4 w-4 shrink-0 text-faint"
                    />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {pendingVersion && (
        <PortraitImpactDialog
          projectId={projectId}
          characterName={character.name}
          version={pendingVersion}
          impact={impactQuery.data}
          isLoading={impactQuery.isLoading || impactQuery.isFetching}
          impactError={impactQuery.error}
          isSubmitting={selectMutation.isPending}
          submitError={selectionError}
          onClose={handleCloseImpactDialog}
          onConfirm={(mode) =>
            void submitPortraitSelection(pendingVersion, mode)
          }
          onRetryImpact={() => void impactQuery.refetch()}
        />
      )}
    </>
  );
}
