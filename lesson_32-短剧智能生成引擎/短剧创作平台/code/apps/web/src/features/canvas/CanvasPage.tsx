import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useEffect, useMemo, useState } from 'react';

import { useProjectAssets } from '@/features/assets/queries';
import { listScenes } from '@/features/project/api';
import { projectQueryKeys } from '@/features/project/queries';
import {
  createCanvasReference,
  listProjectReferences,
  listSceneScripts,
  listScriptSubshots,
} from '@/features/canvas/api';
import { toApiAssetUrl } from '@/shared/api/client';
import { Icon } from '@/shared/components/Icon';
import {
  AssetKind,
  ReferenceRole,
  ReferenceTargetType,
} from '@/shared/contracts';

import type { Asset, Reference, Subshot } from '@/shared/contracts';

const ALL_ASSET_FILTERS = { group: 'all' };

function timeRange(start: number, end: number): string {
  return `${start.toFixed(1)}–${end.toFixed(1)}s`;
}

function roleForAsset(asset: Asset): ReferenceRole {
  if (asset.kind === AssetKind.video) {
    return ReferenceRole.motion;
  }
  if (asset.kind === AssetKind.audio) {
    return ReferenceRole.audio;
  }
  return ReferenceRole.keyframe;
}

function assetTitle(asset: Asset): string {
  return asset.originalName?.trim() || asset.description.trim() || '素材';
}

