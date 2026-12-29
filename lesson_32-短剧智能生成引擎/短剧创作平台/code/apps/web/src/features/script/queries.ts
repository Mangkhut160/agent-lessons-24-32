import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { projectQueryKeys } from '@/features/project/queries';
import { ApiError } from '@/shared/api/client';
import { JobState } from '@/shared/contracts';
import { cancelJob } from '@/shared/jobs/api';
import { jobQueryKeys } from '@/shared/jobs/queries';

import {
  confirmScene,
  createScene,
  deleteScene,
  extractJobId,
  extractScene,
  generateScenes,
  generateScripts,
  getJob,
  getJobIdentifier,
  isSceneRecord,
  listScenes,
  regenerateScene,
  reorderScenes,
  unlockScene,
  updateProjectOriginalText,
  updateScene,
} from './api';

import type { QueryClient } from '@tanstack/react-query';

import type {
  Job,
  Project,
  Scene,
  SceneCreate,
  ScenePatch,
} from '@/shared/contracts';
import type {
  SceneGenerateInput,
  SceneRegenerateData,
  SceneRegeneratePayload,
} from './api';

export const scriptJobQueryKeys = {
  detail: (jobId: string) => [...jobQueryKeys.all, 'detail', jobId] as const,
};

function sortScenes(scenes: Scene[]): Scene[] {
  return [...scenes].sort(
    (left, right) =>
      left.sortOrder - right.sortOrder ||
      left.number - right.number ||
      left.id.localeCompare(right.id),
  );
}

function replaceSceneInCache(
  queryClient: QueryClient,
  projectId: string,
  updated: Scene,
): void {
  queryClient.setQueryData<Scene[]>(
    projectQueryKeys.scenes(projectId),
    (current) => {
      if (!current) {
        return [updated];
      }
      const exists = current.some((scene) => scene.id === updated.id);
      const next = exists
        ? current.map((scene) => (scene.id === updated.id ? updated : scene))
        : [...current, updated];
      return sortScenes(next);
    },
  );
}

function rememberJob(queryClient: QueryClient, job: Job): string {
  const jobId = getJobIdentifier(job);
  queryClient.setQueryData(scriptJobQueryKeys.detail(jobId), job);
  return jobId;
}

function isActiveJob(job: Job | undefined): boolean {
  return (
    job?.state === JobState.queued || job?.state === JobState.running
  );
}

export function useScenes(projectId: string | undefined) {
  return useQuery({
    queryKey: projectQueryKeys.scenes(projectId ?? ''),
    queryFn: ({ signal }) => listScenes(projectId as string, signal),
    enabled: Boolean(projectId),
  });
}

export function useUpdateProjectSource(projectId: string | undefined) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { revision: number; originalText: string }) =>
      updateProjectOriginalText(
        projectId as string,
        variables.revision,
        variables.originalText,
      ),
    onSuccess: (project) => {
      queryClient.setQueryData(projectQueryKeys.detail(project.id), project);
      void queryClient.invalidateQueries({
        queryKey: projectQueryKeys.lists(),
      });
    },
    onError: (error) => {
      if (
        projectId &&
        error instanceof ApiError &&
        error.status === 409 &&
        error.current &&
        typeof error.current.id === 'string' &&
        typeof error.current.revision === 'number'
      ) {
        // 保留组件内草稿，但把最新 revision 写回缓存，下一次重试立即使用新版本。
        queryClient.setQueryData<Project>(
          projectQueryKeys.detail(projectId),
          error.current as unknown as Project,
        );
        void queryClient.invalidateQueries({
          queryKey: projectQueryKeys.lists(),
        });
      }
    },
  });
}

export function useGenerateScenes(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (
      variables: SceneGenerateInput & { idempotencyKey: string },
    ) => {
      const { idempotencyKey, ...input } = variables;
      return generateScenes(input, idempotencyKey);
    },
    onSuccess: (job) => {
      rememberJob(queryClient, job);
      void queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId),
      });
    },
  });
}

export function usePolledJob(
  jobId: string | null,
  projectId: string,
) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: scriptJobQueryKeys.detail(jobId ?? ''),
    queryFn: ({ signal }) => getJob(jobId as string, signal),
    enabled: Boolean(jobId),
    refetchInterval: (current) =>
      isActiveJob(current.state.data) ? 750 : false,
    refetchIntervalInBackground: true,
  });
  const handledJobRef = useRef<string | null>(null);

  useEffect(() => {
    const job = query.data;
    if (!job) {
      return;
    }
    if (isActiveJob(job)) {
      handledJobRef.current = null;
      return;
    }
    const currentJobId = getJobIdentifier(job);
    if (handledJobRef.current === currentJobId) {
      return;
    }
    handledJobRef.current = currentJobId;
    // 任务进入终态后统一失效项目内查询，确保场次、角色与分镜缓存都回读最新结果。
    void queryClient.invalidateQueries();
  }, [projectId, query.data, queryClient]);

  return query;
}

