import { useQueries, useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';

import { listScenes } from '@/features/project/api';
import { projectQueryKeys, useProject } from '@/features/project/queries';
import { listSceneScripts } from '@/features/video/api';
import { toApiAssetUrl } from '@/shared/api/client';
import { Icon } from '@/shared/components/Icon';

import type { Script } from '@/shared/contracts';

function formatDuration(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return '时长未知';
  }
  return `${Number.isInteger(value) ? value : value.toFixed(1)} 秒`;
}

function VideoClipCard({
  projectId,
  sceneId,
  script,
}: {
  projectId: string;
  sceneId: string;
  script: Script;
}) {
  const videoUrl = toApiAssetUrl(
    script.currentVideoVersionId
      ? `/asset-versions/${script.currentVideoVersionId}/content`
      : null,
  );
  const storyboardUrl = `/p/${encodeURIComponent(projectId)}/storyboard?scene=${encodeURIComponent(sceneId)}&script=${encodeURIComponent(script.id)}`;

  return (
    <article className="overflow-hidden rounded-lg border border-line bg-surface">
      <div className="flex aspect-video items-center justify-center overflow-hidden bg-ink">
        {videoUrl ? (
          <video
            controls
            preload="metadata"
            className="h-full w-full object-contain"
            src={videoUrl}
          >
            当前浏览器无法播放该视频。
          </video>
        ) : (
          <div className="flex flex-col items-center gap-2 text-white/55">
            <Icon name="video" className="h-8 w-8" />
            <span className="text-xs">尚未生成视频</span>
          </div>
        )}
      </div>
      <div className="p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-medium">
              脚本 {script.number}
            </h3>
            <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted">
              {script.content || '脚本内容为空'}
            </p>
          </div>
          <span
            className={`shrink-0 rounded px-2 py-0.5 text-[11px] ${
              videoUrl
                ? 'bg-success/10 text-success'
                : 'bg-subtle text-faint'
            }`}
          >
            {videoUrl ? '已有视频' : '待生成'}
          </span>
        </div>
        <div className="mt-3 flex items-center justify-between border-t border-line pt-3 text-[11px] text-faint">
          <span>
            {formatDuration(script.totalDuration)} · {script.subshotCount} 个子分镜
          </span>
          <Link to={storyboardUrl} className="text-accent hover:underline">
            打开分镜
          </Link>
        </div>
      </div>
    </article>
  );
}

export function VideoPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const projectQuery = useProject(projectId);
  const scenesQuery = useQuery({
    queryKey: projectQueryKeys.scenes(projectId ?? ''),
    queryFn: ({ signal }) => listScenes(projectId as string, signal),
    enabled: Boolean(projectId),
  });
  const scenes = scenesQuery?.data ?? [];
  const scriptQueries = useQueries({
    queries: scenes.map((scene) => ({
      queryKey: ['scene-scripts', scene.id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        listSceneScripts(scene.id, signal),
    })),
  });

  const groups = scenes.map((scene, index) => ({
    scene,
    scripts: scriptQueries[index]?.data ?? [],
    loading: scriptQueries[index]?.isLoading ?? false,
    error: scriptQueries[index]?.isError ?? false,
    refetch: scriptQueries[index]?.refetch,
  }));
  const totalScripts = groups.reduce(
    (sum, group) => sum + group.scripts.length,
    0,
  );
  const doneScripts = groups.reduce(
    (sum, group) =>
      sum + group.scripts.filter((script) => script.currentVideoVersionId).length,
    0,
  );

  if (!projectId) {
    return null;
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1480px] px-7 py-6">
        <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold">视频</h1>
            <p className="mt-1 text-[13px] text-muted">
              {projectQuery.data?.name ?? '项目'} · 已生成 {doneScripts} /{' '}
              {totalScripts} 个片段
            </p>
          </div>
          <Link
            to={`/p/${encodeURIComponent(projectId)}/storyboard`}
            className="flex items-center gap-1.5 rounded border border-line bg-surface px-3 py-1.5 text-xs text-muted hover:text-ink"
          >
            <Icon name="storyboard" className="h-3.5 w-3.5" />
            返回分镜工作台
          </Link>
        </header>

        {scenesQuery?.isLoading && (
          <p role="status" className="py-16 text-center text-sm text-faint">
            正在读取视频片段
          </p>
        )}
        {scenesQuery?.isError && (
          <div role="alert" className="rounded-lg border border-line bg-surface p-6">
            <p className="text-sm font-medium text-danger">视频列表读取失败</p>
            <button
              type="button"
              onClick={() => void scenesQuery.refetch()}
              className="mt-3 rounded border border-line px-3 py-1.5 text-xs text-muted"
            >
              重新读取
            </button>
          </div>
        )}
        {!scenesQuery?.isLoading &&
          !scenesQuery?.isError &&
          groups.length === 0 && (
            <div className="flex min-h-[360px] flex-col items-center justify-center rounded-lg border border-dashed border-line bg-surface text-center">
              <Icon name="video" className="h-7 w-7 text-faint" />
              <p className="mt-3 text-sm font-medium text-muted">还没有视频片段</p>
              <Link
                to={`/p/${encodeURIComponent(projectId)}/script`}
                className="mt-3 text-xs text-accent hover:underline"
              >
                先拆分场次
              </Link>
            </div>
          )}

        <div className="space-y-8">
          {groups.map(({ scene, scripts, loading, error, refetch }) => (
            <section key={scene.id}>
              <div className="mb-3 flex items-center gap-2">
                <span className="flex h-6 min-w-6 items-center justify-center rounded bg-subtle px-1.5 text-[11px] font-medium text-muted">
                  {scene.number}
                </span>
                <h2 className="text-sm font-medium">{scene.title}</h2>
                <span className="text-xs text-faint">
                  {scripts.length} 个脚本
                </span>
              </div>
              {loading ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {Array.from({ length: 2 }, (_, index) => (
                    <div
                      key={index}
                      className="aspect-video animate-pulse rounded-lg bg-subtle"
                    />
                  ))}
                </div>
              ) : error ? (
                <div
                  role="alert"
                  className="rounded-lg border border-danger/20 bg-surface px-5 py-6 text-center text-xs text-danger"
                >
                  分镜脚本读取失败
                  <button
                    type="button"
                    onClick={() => void refetch?.()}
                    className="ml-2 rounded border border-line px-2 py-0.5 text-muted"
                  >
                    重试
                  </button>
                </div>
              ) : scripts.length === 0 ? (
                <div className="rounded-lg border border-dashed border-line bg-surface px-5 py-8 text-center text-xs text-faint">
                  该场次尚未生成分镜脚本
                </div>
              ) : (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {scripts.map((script) => (
                    <VideoClipCard
                      key={script.id}
                      projectId={projectId}
                      sceneId={scene.id}
                      script={script}
                    />
                  ))}
                </div>
              )}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
