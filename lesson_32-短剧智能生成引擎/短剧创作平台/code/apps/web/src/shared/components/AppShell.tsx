import { useEffect } from 'react';
import { Outlet } from 'react-router-dom';

import { AssetDrawer } from '@/shared/components/AssetDrawer';
import { JobsPanel } from '@/shared/components/JobsPanel';
import { TopBar } from '@/shared/components/TopBar';
import { useWorkspaceStore } from '@/shared/store/workspace';

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    target.isContentEditable ||
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
  );
}

export function AppShell() {
  const openAssetDrawer = useWorkspaceStore((state) => state.openAssetDrawer);
  const closeAssetDrawer = useWorkspaceStore((state) => state.closeAssetDrawer);
  const assetDrawerOpen = useWorkspaceStore((state) => state.assetDrawerOpen);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.isComposing ||
        event.metaKey ||
        event.ctrlKey ||
        event.altKey ||
        isEditableTarget(event.target) ||
        document.querySelector('[aria-modal="true"]')
      ) {
        return;
      }
      if (event.key.toLowerCase() === 'a') {
        event.preventDefault();
        if (assetDrawerOpen) {
          closeAssetDrawer();
        } else {
          openAssetDrawer();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [assetDrawerOpen, closeAssetDrawer, openAssetDrawer]);

  return (
    <div className="h-screen overflow-hidden bg-canvas text-ink">
      <TopBar />
      <div className="h-full pt-14">
        <Outlet />
      </div>
      <AssetDrawer />
      <JobsPanel />
    </div>
  );
}
