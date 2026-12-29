import { useState } from 'react';
import { Link } from 'react-router-dom';

import { Icon } from '@/shared/components/Icon';
import { CreateProjectDialog } from '@/features/project/CreateProjectDialog';
import { useProjects } from '@/features/project/queries';
import { toApiAssetUrl } from '@/shared/api/client';

import type { Project } from '@/shared/contracts';

function formatUpdatedAt(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return '更新时间未知';
  }
  return `更新于 ${new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date)}`;
}

interface ProjectStatProps {
  label: string;
  value: string | number;
  hint: string;
}

function ProjectStat({ label, value, hint }: ProjectStatProps) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-faint">{label}</dt>
      <dd
        title={hint}
        className="mt-1 truncate text-[13px] font-medium tabular-nums text-ink"
      >
        {value}
      </dd>
    </div>
  );
}

function ProjectCard({ project }: { project: Project }) {
  const coverUrl = toApiAssetUrl(
    project.coverAssetVersionId
      ? `/asset-versions/${project.coverAssetVersionId}/thumbnail`
      : null,
  );

  return (
    <Link
      to={`/p/${encodeURIComponent(project.id)}/script`}
      aria-label={`进入项目 ${project.name} 的剧本工作台`}
      className="group block overflow-hidden rounded-lg border border-line bg-surface transition-colors hover:border-faint"
    >
      <div className="relative flex aspect-[16/9] items-center justify-center overflow-hidden bg-subtle text-faint">
        {coverUrl ? (
          <img
            src={coverUrl}
            alt={`${project.name} 的首帧封面`}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <div className="flex flex-col items-center gap-2">
            <Icon name="folder" className="h-7 w-7" />
            <span className="text-[11px]">暂无封面</span>
          </div>
        )}
        <span className="absolute right-3 top-3 rounded bg-surface/90 px-2 py-0.5 text-[11px] text-muted">
          {project.aspectRatio ?? '画幅未设置'}
        </span>
      </div>

      <div className="p-4">
        <h2 className="truncate text-[15px] font-medium text-ink">
          {project.name}
        </h2>
        <p className="mt-1 truncate text-xs text-muted">
          {project.genre?.trim() || '题材未设置'}
          <span className="mx-1.5 text-faint">·</span>
          {project.stylePreset?.trim() || '风格未设置'}
        </p>

        <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-line pt-3">
          <ProjectStat
            label="场次"
            value={project.sceneCount}
            hint="项目内已确认或待确认的有效场次数"
          />
          <ProjectStat
            label="进度"
            value={`${project.scriptDoneCount}/${project.scriptCount}`}
            hint="已有视频的脚本数 / 总脚本数"
          />
          <ProjectStat
            label="累计消耗"
            value={project.pointsSpent}
            hint="已成功任务的实际积分消耗，不包含预估未完成部分"
          />
        </dl>

        <div className="mt-4 flex items-center justify-between text-[11px] text-faint">
          <span>{formatUpdatedAt(project.updatedAt)}</span>
          <span className="text-muted group-hover:text-ink">进入剧本</span>
        </div>
      </div>
    </Link>
  );
}

function ProjectCardSkeleton() {
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-surface">
      <div className="aspect-[16/9] animate-pulse bg-subtle" />
      <div className="space-y-3 p-4">
        <div className="h-4 w-2/3 animate-pulse rounded bg-subtle" />
        <div className="h-3 w-1/2 animate-pulse rounded bg-subtle" />
        <div className="h-12 animate-pulse rounded bg-subtle" />
      </div>
    </div>
  );
}

export function ProjectListPage() {
  const projectsQuery = useProjects();
  const [createOpen, setCreateOpen] = useState(false);

  const projects = projectsQuery.data ?? [];
  const isInitialEmpty =
    !projectsQuery.isLoading && !projectsQuery.isError && projects.length === 0;
  const showHeaderCreate = !isInitialEmpty;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1440px] px-8 py-8">
        <header className="mb-7 flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">项目</h1>
          </div>
          {showHeaderCreate && (
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="flex h-9 shrink-0 items-center gap-1.5 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90"
            >
              <Icon name="plus" className="h-4 w-4" />
              新建项目
            </button>
          )}
        </header>

        {projectsQuery.isLoading && (
          <div
            role="status"
            aria-label="正在读取项目"
            className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4"
          >
            <span className="sr-only">正在读取项目</span>
            {Array.from({ length: 6 }, (_, index) => (
              <ProjectCardSkeleton key={index} />
            ))}
          </div>
        )}

        {projectsQuery.isError && (
          <div
            role="alert"
            className="flex min-h-[320px] max-w-2xl flex-col items-start justify-center rounded-lg border border-line bg-surface px-8"
          >
            <h2 className="text-base font-medium">项目列表读取失败</h2>
            <p className="mt-2 text-sm leading-6 text-muted">
              {projectsQuery.error.message ||
                '项目列表未读取成功，请确认后端服务可用后重试。'}
            </p>
            <button
              type="button"
              onClick={() => void projectsQuery.refetch()}
              disabled={projectsQuery.isFetching}
              className="mt-5 h-9 rounded border border-line bg-surface px-4 text-sm text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
            >
              {projectsQuery.isFetching ? '正在重新读取' : '重新读取'}
            </button>
          </div>
        )}

        {isInitialEmpty && (
          <div className="flex min-h-[420px] flex-col items-center justify-center rounded-lg border border-dashed border-line bg-surface px-6 text-center">
            <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-subtle text-faint">
              <Icon name="folder" className="h-6 w-6" />
            </span>
            <h2 className="text-base font-medium">还没有项目</h2>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="mt-6 flex h-9 items-center gap-1.5 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90"
            >
              <Icon name="plus" className="h-4 w-4" />
              新建项目
            </button>
          </div>
        )}

        {!projectsQuery.isLoading && !projectsQuery.isError && projects.length > 0 && (
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {projects.map((project) => (
              <ProjectCard key={project.id} project={project} />
            ))}
          </div>
        )}
      </div>

      {createOpen && <CreateProjectDialog onClose={() => setCreateOpen(false)} />}
    </div>
  );
}
