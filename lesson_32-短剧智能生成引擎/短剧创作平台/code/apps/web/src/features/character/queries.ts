import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { assetQueryKeys } from '@/features/assets/queries';
import { ApiError } from '@/shared/api/client';
import { ErrorCode } from '@/shared/contracts';
import { jobQueryKeys } from '@/shared/jobs/queries';

import {
  cancelCharacterJob,
  generateCharacterPortraits,
  getCharacterJob,
  getCharacterPortraitImpact,
  listCharacters,
  selectCharacterPortrait,
  updateCharacter,
} from './api';
import { isActiveJobState, normalizeCharacter } from './types';

import type { QueryClient } from '@tanstack/react-query';

import type {
  CharacterImpactView,
  CharacterPatch,
  CharacterView,
  CurrentPortraitPayload,
  PortraitGeneratePayload,
} from './types';

export const characterQueryKeys = {
  all: ['characters'] as const,
  list: (projectId: string) =>
    [...characterQueryKeys.all, 'list', projectId] as const,
  impact: (characterId: string) =>
    [...characterQueryKeys.all, 'impact', characterId] as const,
  job: (jobId: string) =>
    [...characterQueryKeys.all, 'job', jobId] as const,
};

function replaceCharacterInList(
  current: CharacterView[] | undefined,
  updated: CharacterView,
): CharacterView[] | undefined {
  if (!current) {
    return undefined;
  }
  return current.map((item) => (item.id === updated.id ? updated : item));
}

function applyConflictUpdate(
  queryClient: QueryClient,
  projectId: string,
  error: Error,
): boolean {
  if (
    !(error instanceof ApiError) ||
    error.code !== ErrorCode.REVISION_CONFLICT
  ) {
    return false;
  }
  const latest = normalizeCharacter(error.current);
  if (!latest) {
    return false;
  }
  queryClient.setQueryData<CharacterView[]>(
    characterQueryKeys.list(projectId),
    (current) => replaceCharacterInList(current, latest),
  );
  void queryClient.invalidateQueries({
    queryKey: characterQueryKeys.impact(latest.id),
  });
  return true;
}

export function useCharacters(projectId: string) {
  return useQuery({
    queryKey: characterQueryKeys.list(projectId),
    queryFn: ({ signal }) => listCharacters(projectId, signal),
    enabled: Boolean(projectId),
    staleTime: 10_000,
  });
}

export function usePortraitImpact(characterId: string, enabled: boolean) {
  return useQuery<CharacterImpactView>({
    queryKey: characterQueryKeys.impact(characterId),
    queryFn: ({ signal }) => getCharacterPortraitImpact(characterId, signal),
    enabled: Boolean(characterId) && enabled,
    staleTime: 0,
    retry: false,
  });
}

export function useCharacterJob(jobId: string | null | undefined) {
  return useQuery({
    queryKey: characterQueryKeys.job(jobId ?? ''),
    queryFn: ({ signal }) => getCharacterJob(jobId ?? '', signal),
    enabled: Boolean(jobId),
    staleTime: 0,
    retry: false,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state && isActiveJobState(state) ? 800 : false;
    },
  });
}

export function usePatchCharacter(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      characterId,
      payload,
    }: {
      characterId: string;
      payload: CharacterPatch;
    }) => updateCharacter(characterId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData<CharacterView[]>(
        characterQueryKeys.list(projectId),
        (current) => replaceCharacterInList(current, updated),
      );
      void queryClient.invalidateQueries({
        queryKey: assetQueryKeys.all,
      });
    },
    onError: (error) => {
      applyConflictUpdate(queryClient, projectId, error);
    },
  });
}

export function useSelectPortrait(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      characterId,
      payload,
    }: {
      characterId: string;
      payload: CurrentPortraitPayload;
    }) => selectCharacterPortrait(characterId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData<CharacterView[]>(
        characterQueryKeys.list(projectId),
        (current) => replaceCharacterInList(current, updated),
      );
      void queryClient.invalidateQueries({
        queryKey: assetQueryKeys.all,
      });
    },
    onError: (error) => {
      applyConflictUpdate(queryClient, projectId, error);
    },
  });
}

export function useGeneratePortraits(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      characterId,
      payload,
      idempotencyKey,
    }: {
      characterId: string;
      payload: PortraitGeneratePayload;
      idempotencyKey?: string;
    }) =>
      generateCharacterPortraits(characterId, payload, idempotencyKey),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: jobQueryKeys.project(projectId),
      });
    },
    onError: (error) => {
      applyConflictUpdate(queryClient, projectId, error);
    },
  });
}

export function useCancelCharacterJob(projectId?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: cancelCharacterJob,
    onSuccess: (job) => {
      queryClient.setQueryData(characterQueryKeys.job(job.id), job);
      const targetProjectId = projectId ?? job.projectId ?? '';
      if (targetProjectId) {
        void queryClient.invalidateQueries({
          queryKey: jobQueryKeys.project(targetProjectId),
        });
      }
    },
  });
}
