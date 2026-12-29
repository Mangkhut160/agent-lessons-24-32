import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { projectQueryKeys } from '@/features/project/queries';
import { assetQueryKeys } from '@/features/assets/queries';
import { jobQueryKeys } from '@/shared/jobs/queries';

import {
  ReferenceRole,
  ReferenceTargetType,
} from '@/shared/contracts';
import {
  createReference,
  createSubshot,
  generateKeyframe,
  generateScripts,
  generateVideo,
  listCharacters,
  listProjectReferences,
  listSceneScripts,
  listScriptSubshots,
  listScenes,
  lockScript,
  patchScript,
  patchSubshot,
  splitScript,
  unlockScript,
} from './api';
import { getConflictCurrent, isRevisionConflict } from './logic';

import type {
  KeyframeGenerateRequest,
  ScriptGenerateRequest,
  ScriptPatchRequest,
  ScriptSplitRequest,
  StoryboardScene,
  StoryboardScript,
  StoryboardSubshot,
  SubshotCreateRequest,
  SubshotPatchRequest,
  VideoGenerateRequest,
  DroppedStoryboardAsset,
  KeyframeDropMode,
} from './types';
import type { QueryClient } from '@tanstack/react-query';

export const storyboardQueryKeys = {
  all: ['storyboard'] as const,
  scripts: (sceneId: string) =>
    [...storyboardQueryKeys.all, 'scripts', sceneId] as const,
  subshots: (scriptId: string) =>
    [...storyboardQueryKeys.all, 'subshots', scriptId] as const,
  characters: (projectId: string) =>
    [...storyboardQueryKeys.all, 'characters', projectId] as const,
  references: (projectId: string) =>
    [...storyboardQueryKeys.all, 'references', projectId] as const,
};

function replaceById<T extends { id: string }>(
  items: T[] | undefined,
  current: T,
): T[] {
  if (!items) {
    return [current];
  }
  const exists = items.some((item) => item.id === current.id);
  return exists
    ? items.map((item) => (item.id === current.id ? current : item))
    : [...items, current];
}

function updateScriptConflict(
  queryClient: QueryClient,
  sceneId: string,
  error: unknown,
): void {
  if (!isRevisionConflict(error)) {
    return;
  }
  const current = getConflictCurrent<StoryboardScript>(error);
  if (!current) {
    return;
  }
  queryClient.setQueryData<StoryboardScript[]>(
    storyboardQueryKeys.scripts(sceneId),
    (items) => replaceById(items, current),
  );
}

function updateSubshotConflict(
  queryClient: QueryClient,
  error: unknown,
): void {
  if (!isRevisionConflict(error)) {
    return;
  }
  const current = getConflictCurrent<StoryboardSubshot>(error);
  if (!current) {
    return;
  }
  queryClient.setQueryData<StoryboardSubshot[]>(
    storyboardQueryKeys.subshots(current.scriptId),
    (items) => replaceById(items, current),
  );
}

function updateCachedScript(
  queryClient: QueryClient,
  sceneId: string,
  updated: StoryboardScript,
): void {
  queryClient.setQueryData<StoryboardScript[]>(
    storyboardQueryKeys.scripts(sceneId),
    (items) => replaceById(items, updated),
  );
}

export function useStoryboardScenes(projectId: string | undefined) {
  return useQuery({
    queryKey: projectQueryKeys.scenes(projectId ?? ''),
    queryFn: ({ signal }) => listScenes(projectId as string, signal),
    enabled: Boolean(projectId),
    staleTime: 10_000,
  });
}

export function useStoryboardCharacters(projectId: string | undefined) {
  return useQuery({
    queryKey: storyboardQueryKeys.characters(projectId ?? ''),
    queryFn: ({ signal }) => listCharacters(projectId as string, signal),
    enabled: Boolean(projectId),
    staleTime: 10_000,
  });
}

export function useStoryboardReferences(projectId: string | undefined) {
  return useQuery({
    queryKey: storyboardQueryKeys.references(projectId ?? ''),
    queryFn: ({ signal }) =>
      listProjectReferences(projectId as string, signal),
    enabled: Boolean(projectId),
    staleTime: 5_000,
  });
}

