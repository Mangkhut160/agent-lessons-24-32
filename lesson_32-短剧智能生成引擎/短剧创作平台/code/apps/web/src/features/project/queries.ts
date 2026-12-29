import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { createProject, getProject, listProjects, listScenes } from './api';

import type { ProjectCreate } from '@/shared/contracts';

export const projectQueryKeys = {
  all: ['projects'] as const,
  lists: () => [...projectQueryKeys.all, 'list'] as const,
  detail: (projectId: string) =>
    [...projectQueryKeys.all, 'detail', projectId] as const,
  scenes: (projectId: string) =>
    [...projectQueryKeys.all, 'scenes', projectId] as const,
};

export function useProjects(enabled = true) {
  return useQuery({
    queryKey: projectQueryKeys.lists(),
    queryFn: ({ signal }) => listProjects(signal),
    enabled,
  });
}

export function useProject(projectId: string | undefined) {
  return useQuery({
    queryKey: projectQueryKeys.detail(projectId ?? ''),
    queryFn: ({ signal }) => getProject(projectId as string, signal),
    enabled: Boolean(projectId),
  });
}

/** 场次数来自真实场次接口；汇总字段未提供时不做推算。 */
export function useSceneCount(projectId: string) {
  return useQuery({
    queryKey: projectQueryKeys.scenes(projectId),
    queryFn: ({ signal }) => listScenes(projectId, signal),
    select: (scenes) => scenes.length,
    retry: false,
    staleTime: 30_000,
  });
}

export function useCreateProject() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: ProjectCreate) => createProject(payload),
    onSuccess: (project) => {
      queryClient.setQueryData(projectQueryKeys.detail(project.id), project);
      // 列表在后台失效并刷新；创建成功后的跳转不等待列表请求。
      void queryClient.invalidateQueries({
        queryKey: projectQueryKeys.lists(),
      });
    },
  });
}
