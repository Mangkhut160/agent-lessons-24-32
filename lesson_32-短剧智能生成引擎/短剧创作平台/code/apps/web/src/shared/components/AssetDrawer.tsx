import { useEffect, useMemo, useState } from 'react';
import { Link, matchPath, useLocation } from 'react-router-dom';

import {
  useAssetDetail,
  useDeleteAsset,
  useProjectAssets,
  useUploadAsset,
} from '@/features/assets/queries';
import { useProjects } from '@/features/project/queries';
import { ApiError, toApiAssetUrl } from '@/shared/api/client';
import { Icon } from '@/shared/components/Icon';
import { AssetKind } from '@/shared/contracts';
import { useWorkspaceStore } from '@/shared/store/workspace';

import type { Asset } from '@/shared/contracts';

const GROUPS = [
  { value: 'all', label: '全部' },
  { value: 'keyframe', label: '关键帧' },
  { value: 'portrait', label: '定妆' },
  { value: 'video', label: '视频' },
  { value: 'audio', label: '音频' },
  { value: 'upload', label: '上传' },
] as const;

const GROUP_LABELS: Record<string, string> = {
  keyframe: '关键帧',
  portrait: '定妆',
  video: '视频',
  audio: '音频',
  upload: '上传',
  other: '其他',
};

function assetTitle(asset: Asset): string {
  return asset.originalName?.trim() || asset.description.trim() || '未命名素材';
}

function assetPreviewUrl(asset: Asset): string | null {
  return toApiAssetUrl(asset.thumbnailUrl);
}

function AssetVisual({ asset }: { asset: Asset }) {
  const preview = assetPreviewUrl(asset);
  if (preview && asset.kind !== AssetKind.audio) {
    return (
      <img
        src={preview}
        alt=""
        loading="lazy"
        className="h-full w-full object-cover"
      />
    );
  }
  return (
    <span className="flex h-full w-full items-center justify-center text-faint">
      <Icon name="assets" className="h-7 w-7" />
    </span>
  );
}

function referenceLocation(
  projectId: string,
  reference: Record<string, unknown>,
): string | null {
  const sceneId =
    typeof reference.sceneId === 'string' ? reference.sceneId : null;
  const scriptId =
    typeof reference.scriptId === 'string' ? reference.scriptId : null;
  if (sceneId) {
    const params = new URLSearchParams({ scene: sceneId });
    if (scriptId) {
      params.set('script', scriptId);
    }
    return `/p/${encodeURIComponent(projectId)}/storyboard?${params.toString()}`;
  }
  if (typeof reference.characterId === 'string') {
    return `/p/${encodeURIComponent(projectId)}/characters`;
  }
  return null;
}