export function useSceneScripts(sceneId: string | undefined) {
  return useQuery({
    queryKey: storyboardQueryKeys.scripts(sceneId ?? ''),
    queryFn: ({ signal }) => listSceneScripts(sceneId as string, signal),
    enabled: Boolean(sceneId),
    staleTime: 2_000,
  });
}

export function useScriptSubshots(
  scriptId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: storyboardQueryKeys.subshots(scriptId ?? ''),
    queryFn: ({ signal }) => listScriptSubshots(scriptId as string, signal),
    enabled: Boolean(scriptId) && enabled,
    staleTime: 2_000,
  });
}

export function useGenerateScripts(
  projectId: string | undefined,
  sceneId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      payload,
      idempotencyKey,
    }: {
      payload: ScriptGenerateRequest;
      idempotencyKey?: string;
    }) => generateScripts(payload, idempotencyKey),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
    onError: (error) => {
      if (!projectId || !isRevisionConflict(error)) {
        return;
      }
      const current = getConflictCurrent<StoryboardScene>(error);
      if (current) {
        queryClient.setQueryData<StoryboardScene[]>(
          projectQueryKeys.scenes(projectId),
          (items) => replaceById(items, current),
        );
      }
    },
    onSettled: () => {
      if (sceneId) {
        void queryClient.invalidateQueries({
          queryKey: projectQueryKeys.scenes(projectId ?? ''),
          exact: false,
        });
      }
    },
  });
}

export function usePatchScript(sceneId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      scriptId,
      payload,
    }: {
      scriptId: string;
      payload: ScriptPatchRequest;
    }) => patchScript(scriptId, payload),
    onSuccess: (updated) => {
      if (sceneId) {
        updateCachedScript(queryClient, sceneId, updated);
      }
      void queryClient.invalidateQueries({
        queryKey: [...storyboardQueryKeys.all, 'references'],
      });
    },
    onError: (error) => {
      if (sceneId) {
        updateScriptConflict(queryClient, sceneId, error);
      }
    },
  });
}

export function useSetScriptLock(sceneId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      script,
      locked,
    }: {
      script: StoryboardScript;
      locked: boolean;
    }) =>
      locked
        ? lockScript(script.id, script.revision)
        : unlockScript(script.id, script.revision),
    onSuccess: (updated) => {
      if (sceneId) {
        updateCachedScript(queryClient, sceneId, updated);
      }
    },
    onError: (error) => {
      if (sceneId) {
        updateScriptConflict(queryClient, sceneId, error);
      }
    },
  });
}

export function useSplitScript(
  projectId: string | undefined,
  sceneId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      scriptId,
      payload,
      idempotencyKey,
    }: {
      scriptId: string;
      payload: ScriptSplitRequest;
      idempotencyKey?: string;
    }) => splitScript(scriptId, payload, idempotencyKey),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
    onError: (error) => {
      if (sceneId) {
        updateScriptConflict(queryClient, sceneId, error);
      }
    },
  });
}

export function useCreateSubshot(sceneId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      scriptId,
      payload,
    }: {
      scriptId: string;
      payload: SubshotCreateRequest;
    }) => createSubshot(scriptId, payload),
    onSuccess: (created) => {
      queryClient.setQueryData<StoryboardSubshot[]>(
        storyboardQueryKeys.subshots(created.scriptId),
        (items) => [...(items ?? []), created],
      );
      if (sceneId) {
        queryClient.setQueryData<StoryboardScript[]>(
          storyboardQueryKeys.scripts(sceneId),
          (items) =>
            items?.map((script) =>
              script.id === created.scriptId
                ? {
                    ...script,
                    revision: created.scriptRevision ?? script.revision,
                    totalDuration:
                      created.scriptTotalDuration ?? script.totalDuration,
                    subshotCount: script.subshotCount + 1,
                  }
                : script,
            ),
        );
        void queryClient.invalidateQueries({
          queryKey: storyboardQueryKeys.scripts(sceneId),
        });
      }
    },
    onError: (error) => {
      if (sceneId) {
        updateScriptConflict(queryClient, sceneId, error);
      }
    },
  });
}

