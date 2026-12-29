import { useCallback, useEffect, useState } from 'react';

import { Icon } from '@/shared/components/Icon';

import { SceneRow } from './SceneRow';
import { getErrorMessage } from './api';
import { useCreateScene, useReorderScenes } from './queries';

import type { Scene, SceneCreate } from '@/shared/contracts';

const EMPTY_SCENE_PAYLOAD: SceneCreate = {
  title: '',
  location: null,
  characters: [],
  conflict: '',
  summary: '',
};

interface SceneTableProps {
  projectId: string;
  projectRevision: number;
  scenes: Scene[];
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  onRefreshScenes: () => Promise<unknown>;
  onFocusSource: () => void;
  onTrackJob: (jobId: string, label: string) => void;
  highlightSceneId?: string | null;
}

export function SceneTable({
  projectId,
  projectRevision,
  scenes,
  loading,
  refreshing,
  error,
  onRefreshScenes,
  onFocusSource,
  onTrackJob,
  highlightSceneId,
}: SceneTableProps) {
  const createSceneMutation = useCreateScene(projectId);
  const reorderMutation = useReorderScenes(projectId);
  const [tableError, setTableError] = useState<string | null>(null);
  const [focusSceneId, setFocusSceneId] = useState<string | null>(null);
  const [busySceneIds, setBusySceneIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (
      !highlightSceneId ||
      scenes.length === 0 ||
      !scenes.some((scene) => scene.id === highlightSceneId)
    ) {
      return;
    }
    document
      .getElementById(`scene-row-${highlightSceneId}`)
      ?.scrollIntoView({ block: 'center' });
    setFocusSceneId(highlightSceneId);
  }, [highlightSceneId, scenes]);

  const handleBusyChange = useCallback((sceneId: string, busy: boolean) => {
    setBusySceneIds((current) => {
      const hasScene = current.has(sceneId);
      if (hasScene === busy) {
        return current;
      }
      const next = new Set(current);
      if (busy) {
        next.add(sceneId);
      } else {
        next.delete(sceneId);
      }
      return next;
    });
  }, []);

  const handleAutoFocusHandled = useCallback(() => {
    setFocusSceneId(null);
  }, []);

  async function handleCreate() {
    setTableError(null);
    try {
      const scene = await createSceneMutation.mutateAsync(EMPTY_SCENE_PAYLOAD);
      setFocusSceneId(scene.id);
    } catch (createError) {
      setTableError(
        getErrorMessage(createError, '新增场次失败，请稍后重试。'),
      );
    }
  }

  async function handleMove(sceneId: string, direction: -1 | 1) {
    const currentIndex = scenes.findIndex((scene) => scene.id === sceneId);
    const targetIndex = currentIndex + direction;
    if (
      currentIndex < 0 ||
      targetIndex < 0 ||
      targetIndex >= scenes.length
    ) {
      return;
    }
    const reordered = [...scenes];
    const [moved] = reordered.splice(currentIndex, 1);
    if (!moved) {
      return;
    }
    reordered.splice(targetIndex, 0, moved);
    setTableError(null);
    try {
      await reorderMutation.mutateAsync({
        revision: projectRevision,
        sceneIds: reordered.map((scene) => scene.id),
      });
    } catch (reorderError) {
      setTableError(
        getErrorMessage(
          reorderError,
          '场次排序保存失败，请重新读取后再试。',
        ),
      );
    }
  }

  const reorderLocked =
    reorderMutation.isPending || busySceneIds.size > 0;
  const visibleError = error ?? tableError;

  return (
    <section className="px-6 py-5">
      <div className="overflow-hidden rounded-lg border border-line bg-surface">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3.5">
          <div>
            <div className="flex items-baseline gap-2">
              <h2 className="text-[15px] font-semibold text-ink">场次表</h2>
              <span className="text-xs tabular-nums text-faint">
                {scenes.length} 场
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void onRefreshScenes()}
              disabled={refreshing || loading}
              className="h-8 rounded border border-line bg-surface px-3 text-[12px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              {refreshing ? '刷新中' : '刷新'}
            </button>
            <button
              type="button"
              onClick={() => void handleCreate()}
              disabled={createSceneMutation.isPending || loading}
              className="flex h-8 items-center gap-1.5 rounded bg-accent px-3 text-[12px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Icon name="plus" className="h-3.5 w-3.5" />
              {createSceneMutation.isPending ? '正在新增' : '新增场次'}
            </button>
          </div>
        </header>

        {visibleError && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 border-b border-danger/20 bg-danger/5 px-4 py-2.5 text-xs leading-5 text-danger"
          >
            <span>{visibleError}</span>
            <button
              type="button"
              onClick={() => {
                setTableError(null);
                void onRefreshScenes();
              }}
              className="rounded border border-line bg-surface px-2 py-1 text-[11px] text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        )}

        {loading && scenes.length === 0 && (
          <p
            role="status"
            className="px-4 py-12 text-center text-xs text-faint"
          >
            正在读取场次
          </p>
        )}

        {!loading && !visibleError && scenes.length === 0 && (
          <div className="flex min-h-[260px] flex-col items-center justify-center px-6 py-10 text-center">
            <p className="text-sm font-medium text-ink">还没有场次</p>
            <div className="mt-4 flex items-center gap-2">
              <button
                type="button"
                onClick={onFocusSource}
                className="h-8 rounded border border-line bg-surface px-3.5 text-[12px] text-muted hover:border-faint hover:text-ink"
              >
                去写剧本
              </button>
              <button
                type="button"
                onClick={() => void handleCreate()}
                disabled={createSceneMutation.isPending}
                className="flex h-8 items-center gap-1.5 rounded bg-accent px-3.5 text-[12px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Icon name="plus" className="h-3.5 w-3.5" />
                新增场次
              </button>
            </div>
          </div>
        )}

        {scenes.length > 0 && (
          <div className="max-h-[calc(100vh-310px)] overflow-auto">
            <table
              aria-label="场次表"
              className="w-full min-w-[1240px] border-collapse text-left"
            >
              <colgroup>
                <col className="w-[96px]" />
                <col className="w-[170px]" />
                <col className="w-[130px]" />
                <col className="w-[180px]" />
                <col className="w-[210px]" />
                <col className="w-[260px]" />
                <col className="w-[128px]" />
                <col className="w-[250px]" />
              </colgroup>
              <thead className="sticky top-0 z-10 bg-subtle">
                <tr>
                  {[
                    '场次',
                    '标题',
                    '地点',
                    '出场人物',
                    '冲突',
                    '梗概',
                    '状态 / 分镜',
                    '操作',
                  ].map((label) => (
                    <th
                      key={label}
                      scope="col"
                      className="border-b border-line px-3 py-2.5 text-[11px] font-medium text-muted"
                    >
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {scenes.map((scene, index) => (
                  <SceneRow
                    key={scene.id}
                    scene={scene}
                    index={index}
                    total={scenes.length}
                    projectId={projectId}
                    reorderPending={reorderLocked}
                    autoFocusTitle={focusSceneId === scene.id}
                    onMove={(sceneId, direction) =>
                      void handleMove(sceneId, direction)
                    }
                    onRefreshScenes={onRefreshScenes}
                    onBusyChange={handleBusyChange}
                    onAutoFocusHandled={handleAutoFocusHandled}
                    onTrackJob={onTrackJob}
                    highlighted={highlightSceneId === scene.id}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
