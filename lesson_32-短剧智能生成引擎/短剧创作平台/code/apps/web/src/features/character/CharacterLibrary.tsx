import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Navigate, Link, useParams } from 'react-router-dom';

import { Icon } from '@/shared/components/Icon';

import { CharacterEditor } from './CharacterEditor';
import { PortraitImage } from './PortraitImage';
import { characterQueryKeys, useCharacterJob, useCharacters } from './queries';
import { CharacterStatusBadge } from './StatusBadge';
import {
  CharacterStatus,
  JobState,
  characterThumbnailUrl,
  isActiveJobState,
} from './types';

import type { CharacterJob, CharacterView, PortraitRun } from './types';

interface CharacterLibraryProps {
  projectId: string;
  initialCharacterId?: string;
}

interface PortraitJobObserverProps {
  projectId: string;
  characterId: string;
  jobId: string;
  onJobChange: (characterId: string, job: CharacterJob) => void;
}

function PortraitJobObserver({
  projectId,
  characterId,
  jobId,
  onJobChange,
}: PortraitJobObserverProps) {
  const queryClient = useQueryClient();
  const jobQuery = useCharacterJob(jobId);
  const handledTerminal = useRef(false);

  useEffect(() => {
    if (jobQuery.data) {
      onJobChange(characterId, jobQuery.data);
    }
  }, [characterId, jobQuery.data, onJobChange]);

  useEffect(() => {
    const job = jobQuery.data;
    if (!job || handledTerminal.current) {
      return;
    }
    if (job.state === JobState.succeeded) {
      handledTerminal.current = true;
      void queryClient.invalidateQueries({
        queryKey: characterQueryKeys.list(projectId),
      });
      return;
    }
    if (
      job.state === JobState.failed ||
      job.state === JobState.canceled
    ) {
      handledTerminal.current = true;
    }
  }, [jobQuery.data, projectId, queryClient]);

  return null;
}

function CharacterListItem({
  character,
  selected,
  generating,
  onSelect,
}: {
  character: CharacterView;
  selected: boolean;
  generating: boolean;
  onSelect: () => void;
}) {
  const thumbnailUrl = characterThumbnailUrl(character);
  const disabled = character.status === CharacterStatus.disabled;

  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-current={selected ? 'true' : undefined}
        className={`flex w-full items-start gap-3 rounded-md px-3 py-3 text-left transition-colors ${
          selected ? 'bg-accent-soft' : 'hover:bg-subtle'
        }`}
      >
        <div
          className={`h-12 w-12 shrink-0 overflow-hidden rounded border border-line bg-subtle ${
            disabled ? 'opacity-60' : ''
          }`}
        >
          {thumbnailUrl ? (
            <PortraitImage
              src={thumbnailUrl}
              alt={`${character.name} 缩略图`}
              imageClassName="h-full w-full object-cover"
              placeholderClassName="h-full w-full"
            />
          ) : (
            <span className="flex h-full w-full items-center justify-center text-faint">
              <Icon name="characters" className="h-5 w-5" />
            </span>
          )}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span
              className={`truncate text-sm font-medium ${
                disabled ? 'text-muted' : 'text-ink'
              }`}
            >
              {character.name}
            </span>
            <CharacterStatusBadge status={character.status} />
          </div>

          <p
            title={
              character.aliases.length > 0
                ? character.aliases.join('、')
                : undefined
            }
            className="mt-0.5 truncate text-[11px] text-muted"
          >
            {character.aliases.length > 0
              ? `别名：${character.aliases.join('、')}`
              : `出场顺序 #${character.appearanceOrder}`}
          </p>

          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-faint">
            {generating && (
              <span className="font-medium text-accent">生成中</span>
            )}
            <span>场次 {character.sceneCount}</span>
            <span>子分镜 {character.subshotCount}</span>
            <span>视频 {character.videoCount}</span>
          </div>
        </div>
      </button>
    </li>
  );
}

function CharacterListSkeleton() {
  return (
    <div
      role="status"
      aria-label="正在读取角色"
      className="flex min-h-0 flex-1 flex-col xl:flex-row"
    >
      <span className="sr-only">正在读取角色</span>
      <aside className="w-full shrink-0 border-b border-line bg-surface p-3 xl:w-72 xl:border-b-0 xl:border-r">
        <div className="space-y-3">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="flex items-center gap-3 px-1 py-1">
              <div className="h-12 w-12 animate-pulse rounded bg-subtle" />
              <div className="flex-1 space-y-2">
                <div className="h-3.5 w-1/2 animate-pulse rounded bg-subtle" />
                <div className="h-3 w-3/4 animate-pulse rounded bg-subtle" />
              </div>
            </div>
          ))}
        </div>
      </aside>
      <div className="min-w-0 flex-1 bg-surface p-6">
        <div className="h-6 w-40 animate-pulse rounded bg-subtle" />
        <div className="mt-6 grid grid-cols-3 gap-4">
          {Array.from({ length: 3 }, (_, index) => (
            <div
              key={index}
              className="h-20 animate-pulse rounded-md bg-subtle"
            />
          ))}
        </div>
        <div className="mt-6 h-72 w-full animate-pulse rounded-lg bg-subtle" />
      </div>
    </div>
  );
}

