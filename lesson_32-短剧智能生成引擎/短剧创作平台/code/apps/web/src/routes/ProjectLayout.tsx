import { Navigate, Outlet, useParams } from 'react-router-dom';

import { ProjectSidebar } from '@/shared/components/ProjectSidebar';
import { PropertiesPanel } from '@/shared/components/PropertiesPanel';

export function ProjectLayout() {
  const { projectId } = useParams<{ projectId: string }>();

  if (!projectId) {
    return <Navigate to="/projects" replace />;
  }

  return (
    <div className="flex h-full min-h-0">
      <ProjectSidebar projectId={projectId} />
      <main
        aria-label="主工作区"
        className="min-h-0 min-w-0 flex-1 overflow-y-auto"
      >
        <Outlet />
      </main>
      <PropertiesPanel />
    </div>
  );
}
