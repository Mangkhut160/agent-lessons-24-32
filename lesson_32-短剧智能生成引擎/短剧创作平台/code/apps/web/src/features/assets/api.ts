import { apiRequest } from '@/shared/api/client';

import type { Asset } from '@/shared/contracts';

export interface AssetFilters {
  q?: string;
  group?: string;
  kind?: string;
}

export function listAssets(
  projectId: string,
  filters: AssetFilters = {},
  signal?: AbortSignal,
): Promise<Asset[]> {
  const params = new URLSearchParams();
  if (filters.q?.trim()) {
    params.set('q', filters.q.trim());
  }
  if (filters.group && filters.group !== 'all') {
    params.set('group', filters.group);
  }
  if (filters.kind) {
    params.set('kind', filters.kind);
  }
  const query = params.toString();
  return apiRequest<Asset[]>(
    `/projects/${encodeURIComponent(projectId)}/assets${query ? `?${query}` : ''}`,
    { signal },
  );
}

export function getAssetDetail(
  assetId: string,
  signal?: AbortSignal,
): Promise<Asset> {
  return apiRequest<Asset>(`/assets/${encodeURIComponent(assetId)}`, { signal });
}

export function uploadAsset(
  projectId: string,
  file: File,
  description = '',
): Promise<Asset> {
  const form = new FormData();
  form.set('projectId', projectId);
  form.set('file', file);
  form.set('description', description);
  return apiRequest<Asset>('/assets/upload', {
    method: 'POST',
    body: form,
  });
}

export function deleteAsset(
  asset: Pick<Asset, 'id' | 'revision'>,
  unbind = false,
): Promise<{ id: string; deleted: boolean; unboundReferenceCount: number }> {
  return apiRequest(`/assets/${encodeURIComponent(asset.id)}`, {
    method: 'DELETE',
    body: JSON.stringify({
      revision: asset.revision,
      unbind,
      force: false,
    }),
  });
}