export function CharacterLibrary({
  projectId,
  initialCharacterId,
}: CharacterLibraryProps) {
  const charactersQuery = useCharacters(projectId);
  const [selectedCharacterId, setSelectedCharacterId] = useState<string | null>(
    initialCharacterId ?? null,
  );
  const [portraitRuns, setPortraitRuns] = useState<Record<string, PortraitRun>>(
    {},
  );
  const [jobStates, setJobStates] = useState<Record<string, CharacterJob>>({});

  const handlePortraitRunStarted = useCallback(
    (characterId: string, run: PortraitRun) => {
      setPortraitRuns((current) => ({ ...current, [characterId]: run }));
      setJobStates((current) => {
        const next = { ...current };
        delete next[characterId];
        return next;
      });
    },
    [],
  );

  const handleJobChange = useCallback(
    (characterId: string, job: CharacterJob) => {
      setJobStates((current) => {
        const previous = current[characterId];
        if (
          previous &&
          previous.id === job.id &&
          previous.state === job.state &&
          previous.progress === job.progress &&
          previous.cancelRequested === job.cancelRequested &&
          previous.updatedAt === job.updatedAt
        ) {
          return current;
        }
        return { ...current, [characterId]: job };
      });
    },
    [],
  );

  const characters = charactersQuery.data ?? [];
  const selectedCharacter =
    characters.find((character) => character.id === selectedCharacterId) ??
    characters[0] ??
    null;
  const activeCount = characters.filter(
    (character) => character.status === CharacterStatus.active,
  ).length;

  return (
    <div className="flex h-full min-h-0 flex-col bg-canvas">
      <header className="flex min-h-16 shrink-0 items-center justify-between gap-4 border-b border-line bg-surface px-6 py-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold text-ink">角色库</h1>
          <p className="mt-0.5 text-xs text-faint">
            {charactersQuery.isLoading
              ? '正在读取角色'
              : `共 ${characters.length} 位 · 启用 ${activeCount} 位`}
          </p>
        </div>
      </header>

      {charactersQuery.isError && (
        <div
          role="alert"
          className="flex min-h-[320px] flex-1 flex-col items-start justify-center bg-surface px-8"
        >
          <h2 className="text-base font-medium text-ink">角色列表读取失败</h2>
          <p className="mt-2 max-w-xl text-sm leading-6 text-muted">
            {charactersQuery.error.message ||
              '角色列表未读取成功，请确认后端服务可用后重试。'}
          </p>
          <button
            type="button"
            onClick={() => void charactersQuery.refetch()}
            disabled={charactersQuery.isFetching}
            className="mt-5 h-9 rounded border border-line bg-surface px-4 text-sm text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-60"
          >
            {charactersQuery.isFetching ? '正在重新读取' : '重新读取'}
          </button>
        </div>
      )}

      {charactersQuery.isLoading && <CharacterListSkeleton />}

      {!charactersQuery.isLoading &&
        !charactersQuery.isError &&
        characters.length === 0 && (
          <div className="flex min-h-0 flex-1 flex-col items-center justify-center bg-surface px-6 text-center">
            <span className="flex h-12 w-12 items-center justify-center rounded-full bg-subtle text-faint">
              <Icon name="characters" className="h-6 w-6" />
            </span>
            <h2 className="mt-4 text-base font-medium text-ink">还没有角色</h2>
            <Link
              to={`/p/${encodeURIComponent(projectId)}/script`}
              className="mt-5 inline-flex h-9 items-center rounded border border-line bg-surface px-4 text-sm text-muted hover:border-faint hover:text-ink"
            >
              前往剧本
            </Link>
          </div>
        )}

      {!charactersQuery.isLoading &&
        !charactersQuery.isError &&
        characters.length > 0 && (
          <div className="flex min-h-0 flex-1 flex-col xl:flex-row">
            <aside
              aria-label="角色列表"
              className="flex max-h-72 w-full shrink-0 flex-col border-b border-line bg-surface xl:max-h-none xl:w-72 xl:border-b-0 xl:border-r"
            >
              <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-4">
                <span className="text-[13px] font-medium text-ink">角色</span>
                <span className="text-[11px] text-faint">
                  {characters.length}
                </span>
              </div>
              <ul className="min-h-0 flex-1 overflow-y-auto p-2">
                {characters.map((character) => {
                  const run = portraitRuns[character.id];
                  const job = jobStates[character.id];
                  const generating =
                    Boolean(run) && (!job || isActiveJobState(job.state));
                  return (
                    <CharacterListItem
                      key={character.id}
                      character={character}
                      selected={selectedCharacter?.id === character.id}
                      generating={generating}
                      onSelect={() => setSelectedCharacterId(character.id)}
                    />
                  );
                })}
              </ul>
            </aside>

            <section
              aria-label="角色详情"
              className="min-h-0 min-w-0 flex-1 overflow-y-auto"
            >
              {selectedCharacter && (
                <CharacterEditor
                  key={selectedCharacter.id}
                  projectId={projectId}
                  character={selectedCharacter}
                  portraitRun={portraitRuns[selectedCharacter.id]}
                  onPortraitRunStarted={handlePortraitRunStarted}
                />
              )}
            </section>
          </div>
        )}

      {Object.entries(portraitRuns).map(([characterId, run]) => (
        <PortraitJobObserver
          key={`${characterId}:${run.jobId}`}
          projectId={projectId}
          characterId={characterId}
          jobId={run.jobId}
          onJobChange={handleJobChange}
        />
      ))}
    </div>
  );
}

export function CharacterLibraryPage() {
  const { projectId } = useParams<{ projectId: string }>();

  if (!projectId) {
    return <Navigate to="/projects" replace />;
  }

  return <CharacterLibrary projectId={projectId} />;
}