function DeleteAssetDialog({
  asset,
  projectId,
  onClose,
}: {
  asset: Asset;
  projectId: string;
  onClose: () => void;
}) {
  const detailQuery = useAssetDetail(asset.id);
  const deleteMutation = useDeleteAsset(projectId);
  const [remoteCurrent, setRemoteCurrent] = useState<Asset | null>(null);
  const [staleReferences, setStaleReferences] = useState<
    Array<Record<string, unknown>>
  >([]);
  const [requiresUnbind, setRequiresUnbind] = useState(false);
  const current = remoteCurrent ?? detailQuery.data ?? asset;
  const references =
    staleReferences.length > 0
      ? staleReferences
      : (current.references ?? detailQuery.data?.references ?? []);
  const blocked =
    requiresUnbind ||
    current.referenceCount > 0 ||
    references.length > 0;

  async function confirmDelete() {
    try {
      await deleteMutation.mutateAsync({
        asset: current,
        unbind: blocked,
      });
      onClose();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        const currentValue = error.current;
        if (
          currentValue &&
          typeof currentValue.id === 'string' &&
          typeof currentValue.revision === 'number'
        ) {
          setRemoteCurrent(currentValue as unknown as Asset);
        }
        const rawReferences = error.data?.details?.references;
        if (Array.isArray(rawReferences)) {
          setStaleReferences(
            rawReferences.filter(
              (item): item is Record<string, unknown> =>
                typeof item === 'object' && item !== null,
            ),
          );
        }
        setRequiresUnbind(true);
      }
      // 其他错误由 mutation 状态展示，保留弹窗供用户重试。
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-asset-title"
    >
      <div className="w-full max-w-lg rounded-lg border border-line bg-surface shadow-xl">
        <header className="flex h-12 items-center justify-between border-b border-line px-4">
          <h3 id="delete-asset-title" className="text-sm font-medium">
            删除素材
          </h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭删除确认"
            className="rounded p-1 text-faint hover:bg-subtle"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </header>

        <div className="space-y-4 px-5 py-5">
          <p className="text-sm text-muted">
            {blocked
              ? '该素材仍被引用。确认后会在同一事务内解绑全部引用并删除素材。'
              : '确认删除后，该素材及其历史版本将不再可用。'}
          </p>
          {detailQuery.isLoading && (
            <p role="status" className="text-xs text-faint">
              正在读取引用清单
            </p>
          )}
          {detailQuery.isError && (
            <div
              role="alert"
              className="flex items-center justify-between gap-3 rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs text-danger"
            >
              <span>引用清单读取失败</span>
              <button
                type="button"
                onClick={() => void detailQuery.refetch()}
                className="rounded border border-current/30 px-2 py-0.5"
              >
                重新读取
              </button>
            </div>
          )}
          {blocked && (
            <div className="rounded border border-warning/30 bg-warning/5 p-3">
              <p className="text-xs font-medium text-warning">
                {current.referenceCount || references.length} 处有效引用
              </p>
              <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto text-xs text-muted">
                {references.map((reference, index) => {
                  const location = referenceLocation(projectId, reference);
                  const label = String(
                    reference.sceneTitle ||
                      reference.targetName ||
                      reference.role ||
                      '关联对象',
                  );
                  return (
                    <li
                      key={String(reference.referenceId ?? index)}
                      className="flex items-center justify-between gap-3"
                    >
                      <span className="min-w-0 truncate">
                        {String(reference.alias ?? '引用')} · {label}
                      </span>
                      {location && (
                        <Link
                          to={location}
                          className="shrink-0 text-accent hover:underline"
                        >
                          定位
                        </Link>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {deleteMutation.isError && (
            <p role="alert" className="text-xs text-danger">
              {deleteMutation.error instanceof ApiError &&
              deleteMutation.error.status === 409
                ? '引用已变化，已载入最新清单。请确认解绑并删除。'
                : deleteMutation.error.message || '删除未完成，请重试'}
            </p>
          )}
        </div>

        <footer className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            disabled={deleteMutation.isPending}
            className="rounded border border-line px-3 py-1.5 text-xs text-muted hover:text-ink"
          >
            取消
          </button>
          <button
            type="button"
            onClick={() => void confirmDelete()}
            disabled={
              deleteMutation.isPending ||
              ((detailQuery.isLoading || detailQuery.isError) &&
                !remoteCurrent)
            }
            className="rounded bg-danger px-3 py-1.5 text-xs font-medium text-white hover:bg-danger/90 disabled:opacity-60"
          >
            {deleteMutation.isPending
              ? '正在删除'
              : blocked
                ? '解绑并删除'
                : '确认删除'}
          </button>
        </footer>
      </div>
    </div>
  );
}

export function AssetDrawer() {
  const open = useWorkspaceStore((state) => state.assetDrawerOpen);
  const close = useWorkspaceStore((state) => state.closeAssetDrawer);
  const location = useLocation();
  const routeProjectId = matchPath('/p/:projectId/*', location.pathname)?.params
    .projectId;
  const projectsQuery = useProjects(open && !routeProjectId);
  const projects = projectsQuery.data ?? [];
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [search, setSearch] = useState('');
  const [group, setGroup] = useState('all');
  const [pendingDelete, setPendingDelete] = useState<Asset | null>(null);
  const filters = useMemo(() => ({ q: search, group }), [search, group]);
  const effectiveProjectId =
    routeProjectId ||
    (projects.some((project) => project.id === selectedProjectId)
      ? selectedProjectId
      : projects[0]?.id) ||
    '';
  const currentProject =
    projects.find((project) => project.id === effectiveProjectId) ?? null;
  const assetsQuery = useProjectAssets(effectiveProjectId || undefined, filters);
  const uploadMutation = useUploadAsset(effectiveProjectId || undefined);
  const assets = assetsQuery.data ?? [];

  useEffect(() => {
    if (!open || routeProjectId) {
      return;
    }
    if (
      projects.length > 0 &&
      !projects.some((project) => project.id === selectedProjectId)
    ) {
      setSelectedProjectId(projects[0].id);
    }
  }, [open, projects, routeProjectId, selectedProjectId]);

  useEffect(() => {
    if (!open) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing) {
        close();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, close]);

  if (!open) {
    return null;
  }

  return (
    <>
      <aside
        role="dialog"
        aria-labelledby="asset-drawer-title"
        className="fixed bottom-0 left-0 top-14 z-40 flex w-[360px] max-w-[90vw] flex-col border-r border-line bg-surface shadow-xl"
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-line px-5">
          <h2 id="asset-drawer-title" className="text-sm font-medium">
            素材库
          </h2>
          <button
            type="button"
            onClick={close}
            aria-label="关闭素材库"
            className="rounded p-1.5 text-faint hover:bg-subtle hover:text-ink"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </div>

        {!routeProjectId && (
          <div className="flex shrink-0 items-center gap-2 border-b border-line bg-canvas/60 px-4 py-2.5">
            <span className="shrink-0 text-[10px] text-faint">当前项目</span>
            {projectsQuery.isLoading ? (
              <span role="status" className="text-[11px] text-faint">
                正在读取项目
              </span>
            ) : projects.length > 1 ? (
              <select
                aria-label="素材库项目"
                value={effectiveProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
                className="h-7 min-w-0 flex-1 rounded border border-line bg-surface px-2 text-[11px] text-ink"
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
            ) : (
              <span className="min-w-0 flex-1 truncate text-[11px] font-medium text-ink">
                {currentProject?.name ?? '暂无项目'}
              </span>
            )}
          </div>
        )}

        <div className="shrink-0 space-y-3 border-b border-line p-4">
          <div className="flex gap-2">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="搜索名称、描述或标签"
              aria-label="搜索素材"
              className="h-8 min-w-0 flex-1 rounded border border-line bg-surface px-2.5 text-xs placeholder:text-faint focus:border-accent"
            />
            <label className="flex h-8 cursor-pointer items-center gap-1.5 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90">
              <Icon name="plus" className="h-3.5 w-3.5" />
              上传
              <input
                type="file"
                accept="image/*,video/*,audio/*"
                disabled={!effectiveProjectId || uploadMutation.isPending}
                className="sr-only"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = '';
                  if (file) {
                    uploadMutation.mutate({ file });
                  }
                }}
              />
            </label>
          </div>
          <div className="flex flex-wrap gap-1" aria-label="素材分组">
            {GROUPS.map((item) => (
              <button
                key={item.value}
                type="button"
                aria-pressed={group === item.value}
                onClick={() => setGroup(item.value)}
                className={`rounded px-2 py-1 text-[11px] ${
                  group === item.value
                    ? 'bg-accent-soft font-medium text-accent'
                    : 'text-muted hover:bg-subtle hover:text-ink'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
          {uploadMutation.isError && (
            <p role="alert" className="text-xs text-danger">
              {uploadMutation.error.message || '上传未完成，请重试'}
            </p>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {!routeProjectId && projectsQuery.isError && (
            <div role="alert" className="py-10 text-center">
              <p className="text-sm text-danger">项目读取失败</p>
              <button
                type="button"
                onClick={() => void projectsQuery.refetch()}
                className="mt-3 rounded border border-line px-3 py-1.5 text-xs text-muted hover:text-ink"
              >
                重新读取
              </button>
            </div>
          )}
          {!routeProjectId &&
            !projectsQuery.isLoading &&
            !projectsQuery.isError &&
            projects.length === 0 && (
              <div className="flex min-h-[320px] flex-col items-center justify-center text-center">
                <p className="text-sm font-medium text-muted">暂无项目</p>
                <p className="mt-1 text-xs text-faint">
                  创建项目后，素材会按项目归档到这里。
                </p>
              </div>
            )}
          {!effectiveProjectId &&
            !projectsQuery.isLoading &&
            !projectsQuery.isError &&
            projects.length > 0 && (
            <div className="flex min-h-[320px] flex-col items-center justify-center text-center">
              <p className="text-sm font-medium text-muted">正在选择项目</p>
            </div>
          )}
          {effectiveProjectId && assetsQuery.isLoading && (
            <div role="status" className="grid grid-cols-2 gap-3">
              {Array.from({ length: 4 }, (_, index) => (
                <div
                  key={index}
                  className="aspect-square animate-pulse rounded-md bg-subtle"
                />
              ))}
            </div>
          )}
          {effectiveProjectId && assetsQuery.isError && (
            <div role="alert" className="py-10 text-center">
              <p className="text-sm text-danger">素材读取失败</p>
              <button
                type="button"
                onClick={() => void assetsQuery.refetch()}
                className="mt-3 rounded border border-line px-3 py-1.5 text-xs text-muted hover:text-ink"
              >
                重新读取
              </button>
            </div>
          )}
          {effectiveProjectId &&
            !assetsQuery.isLoading &&
            !assetsQuery.isError &&
            assets.length === 0 && (
              <div className="flex min-h-[300px] flex-col items-center justify-center rounded-lg border border-dashed border-line px-6 text-center">
                <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-subtle text-faint">
                  <Icon name="assets" className="h-5 w-5" />
                </span>
                <p className="text-sm font-medium text-muted">暂无素材</p>
              </div>
            )}
          {effectiveProjectId && assets.length > 0 && (
            <div className="grid grid-cols-2 gap-3">
              {assets.map((asset) => (
                <article
                  key={asset.id}
                  draggable
                  onDragStart={(event) => {
                    const versionId =
                      asset.currentVersionId ??
                      asset.thumbnailVersionId ??
                      asset.versions?.[0]?.id;
                    if (!versionId) {
                      event.preventDefault();
                      return;
                    }
                    event.dataTransfer.effectAllowed = 'copy';
                    event.dataTransfer.setData(
                      'application/x-storyline-asset',
                      JSON.stringify({
                        assetId: asset.id,
                        assetVersionId: versionId,
                        kind: asset.kind,
                        name: assetTitle(asset),
                        thumbnailUrl: toApiAssetUrl(asset.thumbnailUrl),
                      }),
                    );
                  }}
                  className="group cursor-grab overflow-hidden rounded-md border border-line bg-surface active:cursor-grabbing"
                >
                  <div className="relative aspect-square overflow-hidden bg-subtle">
                    <AssetVisual asset={asset} />
                    <span className="absolute left-1.5 top-1.5 rounded bg-surface/90 px-1.5 py-0.5 text-[10px] text-muted">
                      {GROUP_LABELS[asset.group] ?? asset.group}
                    </span>
                    <button
                      type="button"
                      onClick={() => setPendingDelete(asset)}
                      className="absolute right-1.5 top-1.5 rounded bg-surface/90 p-1 text-faint opacity-0 hover:text-danger group-hover:opacity-100 focus:opacity-100"
                      aria-label={`删除素材 ${assetTitle(asset)}`}
                    >
                      <Icon name="close" className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="p-2.5">
                    <p
                      className="truncate text-xs font-medium"
                      title={assetTitle(asset)}
                    >
                      {assetTitle(asset)}
                    </p>
                    <div className="mt-1.5 flex items-center justify-between text-[10px] text-faint">
                      <span>{asset.versionCount} 个版本</span>
                      <span
                        className={
                          asset.referenceCount > 0 ? 'text-warning' : undefined
                        }
                      >
                        {asset.referenceCount} 处引用
                      </span>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      </aside>

      {pendingDelete && effectiveProjectId && (
        <DeleteAssetDialog
          asset={pendingDelete}
          projectId={effectiveProjectId}
          onClose={() => setPendingDelete(null)}
        />
      )}
    </>
  );
}