export function useCancelTrackedJob(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (jobId: string) => cancelJob(jobId),
    onSuccess: (job) => {
      const jobId = rememberJob(queryClient, job);
      void queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId),
      });
      void queryClient.invalidateQueries({
        queryKey: scriptJobQueryKeys.detail(jobId),
      });
    },
  });
}

export function useCreateScene(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: SceneCreate) => createScene(projectId, payload),
    onSuccess: (scene) => {
      replaceSceneInCache(queryClient, projectId, scene);
      void queryClient.invalidateQueries({
        queryKey: projectQueryKeys.detail(projectId),
      });
    },
  });
}

export function useUpdateScene(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { sceneId: string; payload: ScenePatch }) =>
      updateScene(variables.sceneId, variables.payload),
    onSuccess: (scene) => {
      replaceSceneInCache(queryClient, projectId, scene);
    },
    onError: (error) => {
      if (
        error instanceof ApiError &&
        error.status === 409 &&
        isSceneRecord(error.current)
      ) {
        replaceSceneInCache(queryClient, projectId, error.current);
      }
    },
  });
}

export function useDeleteScene(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { sceneId: string; revision: number }) =>
      deleteScene(variables.sceneId, variables.revision),
    onSuccess: (_result, variables) => {
      queryClient.setQueryData<Scene[]>(
        projectQueryKeys.scenes(projectId),
        (current) =>
          current?.filter((scene) => scene.id !== variables.sceneId) ?? [],
      );
      void queryClient.invalidateQueries({
        queryKey: projectQueryKeys.detail(projectId),
      });
    },
  });
}

export function useReorderScenes(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { revision: number; sceneIds: string[] }) =>
      reorderScenes(projectId, variables),
    onSuccess: async (scenes) => {
      queryClient.setQueryData(
        projectQueryKeys.scenes(projectId),
        sortScenes(scenes),
      );
      await queryClient.invalidateQueries({
        queryKey: projectQueryKeys.detail(projectId),
      });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) {
        void queryClient.invalidateQueries({
          queryKey: projectQueryKeys.detail(projectId),
        });
        void queryClient.invalidateQueries({
          queryKey: projectQueryKeys.scenes(projectId),
        });
      }
    },
  });
}

export function useConfirmScene(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: {
      sceneId: string;
      revision: number;
      idempotencyKey: string;
    }) =>
      confirmScene(
        variables.sceneId,
        variables.revision,
        variables.idempotencyKey,
      ),
    onSuccess: (data) => {
      const scene = extractScene(data);
      if (scene) {
        replaceSceneInCache(queryClient, projectId, scene);
      }
      if (extractJobId(data)) {
        void queryClient.invalidateQueries({
          queryKey: jobQueryKeys.project(projectId),
        });
      }
    },
  });
}

export function useUnlockScene(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: { sceneId: string; revision: number }) =>
      unlockScene(variables.sceneId, variables.revision),
    onSuccess: (data) => {
      const scene = extractScene(data);
      if (scene) {
        replaceSceneInCache(queryClient, projectId, scene);
      }
    },
  });
}

export function useRegenerateScene(sceneId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: {
      payload: SceneRegeneratePayload;
      idempotencyKey: string;
    }): Promise<SceneRegenerateData> =>
      regenerateScene(
        sceneId,
        variables.payload,
        variables.idempotencyKey,
      ),
    onSuccess: (data) => {
      if (data.job) {
        rememberJob(queryClient, data.job);
        if (data.job.projectId) {
          void queryClient.invalidateQueries({
            queryKey: jobQueryKeys.project(data.job.projectId),
          });
        }
      }
    },
  });
}

export function useGenerateScripts(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: {
      sceneId: string;
      revision: number;
      idempotencyKey: string;
    }) =>
      generateScripts(
        variables.sceneId,
        variables.revision,
        variables.idempotencyKey,
      ),
    onSuccess: (job) => {
      rememberJob(queryClient, job);
      void queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId),
      });
    },
  });
}
