import { matchPath, NavLink, Link, useLocation } from 'react-router-dom';

import { useProject } from '@/features/project/queries';
import { Icon } from '@/shared/components/Icon';
import { projectModules, projectModulePath } from '@/shared/navigation';
import { useWorkspaceStore } from '@/shared/store/workspace';

export function TopBar() {
  const location = useLocation();
  const projectMatch = matchPath('/p/:projectId/*', location.pathname);
  const projectId = projectMatch?.params.projectId;
  const projectQuery = useProject(projectId);
  const openAssetDrawer = useWorkspaceStore((state) => state.openAssetDrawer);

  let projectLabel = '全部项目';
  if (projectId) {
    if (projectQuery.data) {
      projectLabel = projectQuery.data.name;
    } else if (projectQuery.isError) {
      projectLabel = '项目读取失败';
    } else {
      projectLabel = '正在读取项目';
    }
  }

  return (
    <header className="fixed inset-x-0 top-0 z-30 h-14 border-b border-line bg-surface">
      <div className="flex h-full items-center">
        <Link
          to="/projects"
          className="flex h-full shrink-0 items-center gap-2.5 px-3 sm:w-48 sm:px-5"
          aria-label="短剧生产线，返回项目列表"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded bg-ink text-[13px] font-semibold text-surface">
            短
          </span>
          <span className="hidden whitespace-nowrap text-[15px] font-semibold tracking-wide sm:inline">
            短剧生产线
          </span>
        </Link>

        <div className="hidden h-5 w-px shrink-0 bg-line md:block" />

        <div className="hidden w-52 shrink-0 items-center px-4 md:flex">
          {projectId ? (
            <Link
              to="/projects"
              title="返回项目列表，切换项目"
              className="flex min-w-0 items-center gap-2 text-sm text-muted hover:text-ink"
            >
              <span className="truncate font-medium text-ink">
                {projectLabel}
              </span>
              <span className="shrink-0 text-[11px] text-faint">切换</span>
            </Link>
          ) : (
            <span className="text-sm font-medium text-ink">全部项目</span>
          )}
        </div>

        <nav
          className="hidden min-w-0 flex-1 items-center gap-1 overflow-x-auto px-2 lg:flex"
          aria-label="项目模块"
        >
          {projectId &&
            projectModules.map((module) => (
              <NavLink
                key={module.segment}
                to={projectModulePath(projectId, module.segment)}
                className={({ isActive }) =>
                  `whitespace-nowrap rounded px-3 py-1.5 text-[13px] transition-colors ${
                    isActive
                      ? 'bg-accent-soft font-medium text-accent'
                      : 'text-muted hover:bg-subtle hover:text-ink'
                  }`
                }
              >
                {module.label}
              </NavLink>
            ))}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2 pr-3 sm:gap-3 sm:pr-5">
          {projectId && projectQuery.data && (
            <span
              className="hidden items-center gap-1.5 text-xs text-faint md:flex"
              title="当前项目已成功任务的实际积分消耗"
            >
              <span>消耗</span>
              <span className="tabular-nums">
                {projectQuery.data.pointsSpent}
              </span>
            </span>
          )}
          <button
            type="button"
            onClick={openAssetDrawer}
            className="flex items-center gap-1.5 rounded border border-line bg-surface px-3 py-1.5 text-[13px] text-muted hover:border-faint hover:text-ink"
            aria-haspopup="dialog"
            aria-label="素材库"
          >
            <Icon name="assets" className="h-4 w-4" />
            <span className="hidden sm:inline">素材库</span>
          </button>
        </div>
      </div>
    </header>
  );
}