export function useAttachKeyframeReference(sceneId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      asset,
      subshot,
      mode,
    }: {
      asset: DroppedStoryboardAsset;
      subshot: StoryboardSubshot;
      mode: KeyframeDropMode;
    }) =>
      createReference({
        targetType: ReferenceTargetType.subshot,
        targetId: subshot.id,
        revision: subshot.revision,
        ...(asset.assetId ? { assetId: asset.assetId } : {}),
        ...(asset.assetVersionId ? { assetVersionId: asset.assetVersionId } : {}),
        role: ReferenceRole.keyframe,
        isFirst: mode === 'replace',
      }),
    onSuccess: (created, variables) => {
      // 服务端在同一事务内将旧 isFirst 置为 false；这里立即切换首帧缓存。
      const nextSubshot: StoryboardSubshot = {
        ...variables.subshot,
        revision: created.targetRevision ?? variables.subshot.revision + 1,
        ...(variables.mode === 'replace'
          ? {
              firstFrameId: created.id,
              firstFrameVersionId: created.assetVersionId,
            }
          : {}),
      };
      queryClient.setQueryData<StoryboardSubshot[]>(
        storyboardQueryKeys.subshots(variables.subshot.scriptId),
        (items) => replaceById(items, nextSubshot),
      );
      void queryClient.invalidateQueries({
        queryKey: storyboardQueryKeys.subshots(variables.subshot.scriptId),
      });
      if (sceneId) {
        void queryClient.invalidateQueries({
          queryKey: storyboardQueryKeys.scripts(sceneId),
        });
      }
      void queryClient.invalidateQueries({
        queryKey: storyboardQueryKeys.all,
      });
      void queryClient.invalidateQueries({
        queryKey: assetQueryKeys.all,
      });
    },
    onError: (error) => {
      updateSubshotConflict(queryClient, error);
    },
  });
}

export function usePatchSubshot(sceneId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      subshotId,
      payload,
    }: {
      subshotId: string;
      payload: SubshotPatchRequest;
    }) => patchSubshot(subshotId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData<StoryboardSubshot[]>(
        storyboardQueryKeys.subshots(updated.scriptId),
        (items) => replaceById(items, updated),
      );
      if (sceneId) {
        queryClient.setQueryData<StoryboardScript[]>(
          storyboardQueryKeys.scripts(sceneId),
          (items) =>
            items?.map((script) =>
              script.id === updated.scriptId
                ? {
                    ...script,
                    revision: updated.scriptRevision ?? script.revision,
                    totalDuration:
                      updated.scriptTotalDuration ?? script.totalDuration,
                  }
                : script,
            ),
        );
        void queryClient.invalidateQueries({
          queryKey: storyboardQueryKeys.scripts(sceneId),
        });
      }
      void queryClient.invalidateQueries({
        queryKey: [...storyboardQueryKeys.all, 'references'],
      });
    },
    onError: (error) => {
      updateSubshotConflict(queryClient, error);
    },
  });
}

export function useGenerateKeyframe(projectId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      subshotId,
      payload,
      idempotencyKey,
    }: {
      subshotId: string;
      payload: KeyframeGenerateRequest;
      idempotencyKey?: string;
    }) => generateKeyframe(subshotId, payload, idempotencyKey),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
    onError: (error) => {
      updateSubshotConflict(queryClient, error);
    },
  });
}

export function useGenerateVideo(
  projectId: string | undefined,
  sceneId?: string,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      scriptId,
      payload,
      idempotencyKey,
    }: {
      scriptId: string;
      payload: VideoGenerateRequest;
      idempotencyKey?: string;
    }) => generateVideo(scriptId, payload, idempotencyKey),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId ?? ''),
      });
    },
    onError: (error) => {
      if (sceneId) {
        updateScriptConflict(queryClient, sceneId, error);
      }
    },
  });
}

export async function invalidateStoryboardQueries(
  queryClient: QueryClient,
  projectId: string,
): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: storyboardQueryKeys.all }),
    queryClient.invalidateQueries({ queryKey: assetQueryKeys.all }),
    queryClient.invalidateQueries({
      queryKey: projectQueryKeys.scenes(projectId),
    }),
    queryClient.invalidateQueries({
      queryKey: jobQueryKeys.project(projectId),
    }),
  ]);
}
