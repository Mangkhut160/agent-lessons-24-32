import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import { useProject } from '@/features/project/queries';
import {
  shouldDiscardIdempotencyKey,
  useStableIdempotencyKey,
} from '@/shared/api/idempotency';
import { usePointEstimates } from '@/shared/costs/queries';

import { ConfirmDialog } from './ConfirmDialog';
import { JobStatusBanner } from './JobStatusBanner';
import { SceneTable } from './SceneTable';
import { SourceInputPanel } from './SourceInputPanel';
import { getErrorMessage, getJobIdentifier } from './api';
import {
  useGenerateScenes,
  useScenes,
  useUpdateProjectSource,
} from './queries';
import { MAX_SOURCE_LENGTH } from './sourceText';

interface TrackedJob {
  id: string;
  label: string;
}

interface ScriptWorkspaceProps {
  /** 路由之外复用时可直接传入项目 ID；常规路由元素无需传参。 */
  projectId?: string;
}

export function ScriptWorkspace({ projectId: projectIdProp }: ScriptWorkspaceProps) {
  const params = useParams<{ projectId: string }>();
  const [searchParams] = useSearchParams();
  const projectId = projectIdProp ?? params.projectId;
  const requestedSceneId = searchParams.get('scene');
  const projectQuery = useProject(projectId);
  const scenesQuery = useScenes(projectId);
  const pointEstimates = usePointEstimates();
  const updateProjectSource = useUpdateProjectSource(projectId);
  const generateScenes = useGenerateScenes(projectId ?? '');
  const sceneGenerateKeys = useStableIdempotencyKey('scene-generate');
  const sourceTextareaRef = useRef<HTMLTextAreaElement>(null);
  const initializedProjectRef = useRef<string | null>(null);

  const [sourceDraft, setSourceDraft] = useState('');
  const [sourceError, setSourceError] = useState<string | null>(null);
  const [sourceNotice, setSourceNotice] = useState<string | null>(null);
  const [replaceExisting, setReplaceExisting] = useState(false);
  const [replaceConfirmOpen, setReplaceConfirmOpen] = useState(false);
  const [trackedJob, setTrackedJob] = useState<TrackedJob | null>(null);

  useEffect(() => {
    initializedProjectRef.current = null;
    setSourceDraft('');
    setSourceError(null);
    setSourceNotice(null);
    setReplaceExisting(false);
    setReplaceConfirmOpen(false);
    setTrackedJob(null);
  }, [projectId]);

  useEffect(() => {
    if (
      projectId &&
      projectQuery.data &&
      initializedProjectRef.current !== projectId
    ) {
      initializedProjectRef.current = projectId;
      const storedDraft =
        typeof window === 'undefined'
          ? null
          : window.sessionStorage.getItem(`source-draft:${projectId}`);
      setSourceDraft(storedDraft ?? projectQuery.data.originalText);
    }
  }, [projectId, projectQuery.data]);

  useEffect(() => {
    if (
      typeof window === 'undefined' ||
      !projectId ||
      initializedProjectRef.current !== projectId
    ) {
      return;
    }
    window.sessionStorage.setItem(`source-draft:${projectId}`, sourceDraft);
  }, [projectId, sourceDraft]);

  const project = projectQuery.data;
  const scenes = scenesQuery.data ?? [];
  const sourceDirty =
    Boolean(project) && sourceDraft !== (project?.originalText ?? '');
  const confirmedCount = scenes.filter((scene) => scene.confirmed).length;
  const sourceSaving = updateProjectSource.isPending;
  const generating = generateScenes.isPending;

  function handleTrackJob(jobId: string, label: string) {
    setTrackedJob({ id: jobId, label });
  }

  function handleRefreshScenes(): Promise<unknown> {
    return scenesQuery.refetch();
  }

  async function handleSaveSource() {
    if (!project) {
      return;
    }
    setSourceError(null);
    setSourceNotice(null);
    try {
      await updateProjectSource.mutateAsync({
        revision: project.revision,
        originalText: sourceDraft,
      });
      window.sessionStorage.removeItem(`source-draft:${projectId ?? ''}`);
      setSourceNotice('原文已保存');
    } catch (error) {
      setSourceError(
        getErrorMessage(error, '原文保存失败，请检查网络后重试。'),
      );
    }
  }

  async function executeGeneration() {
    if (!projectId || !project) {
      return;
    }
    setSourceError(null);
    setSourceNotice(null);
    try {
      let revision = project.revision;
      if (sourceDirty) {
        const savedProject = await updateProjectSource.mutateAsync({
          revision,
          originalText: sourceDraft,
        });
        window.sessionStorage.removeItem(`source-draft:${projectId}`);
        revision = savedProject.revision;
      }
      const job = await generateScenes.mutateAsync({
        projectId,
        text: sourceDraft,
        revision,
        replaceExisting,
        idempotencyKey: sceneGenerateKeys.getKey(
          'scene',
          `${projectId}:${replaceExisting}:${sourceDraft}`,
        ),
      });
      sceneGenerateKeys.clear('scene');
      setTrackedJob({
        id: getJobIdentifier(job),
        label: replaceExisting ? '重新生成场次' : '生成场次',
      });
      setReplaceConfirmOpen(false);
    } catch (error) {
      if (shouldDiscardIdempotencyKey(error)) {
        sceneGenerateKeys.clear('scene');
      }
      setReplaceConfirmOpen(false);
      setSourceError(
        getErrorMessage(error, '场次生成任务未创建，请检查输入后重试。'),
      );
    }
  }

  function handleRequestGenerate() {
    if (!sourceDraft.trim()) {
      setSourceError('请输入小说正文、梗概或一句话需求后再生成场次。');
      return;
    }
    if (sourceDraft.length > MAX_SOURCE_LENGTH) {
      setSourceError('单次输入上限为 30,000 字，请按章节拆分后分别导入。');
      return;
    }
    if (replaceExisting && scenes.length > 0) {
      setReplaceConfirmOpen(true);
      return;
    }
    void executeGeneration();
  }

  if (!projectId) {
    return (
      <div className="p-6">
        <div
          role="alert"
          className="rounded-lg border border-danger/25 bg-danger/5 px-4 py-3 text-sm text-danger"
        >
          缺少项目 ID，无法打开剧本工作台。
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-full flex-col">
      <header className="border-b border-line bg-surface px-6 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold text-ink">剧本工作台</h1>
            <p className="mt-1 truncate text-xs text-muted">
              {project
                ? `${project.name} · 维护原文与场次表`
                : '正在读取项目信息'}
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="rounded border border-line bg-canvas px-2.5 py-1 text-muted">
              场次 <strong className="font-medium text-ink">{scenes.length}</strong>
            </span>
            <span className="rounded border border-line bg-canvas px-2.5 py-1 text-muted">
              已确认{' '}
              <strong className="font-medium text-ink">{confirmedCount}</strong>
            </span>
          </div>
        </div>
      </header>

      {projectQuery.isLoading && !project && (
        <div
          role="status"
          className="px-6 py-10 text-center text-sm text-faint"
        >
          正在读取项目
        </div>
      )}

      {projectQuery.isError && (
        <div className="px-6 py-6">
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/25 bg-danger/5 px-4 py-3 text-xs leading-5 text-danger"
          >
            <span>
              {getErrorMessage(projectQuery.error, '项目读取失败，请稍后重试。')}
            </span>
            <button
              type="button"
              onClick={() => void projectQuery.refetch()}
              className="rounded border border-line bg-surface px-3 py-1.5 text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        </div>
      )}

      {project && (
        <>
          <SourceInputPanel
            textareaRef={sourceTextareaRef}
            draft={sourceDraft}
            dirty={sourceDirty}
            saving={sourceSaving}
            generating={generating}
            hasScenes={scenes.length > 0}
            replaceExisting={replaceExisting}
            error={sourceError}
            notice={sourceNotice}
            onDraftChange={(value) => {
              setSourceDraft(value);
              setSourceNotice(null);
              if (sourceError) {
                setSourceError(null);
              }
            }}
            onReplaceExistingChange={setReplaceExisting}
            onSave={() => void handleSaveSource()}
            onGenerate={handleRequestGenerate}
            generateEstimate={pointEstimates.data?.['scene.generate']}
          />

          {trackedJob && (
            <JobStatusBanner
              jobId={trackedJob.id}
              label={trackedJob.label}
              projectId={projectId}
              onClose={() => setTrackedJob(null)}
            />
          )}

          <SceneTable
            projectId={projectId}
            projectRevision={project.revision}
            scenes={scenes}
            loading={scenesQuery.isLoading}
            refreshing={scenesQuery.isFetching}
            error={
              scenesQuery.isError
                ? getErrorMessage(
                    scenesQuery.error,
                    '场次读取失败，请稍后重试。',
                  )
                : null
            }
            onRefreshScenes={handleRefreshScenes}
            onFocusSource={() => {
              sourceTextareaRef.current?.focus();
              sourceTextareaRef.current?.scrollIntoView({
                block: 'center',
                behavior: 'smooth',
              });
            }}
            onTrackJob={handleTrackJob}
            highlightSceneId={requestedSceneId}
          />
        </>
      )}

      {replaceConfirmOpen && (
        <ConfirmDialog
          title="替换现有场次"
          description={`将作废当前 ${scenes.length} 个场次及其关联的脚本、子分镜、关键帧与视频，然后生成新的场次表。此操作无法撤销。`}
          confirmLabel="确认替换并生成"
          pending={generating || sourceSaving}
          danger
          onConfirm={() => void executeGeneration()}
          onClose={() => setReplaceConfirmOpen(false)}
        />
      )}
    </div>
  );
}
