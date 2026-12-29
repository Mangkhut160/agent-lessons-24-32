import { useEffect, useMemo, useRef, useState } from 'react';
import { matchPath, useLocation } from 'react-router-dom';

import { Icon } from '@/shared/components/Icon';
import { JobState } from '@/shared/contracts';
import {
  isActiveJob,
  useCancelJob,
  useProjectJobs,
  useRetryJob,
} from '@/shared/jobs/queries';

import type { Job } from '@/shared/contracts';
import { useQueryClient } from '@tanstack/react-query';

const JOB_LABELS: Record<string, string> = {
  'scene.generate': '拆分场次',
  'scene.regenerate': '重出场次',
  'character.sync': '归纳角色',
  'portrait.generate': '生成定妆',
  'script.generate': '生成分镜脚本',
  'script.split': '拆分子分镜',
  'keyframe.generate': '生成关键帧',
  'video.generate': '生成视频',
};

const STATE_LABELS: Record<JobState, string> = {
  [JobState.queued]: '排队中',
  [JobState.running]: '生成中',
  [JobState.succeeded]: '已完成',
  [JobState.failed]: '失败',
  [JobState.canceled]: '已取消',
};

function jobLabel(job: Job): string {
  return JOB_LABELS[job.jobType] ?? job.jobType;
}

function jobTarget(job: Job): string | null {
  const result = job.result ?? {};
  for (const key of [
    'scriptId',
    'subshotId',
    'characterId',
    'sceneId',
    'assetId',
    'targetId',
  ]) {
    const value = result[key];
    if (typeof value === 'string' && value) {
      return `${key} ${value.slice(0, 10)}`;
    }
  }
  for (const key of ['scriptIds', 'sceneIds', 'characterIds', 'subshotIds']) {
    const value = result[key];
    if (Array.isArray(value) && value.length > 0) {
      return `${key} ${value.length} 项`;
    }
  }
  return null;
}

function formatElapsed(job: Job): string {
  const start = new Date(job.startedAt ?? job.createdAt).getTime();
  const end = job.finishedAt ? new Date(job.finishedAt).getTime() : Date.now();
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) {
    return '耗时未知';
  }
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  return seconds < 60
    ? `${seconds} 秒`
    : `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
}

function stateTone(state: JobState): string {
  if (state === JobState.succeeded) {
    return 'bg-success/10 text-success';
  }
  if (state === JobState.failed) {
    return 'bg-danger/10 text-danger';
  }
  if (state === JobState.canceled) {
    return 'bg-subtle text-muted';
  }
  return 'bg-accent-soft text-accent';
}

function JobRow({
  job,
  onCancel,
  onRetry,
  cancelPending,
  retryPending,
}: {
  job: Job;
  onCancel: (job: Job) => void;
  onRetry: (job: Job) => void;
  cancelPending: boolean;
  retryPending: boolean;
}) {
  const active = isActiveJob(job);
  const target = jobTarget(job);
  return (
    <li className="border-b border-line px-4 py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-[13px] font-medium">
              {jobLabel(job)}
            </span>
            <span
              className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${stateTone(job.state)}`}
            >
              {STATE_LABELS[job.state]}
            </span>
            {job.attempt > 1 && active && (
              <span className="text-[10px] text-faint">
                第 {job.attempt} 次尝试
              </span>
            )}
          </div>
          <p className="mt-1 text-[11px] text-faint">
            {target ? `${target} · ` : ''}
            预估 {job.estimatedPoints} 积分 · {formatElapsed(job)}
            {job.releasedPoints > 0 ? ` · 已返还 ${job.releasedPoints}` : ''}
          </p>
          {job.errorMessage && (
            <p className="mt-1.5 text-[11px] leading-4 text-danger">
              {job.errorMessage}
            </p>
          )}
        </div>

        {active && (
          <button
            type="button"
            onClick={() => onCancel(job)}
            disabled={cancelPending || job.cancelRequested}
            className="shrink-0 rounded border border-line px-2 py-1 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            {job.cancelRequested ? '取消中' : '取消'}
          </button>
        )}
        {!active &&
          (job.state === JobState.failed ||
            job.state === JobState.canceled) && (
            <button
              type="button"
              onClick={() => onRetry(job)}
              disabled={retryPending}
              className="shrink-0 rounded border border-line px-2 py-1 text-[11px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              {retryPending ? '重试中' : '重试'}
            </button>
          )}
      </div>

      {active && (
        <div
          role="progressbar"
          aria-label={`${jobLabel(job)}进度`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={job.progress}
          className="mt-2 h-1.5 overflow-hidden rounded-full bg-subtle"
        >
          <div
            className="h-full rounded-full bg-accent transition-[width]"
            style={{ width: `${Math.max(4, job.progress)}%` }}
          />
        </div>
      )}
    </li>
  );
}

