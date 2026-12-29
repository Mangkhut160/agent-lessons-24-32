import { create } from 'zustand';

interface WorkspaceState {
  assetDrawerOpen: boolean;
  propertiesPanelOpen: boolean;
  openAssetDrawer: () => void;
  closeAssetDrawer: () => void;
  togglePropertiesPanel: () => void;
}

/** 只保存界面开关，不保存项目业务数据，避免服务端状态与本地状态混用。 */
export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  assetDrawerOpen: false,
  propertiesPanelOpen: false,
  openAssetDrawer: () => set({ assetDrawerOpen: true }),
  closeAssetDrawer: () => set({ assetDrawerOpen: false }),
  togglePropertiesPanel: () =>
    set((state) => ({ propertiesPanelOpen: !state.propertiesPanelOpen })),
}));
