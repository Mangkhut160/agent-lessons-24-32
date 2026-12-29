import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  deleteAsset,
  getAssetDetail,
  listAssets,
  uploadAsset,
} from '@/features/assets/api';

import type { AssetFilters } from '@/features/assets/api';
import type { Asset } from '@/shared/contracts';

export const assetQueryKeys = {
  all: ['assets'] as const,
  project: (projectId: string) =>
    [...assetQueryKeys.all, 'project', projectId] as const,
  list: (projectId: string, filters: AssetFilters) =>
    [...assetQueryKeys.project(projectId), 'list', filters] as const,
  detail: (assetId: string) =>
    [...assetQueryKeys.all, 'detail', assetId] as const,
};

export function useProjectAssets(
  projectId: string | undefined,
  filters: AssetFilters,
) {
  return useQuery({
    queryKey: assetQueryKeys.list(projectId ?? '', filters),
    queryFn: ({ signal }) => listAssets(projectId as string, filters, signal),
    enabled: Boolean(projectId),
    staleTime: 5_000,
  });
}

export function useAssetDetail(assetId: string | undefined) {
  return useQuery({
    queryKey: assetQueryKeys.detail(assetId ?? ''),
    queryFn: ({ signal }) => getAssetDetail(assetId as string, signal),
    enabled: Boolean(assetId),
  });
}

export function useUploadAsset(projectId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file, description }: { file: File; description?: string }) =>
      uploadAsset(projectId as string, file, description),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: assetQueryKeys.project(projectId ?? ''),
      });
    },
  });
}

export function useDeleteAsset(projectId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      asset,
      unbind,
    }: {
      asset: Pick<Asset, 'id' | 'revision'>;
      unbind?: boolean;
    }) => deleteAsset(asset, unbind),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: assetQueryKeys.project(projectId ?? ''),
      });
      await queryClient.invalidateQueries();
    },
  });
}