export function CanvasPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [selectedSubshots, setSelectedSubshots] = useState<Set<string>>(
    new Set(),
  );
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [canvasError, setCanvasError] = useState<string | null>(null);
  const scenesQuery = useQuery({
    queryKey: projectQueryKeys.scenes(projectId ?? ''),
    queryFn: ({ signal }) => listScenes(projectId as string, signal),
    enabled: Boolean(projectId),
  });
  const scenes = scenesQuery.data ?? [];
  const sceneId = searchParams.get('scene') || scenes[0]?.id || '';
  const requestedScriptId = searchParams.get('script');
  const scene = scenes.find((item) => item.id === sceneId) ?? scenes[0];

  const scriptsQuery = useQuery({
    queryKey: ['canvas-scripts', scene?.id ?? ''],
    queryFn: ({ signal }) => listSceneScripts(scene?.id as string, signal),
    enabled: Boolean(scene?.id),
  });
  const scripts = scriptsQuery.data ?? [];
  const assetsQuery = useProjectAssets(projectId, ALL_ASSET_FILTERS);
  const referencesQuery = useQuery({
    queryKey: ['canvas-references', projectId ?? ''],
    queryFn: ({ signal }) =>
      listProjectReferences(projectId as string, signal),
    enabled: Boolean(projectId),
  });
  const assets = assetsQuery.data ?? [];
  const references = referencesQuery.data?.effective ?? [];
  const subshotQueries = useQueries({
    queries: scripts.map((script) => ({
      queryKey: ['canvas-subshots', script.id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        listScriptSubshots(script.id, signal),
    })),
  });
  const subshotsById = useMemo(() => {
    const result = new Map<string, Subshot>();
    for (const query of subshotQueries) {
      for (const subshot of query.data ?? []) {
        result.set(subshot.id, subshot);
      }
    }
    return result;
  }, [subshotQueries]);
  const referencesByTarget = useMemo(() => {
    const result = new Map<string, Reference[]>();
    for (const reference of references) {
      const current = result.get(reference.targetId) ?? [];
      current.push(reference);
      result.set(reference.targetId, current);
    }
    return result;
  }, [references]);
  const selectedAsset =
    assets.find((asset) => asset.id === selectedAssetId) ?? null;
  const mountMutation = useMutation({
    mutationFn: async ({
      asset,
      subshots,
    }: {
      asset: Asset;
      subshots: Subshot[];
    }) => {
      for (const subshot of subshots) {
        await createCanvasReference({
          targetType: ReferenceTargetType.subshot,
          targetId: subshot.id,
          revision: subshot.revision,
          assetId: asset.id,
          assetVersionId:
            asset.currentVersionId ??
            asset.thumbnailVersionId ??
            asset.versions?.[0]?.id,
          role: roleForAsset(asset),
          isFirst: false,
        });
      }
    },
    onSuccess: async () => {
      setCanvasError(null);
      await queryClient.invalidateQueries();
    },
    onError: (error) => {
      setCanvasError(error.message || '素材挂载失败，请重试。');
    },
  });

  function mountAssetToSubshots(asset: Asset, subshotIds: string[]) {
    const targets = subshotIds
      .map((subshotId) => subshotsById.get(subshotId))
      .filter((subshot): subshot is Subshot => Boolean(subshot));
    if (targets.length > 0) {
      mountMutation.mutate({ asset, subshots: targets });
    }
  }

  useEffect(() => {
    setSelectedSubshots(new Set());
    setSelectedAssetId(null);
    setCanvasError(null);
  }, [sceneId]);

  useEffect(() => {
    if (!requestedScriptId) {
      return;
    }
    const node = document.getElementById(`canvas-script-${requestedScriptId}`);
    node?.scrollIntoView({ block: 'center', inline: 'center' });
  }, [requestedScriptId, scripts.length]);

  function toggleSubshot(subshotId: string) {
    setSelectedSubshots((current) => {
      const next = new Set(current);
      if (next.has(subshotId)) {
        next.delete(subshotId);
      } else {
        next.add(subshotId);
      }
      return next;
    });
  }

  if (!projectId) {
    return null;
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex h-16 shrink-0 items-center justify-between border-b border-line bg-surface px-6">
        <h1 className="text-base font-semibold">画布</h1>
        <div className="flex items-center gap-2">
          {selectedAsset && selectedSubshots.size > 0 && (
            <button
              type="button"
              onClick={() =>
                mountAssetToSubshots(selectedAsset, [...selectedSubshots])
              }
              disabled={mountMutation.isPending}
              className="rounded bg-accent px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
            >
              {mountMutation.isPending
                ? '正在挂载'
                : `挂载到 ${selectedSubshots.size} 个子分镜`}
            </button>
          )}
          {selectedSubshots.size > 0 && (
            <Link
              to={`/p/${encodeURIComponent(projectId)}/storyboard?scene=${encodeURIComponent(scene?.id ?? '')}`}
              className="rounded border border-line bg-surface px-3 py-1.5 text-xs text-muted hover:text-ink"
            >
              在分镜中打开
            </Link>
          )}
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="w-48 shrink-0 overflow-y-auto border-r border-line bg-surface p-3">
          <p className="mb-2 px-2 text-[11px] font-medium text-faint">场次</p>
          <div className="space-y-1">
            {scenes.map((item) => {
              const active = item.id === scene?.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setSearchParams({ scene: item.id });
                    setSelectedSubshots(new Set());
                  }}
                  className={`flex w-full items-center gap-2 rounded px-2 py-2 text-left text-xs ${
                    active
                      ? 'bg-accent-soft font-medium text-accent'
                      : 'text-muted hover:bg-subtle hover:text-ink'
                  }`}
                >
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-surface text-[10px] text-faint">
                    {item.number}
                  </span>
                  <span className="truncate">{item.title}</span>
                </button>
              );
            })}
          </div>
        </aside>

        <main className="min-w-0 flex-1 overflow-auto bg-canvas p-6">
          {canvasError && (
            <div
              role="alert"
              className="mb-4 flex items-center justify-between rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs text-danger"
            >
              <span>{canvasError}</span>
              <button
                type="button"
                onClick={() => setCanvasError(null)}
                className="text-danger"
                aria-label="关闭画布错误提示"
              >
                ×
              </button>
            </div>
          )}
          {referencesQuery.isError && (
            <div
              role="alert"
              className="mb-4 flex items-center justify-between rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs text-danger"
            >
              <span>引用关系读取失败</span>
              <button
                type="button"
                onClick={() => void referencesQuery.refetch()}
                className="rounded border border-danger/30 px-2 py-0.5"
              >
                重新读取
              </button>
            </div>
          )}
          {scenesQuery.isLoading && (
            <p role="status" className="py-16 text-center text-sm text-faint">
              正在读取场景关系
            </p>
          )}
          {scenesQuery.isError && (
            <div role="alert" className="rounded-lg bg-surface p-6 text-sm text-danger">
              场景读取失败
            </div>
          )}
          {!scenesQuery.isLoading && !scenesQuery.isError && !scene && (
            <div className="flex min-h-[420px] flex-col items-center justify-center rounded-lg border border-dashed border-line bg-surface text-center">
              <Icon name="canvas" className="h-8 w-8 text-faint" />
              <p className="mt-3 text-sm font-medium text-muted">暂无场次关系</p>
              <Link
                to={`/p/${encodeURIComponent(projectId)}/script`}
                className="mt-3 text-xs text-accent hover:underline"
              >
                前往剧本工作台
              </Link>
            </div>
          )}

          {scene && (
            <div className="flex min-w-[1240px] items-start gap-6">
              <section
                aria-label="素材节点"
                className="w-52 shrink-0 rounded-lg border border-line bg-surface p-3"
              >
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="text-[11px] font-medium text-faint">素材</h2>
                  <span className="text-[10px] text-faint">
                    {assets.length}
                  </span>
                </div>
                {assetsQuery.isLoading && (
                  <div className="space-y-2">
                    {Array.from({ length: 4 }, (_, index) => (
                      <div
                        key={index}
                        className="h-16 animate-pulse rounded bg-subtle"
                      />
                    ))}
                  </div>
                )}
                {assetsQuery.isError && (
                  <div role="alert" className="text-[11px] text-danger">
                    素材读取失败
                  </div>
                )}
                {!assetsQuery.isLoading && assets.length === 0 && (
                  <p className="py-6 text-center text-[11px] text-faint">
                    暂无素材
                  </p>
                )}
                <div className="max-h-[calc(100vh-230px)] space-y-2 overflow-y-auto">
                  {assets.map((asset) => {
                    const preview = toApiAssetUrl(asset.thumbnailUrl);
                    const selected = selectedAssetId === asset.id;
                    return (
                      <button
                        key={asset.id}
                        type="button"
                        draggable
                        aria-pressed={selected}
                        onClick={() =>
                          setSelectedAssetId(selected ? null : asset.id)
                        }
                        onDragStart={(event) => {
                          event.dataTransfer.effectAllowed = 'copy';
                          event.dataTransfer.setData(
                            'application/x-canvas-asset',
                            asset.id,
                          );
                        }}
                        className={`flex w-full items-center gap-2 rounded border p-2 text-left ${
                          selected
                            ? 'border-accent bg-accent-soft'
                            : 'border-line hover:border-faint'
                        }`}
                      >
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded bg-subtle">
                          {preview && asset.kind !== AssetKind.audio ? (
                            <img
                              src={preview}
                              alt=""
                              loading="lazy"
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <Icon
                              name="assets"
                              className="h-4 w-4 text-faint"
                            />
                          )}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11px] font-medium">
                            {assetTitle(asset)}
                          </span>
                          <span className="mt-0.5 block text-[10px] text-faint">
                            {asset.referenceCount} 处引用
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="w-56 shrink-0 rounded-lg border border-line bg-surface p-4 shadow-sm">
                <div className="mb-3 flex items-center justify-between">
                  <span className="text-[11px] font-medium text-faint">场次</span>
                  <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted">
                    {scene.confirmed ? '已确认' : '待确认'}
                  </span>
                </div>
                <h2 className="text-base font-semibold">
                  {scene.number}. {scene.title}
                </h2>
                <p className="mt-2 line-clamp-2 text-xs leading-5 text-muted">
                  {scene.summary || scene.conflict || '暂无概要'}
                </p>
                <div className="mt-4 flex flex-wrap gap-1">
                  {scene.characters.slice(0, 4).map((character) => (
                    <span
                      key={character}
                      className="rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted"
                    >
                      {character}
                    </span>
                  ))}
                </div>
              </section>

              <div className="flex-1 space-y-5 border-l border-line pl-8">
                {scriptsQuery.isLoading && (
                  <p role="status" className="text-xs text-faint">
                    正在读取分镜脚本
                  </p>
                )}
                {scriptsQuery.isError && (
                  <div role="alert" className="rounded-lg bg-surface p-5 text-xs text-danger">
                    <p>分镜脚本读取失败</p>
                    <button
                      type="button"
                      onClick={() => void scriptsQuery.refetch()}
                      className="mt-2 rounded border border-line px-2.5 py-1 text-muted"
                    >
                      重新读取
                    </button>
                  </div>
                )}
                {!scriptsQuery.isLoading &&
                  !scriptsQuery.isError &&
                  scripts.length === 0 && (
                  <div className="rounded-lg border border-dashed border-line bg-surface p-8 text-center text-xs text-faint">
                    该场次还没有分镜脚本
                  </div>
                )}
                {scripts.map((script, scriptIndex) => {
                  const subshots = subshotQueries[scriptIndex]?.data ?? [];
                  const highlighted = script.id === requestedScriptId;
                  return (
                    <div key={script.id} className="flex items-start gap-7">
                      <Link
                        id={`canvas-script-${script.id}`}
                        to={`/p/${encodeURIComponent(projectId)}/storyboard?scene=${encodeURIComponent(scene.id)}&script=${encodeURIComponent(script.id)}`}
                        aria-current={highlighted ? 'true' : undefined}
                        className={`w-56 shrink-0 rounded-lg border bg-surface p-3.5 shadow-sm transition-colors hover:border-accent ${
                          highlighted
                            ? 'border-accent ring-2 ring-accent/15'
                            : 'border-line'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-[11px] text-faint">
                            脚本 {script.number}
                          </span>
                          <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted">
                            {script.subshotCount} 镜
                          </span>
                        </div>
                        <p className="mt-2 line-clamp-3 text-xs leading-5">
                          {script.content || '脚本内容为空'}
                        </p>
                        <div className="mt-3 flex items-center justify-between text-[10px] text-faint">
                          <span>{script.totalDuration.toFixed(1)} 秒</span>
                          <span
                            className={
                              script.currentVideoVersionId
                                ? 'text-success'
                                : undefined
                            }
                          >
                            {script.currentVideoVersionId ? '已有视频' : '待生成'}
                          </span>
                        </div>
                      </Link>

                      <div className="min-w-0 flex-1">
                        {subshotQueries[scriptIndex]?.isLoading ? (
                          <div className="h-24 animate-pulse rounded-lg bg-subtle" />
                        ) : subshotQueries[scriptIndex]?.isError ? (
                          <div
                            role="alert"
                            className="rounded-lg border border-danger/20 bg-surface px-4 py-5 text-center text-[11px] text-danger"
                          >
                            子分镜读取失败
                            <button
                              type="button"
                              onClick={() =>
                                void subshotQueries[scriptIndex]?.refetch()
                              }
                              className="ml-2 rounded border border-line px-2 py-0.5 text-muted"
                            >
                              重试
                            </button>
                          </div>
                        ) : subshots.length === 0 ? (
                          <div className="rounded-lg border border-dashed border-line bg-surface px-4 py-6 text-center text-[11px] text-faint">
                            尚未拆分子分镜
                          </div>
                        ) : (
                          <div className="grid grid-cols-3 gap-3">
                            {subshots.map((subshot) => {
                              const selected = selectedSubshots.has(subshot.id);
                              const subshotReferences =
                                referencesByTarget.get(subshot.id) ?? [];
                              const frameUrl = toApiAssetUrl(
                                subshot.firstFrameVersionId
                                  ? `/asset-versions/${subshot.firstFrameVersionId}/thumbnail`
                                  : null,
                              );
                              return (
                                <button
                                  key={subshot.id}
                                  type="button"
                                  aria-pressed={selected}
                                  onClick={() => toggleSubshot(subshot.id)}
                                  aria-label={`子分镜 ${subshot.number}，${timeRange(subshot.start, subshot.end)}`}
                                  onDragOver={(event) => {
                                    if (
                                      event.dataTransfer.types.includes(
                                        'application/x-canvas-asset',
                                      )
                                    ) {
                                      event.preventDefault();
                                      event.dataTransfer.dropEffect = 'copy';
                                    }
                                  }}
                                  onDrop={(event) => {
                                    event.preventDefault();
                                    const assetId =
                                      event.dataTransfer.getData(
                                        'application/x-canvas-asset',
                                      );
                                    const asset = assets.find(
                                      (item) => item.id === assetId,
                                    );
                                    if (asset) {
                                      mountAssetToSubshots(asset, [subshot.id]);
                                    }
                                  }}
                                  className={`overflow-hidden rounded-md border bg-surface text-left transition-colors ${
                                    selected
                                      ? 'border-accent ring-1 ring-accent/20'
                                      : 'border-line hover:border-faint'
                                  }`}
                                >
                                  <div className="flex aspect-video items-center justify-center overflow-hidden bg-subtle">
                                    {frameUrl ? (
                                      <img
                                        src={frameUrl}
                                        alt=""
                                        loading="lazy"
                                        className="h-full w-full object-cover"
                                      />
                                    ) : (
                                      <Icon
                                        name="storyboard"
                                        className="h-5 w-5 text-faint"
                                      />
                                    )}
                                  </div>
                                  <div className="p-2.5">
                                    <div className="flex items-center justify-between text-[10px] text-faint">
                                      <span>镜头 {subshot.number}</span>
                                      <span>{timeRange(subshot.start, subshot.end)}</span>
                                    </div>
                                    <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-muted">
                                      {subshot.description || '暂无画面描述'}
                                    </p>
                                    {subshotReferences.length > 0 && (
                                      <div
                                        className="mt-2 flex flex-wrap gap-1"
                                        aria-label={`子分镜 ${subshot.number} 引用`}
                                      >
                                        {subshotReferences.slice(0, 3).map((reference) => (
                                          <span
                                            key={reference.id}
                                            title={`${reference.alias} · ${reference.role}`}
                                            className="rounded bg-subtle px-1 py-0.5 text-[9px] text-muted"
                                          >
                                            → {reference.alias}
                                          </span>
                                        ))}
                                        {subshotReferences.length > 3 && (
                                          <span className="text-[9px] text-faint">
                                            +{subshotReferences.length - 3}
                                          </span>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                </button>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
