import { matchPath, useLocation } from 'react-router-dom';

import { useProject } from '@/features/project/queries';
import { Icon } from '@/shared/components/Icon';
import { useWorkspaceStore } from '@/shared/store/workspace';

export function PropertiesPanel() {
  const open = useWorkspaceStore((state) => state.propertiesPanelOpen);
  const toggle = useWorkspaceStore((state) => state.togglePropertiesPanel);
  const location = useLocation();
  const projectId = matchPath('/p/:projectId/*', location.pathname)?.params
    .projectId;
  const projectQuery = useProject(projectId);

  if (!open) {
    return (
      <aside className="hidden h-full w-11 shrink-0 flex-col items-center border-l border-line bg-surface pt-3 2xl:flex">
        <button
          type="button"
          onClick={toggle}
          title="展开属性面板"
          aria-label="展开属性面板"
          className="rounded p-1.5 text-muted hover:bg-subtle hover:text-ink"
        >
          <Icon name="chevron-left" className="h-4 w-4" />
        </button>
      </aside>
    );
  }

  return (
    <aside className="hidden h-full w-80 shrink-0 flex-col border-l border-line bg-surface 2xl:flex">
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-line px-4">
        <h2 className="text-[13px] font-medium text-ink">属性</h2>
        <button
          type="button"
          onClick={toggle}
          title="收起属性面板"
          aria-label="收起属性面板"
          className="rounded p-1 text-faint hover:bg-subtle hover:text-ink"
        >
          <Icon name="chevron-right" className="h-4 w-4" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {projectQuery.data ? (
          <div className="space-y-4">
            <section>
              <p className="text-[11px] font-medium text-faint">当前项目</p>
              <h3 className="mt-1.5 text-sm font-medium">
                {projectQuery.data.name}
              </h3>
              <p className="mt-1 text-xs text-muted">
                {projectQuery.data.genre || '题材未设置'} ·{' '}
                {projectQuery.data.aspectRatio || '画幅未设置'}
              </p>
            </section>
            <dl className="grid grid-cols-2 gap-2">
              <div className="rounded border border-line p-3">
                <dt className="text-[10px] text-faint">场次</dt>
                <dd className="mt-1 text-base font-medium tabular-nums">
                  {projectQuery.data.sceneCount}
                </dd>
              </div>
              <div className="rounded border border-line p-3">
                <dt className="text-[10px] text-faint">脚本进度</dt>
                <dd className="mt-1 text-base font-medium tabular-nums">
                  {projectQuery.data.scriptDoneCount}/
                  {projectQuery.data.scriptCount}
                </dd>
              </div>
              <div className="col-span-2 rounded border border-line p-3">
                <dt className="text-[10px] text-faint">累计实际消耗</dt>
                <dd className="mt-1 text-base font-medium tabular-nums">
                  {projectQuery.data.pointsSpent}
                </dd>
              </div>
            </dl>
          </div>
        ) : (
          <div className="rounded-md border border-dashed border-line p-4">
            <p className="text-[13px] font-medium text-muted">
              {projectQuery.isLoading ? '正在读取项目' : '未选择对象'}
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}
