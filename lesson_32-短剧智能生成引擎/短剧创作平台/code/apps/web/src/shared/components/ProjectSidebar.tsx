import { NavLink } from 'react-router-dom';

import { Icon } from '@/shared/components/Icon';
import { projectModules, projectModulePath } from '@/shared/navigation';

interface ProjectSidebarProps {
  projectId: string;
}

export function ProjectSidebar({ projectId }: ProjectSidebarProps) {
  return (
    <aside className="flex h-full w-16 shrink-0 flex-col border-r border-line bg-surface md:w-20">
      <nav className="flex-1 space-y-1 px-2 py-4" aria-label="项目功能">
        {projectModules.map((module) => (
          <NavLink
            key={module.segment}
            to={projectModulePath(projectId, module.segment)}
            className={({ isActive }) =>
              `flex flex-col items-center gap-1 rounded-md px-1 py-2 text-[11px] transition-colors ${
                isActive
                  ? 'bg-accent-soft font-medium text-accent'
                  : 'text-muted hover:bg-subtle hover:text-ink'
              }`
            }
          >
            <Icon name={module.icon} className="h-5 w-5" />
            <span>{module.label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="px-2 pb-4">
        <button
          type="button"
          disabled
          title="设置模块将在后续版本提供"
          className="flex w-full cursor-not-allowed flex-col items-center gap-1 rounded-md px-1 py-2 text-[11px] text-faint"
        >
          <Icon name="settings" className="h-5 w-5" />
          <span>设置</span>
        </button>
      </div>
    </aside>
  );
}