export function JobsPanel() {
  const location = useLocation();
  const projectId = matchPath('/p/:projectId/*', location.pathname)?.params
    .projectId;
  const jobsQuery = useProjectJobs(projectId);
  const cancelMutation = useCancelJob(projectId);
  const retryMutation = useRetryJob(projectId);
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const previousActive = useRef<Set<string>>(new Set());

  const jobs = useMemo(
    () =>
      [...(jobsQuery.data ?? [])].sort((left, right) =>
        right.createdAt.localeCompare(left.createdAt),
      ),
    [jobsQuery.data],
  );
  const activeJobs = jobs.filter(isActiveJob);
  const aggregateProgress =
    activeJobs.length > 0
      ? Math.round(
          activeJobs.reduce((sum, job) => sum + job.progress, 0) /
            activeJobs.length,
        )
      : 0;

  // 轮询发现任一任务刚进入终态时刷新项目内所有业务查询，避免各模块重复订阅任务。
  useEffect(() => {
    const activeIds = new Set(activeJobs.map((job) => job.id));
    const finished = [...previousActive.current].some(
      (jobId) => !activeIds.has(jobId),
    );
    previousActive.current = activeIds;
    if (finished) {
      void queryClient.invalidateQueries();
    }
  }, [activeJobs, queryClient]);

  if (!projectId) {
    return null;
  }

  if (!open) {
    const hasFailed = jobs.some((job) => job.state === JobState.failed);
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed bottom-5 right-5 z-30 flex h-10 items-center gap-2 rounded-full border border-line bg-surface px-4 text-[13px] font-medium text-ink shadow-lg hover:border-faint"
        aria-label={
          activeJobs.length > 0
            ? `任务面板，${activeJobs.length} 个任务进行中`
            : '打开任务面板'
        }
      >
        <span
          className={`h-2 w-2 rounded-full ${
            activeJobs.length > 0
              ? 'animate-pulse bg-accent'
              : hasFailed
                ? 'bg-danger'
                : 'bg-success'
          }`}
        />
        任务
        {activeJobs.length > 0 && (
          <span className="rounded-full bg-accent px-1.5 text-[11px] text-white">
            {activeJobs.length}
          </span>
        )}
      </button>
    );
  }

  return (
    <section
      aria-label="任务面板"
      className="fixed bottom-5 right-5 z-30 flex max-h-[480px] w-[380px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-xl"
    >
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-line px-4">
        <div className="flex items-center gap-2">
          <h2 className="text-[13px] font-medium">任务</h2>
          <span className="text-[11px] text-faint">
            {activeJobs.length > 0
              ? `${activeJobs.length} 个进行中`
              : jobs.length > 0
                ? `${jobs.length} 条记录`
                : '暂无记录'}
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded p-1.5 text-faint hover:bg-subtle hover:text-ink"
            aria-label="收起任务面板"
          >
            <Icon name="chevron-right" className="h-4 w-4" />
          </button>
        </div>
      </header>

      {activeJobs.length > 0 && (
        <div
          role="progressbar"
          aria-label="任务总进度"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={aggregateProgress}
          className="h-1 shrink-0 bg-subtle"
        >
          <div
            className="h-full bg-accent transition-[width]"
            style={{ width: `${Math.max(4, aggregateProgress)}%` }}
          />
        </div>
      )}

      {(cancelMutation.isError || retryMutation.isError) && (
        <p
          role="alert"
          className="shrink-0 border-b border-danger/20 bg-danger/5 px-4 py-2 text-[11px] text-danger"
        >
          {(cancelMutation.error ?? retryMutation.error)?.message ||
            '任务操作未完成，请重试。'}
        </p>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        {jobsQuery.isLoading && (
          <p role="status" className="px-4 py-8 text-center text-xs text-faint">
            正在读取任务
          </p>
        )}
        {jobsQuery.isError && (
          <div role="alert" className="px-4 py-8 text-center">
            <p className="text-xs text-danger">任务读取失败</p>
            <button
              type="button"
              onClick={() => void jobsQuery.refetch()}
              className="mt-2 rounded border border-line px-3 py-1 text-xs text-muted hover:text-ink"
            >
              重新读取
            </button>
          </div>
        )}
        {!jobsQuery.isLoading && !jobsQuery.isError && jobs.length === 0 && (
          <p className="px-4 py-10 text-center text-xs text-faint">暂无任务</p>
        )}
        {jobs.length > 0 && (
          <ul>
            {jobs.map((job) => (
              <JobRow
                key={job.id}
                job={job}
                onCancel={(item) => cancelMutation.mutate(item.id)}
                onRetry={(item) => retryMutation.mutate(item.id)}
                cancelPending={
                  cancelMutation.isPending &&
                  cancelMutation.variables === job.id
                }
                retryPending={
                  retryMutation.isPending &&
                  retryMutation.variables === job.id
                }
              />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
