import { getErrorMessage } from './api';
import { useCancelTrackedJob, usePolledJob } from './queries';

import type { JobState } from '@/shared/contracts';

const JOB_STATE_LABELS: Record<JobState, string> = {
  queued: '排队中',
  running: '生成中',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
};

function completionMessage(label: string): string {
  if (label === '生成场次') {
    return '场次生成完成，列表已刷新';
  }
  if (label === '重新生成场次') {
    return '场次重新生成完成，列表已刷新';
  }
  if (label === '归纳角色') {
    return '人物归纳完成，角色库已更新';
  }
  if (label === '生成分镜脚本') {
    return '分镜脚本已生成，可进入分镜工作台查看';
  }
  return `${label}已完成`;
}

interface JobStatusBannerProps {
  jobId: string;
  label: string;
  projectId: string;
  onClose: () => void;
}

export function JobStatusBanner({
  jobId,
  label,
  projectId,
  onClose,
}: JobStatusBannerProps) {
  const jobQuery = usePolledJob(jobId, projectId);
  const cancelMutation = useCancelTrackedJob(projectId);
  const job = jobQuery.data;
  const active =
    job?.state === 'queued' || job?.state === 'running';

  return (
    <section
      aria-live="polite"
      aria-label="当前任务"
      className="border-b border-line bg-accent-soft/45 px-6 py-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="rounded bg-surface px-2 py-0.5 text-[11px] font-medium text-accent">
            {job ? JOB_STATE_LABELS[job.state] : '正在读取'}
          </span>
          <span className="text-[13px] font-medium text-ink">{label}</span>
          {job && (
            <span className="text-[11px] text-faint">
              预估 {job.estimatedPoints} 积分
              {job.releasedPoints > 0 ? ` · 已返还 ${job.releasedPoints}` : ''}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {active && (
            <button
              type="button"
              onClick={() => cancelMutation.mutate(jobId)}
              disabled={
                cancelMutation.isPending || Boolean(job?.cancelRequested)
              }
              className="h-7 rounded border border-line bg-surface px-2.5 text-[12px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              {job?.cancelRequested ? '取消中' : '取消任务'}
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="h-7 rounded border border-line bg-surface px-2.5 text-[12px] text-muted hover:border-faint hover:text-ink"
          >
            收起
          </button>
        </div>
      </div>

      {jobQuery.isLoading && !job && (
        <p role="status" className="mt-2 text-xs text-muted">
          正在读取任务状态
        </p>
      )}

      {job && active && (
        <div
          role="progressbar"
          aria-label={`${label}进度`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={job.progress}
          className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-surface"
        >
          <div
            className="h-full rounded-full bg-accent transition-[width]"
            style={{ width: `${Math.max(4, job.progress)}%` }}
          />
        </div>
      )}

      {job?.state === 'succeeded' && (
        <p role="status" className="mt-2 text-xs text-success">
          {completionMessage(label)}
        </p>
      )}

      {job?.state === 'failed' && (
        <p role="alert" className="mt-2 text-xs leading-5 text-danger">
          {job.errorMessage || '任务执行失败，请重新提交。'}
        </p>
      )}

      {job?.state === 'canceled' && (
        <p className="mt-2 text-xs text-muted">任务已取消，未完成的产物不会写入。</p>
      )}

      {job?.warnings && job.warnings.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs leading-5 text-warning">
          {job.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}

      {jobQuery.isError && (
        <div role="alert" className="mt-2 flex items-center gap-2 text-xs text-danger">
          <span>
            {getErrorMessage(jobQuery.error, '任务状态读取失败，请稍后重试。')}
          </span>
          <button
            type="button"
            onClick={() => void jobQuery.refetch()}
            className="rounded border border-line bg-surface px-2 py-1 text-muted hover:text-ink"
          >
            重新读取
          </button>
        </div>
      )}

      {cancelMutation.isError && (
        <p role="alert" className="mt-2 text-xs text-danger">
          {getErrorMessage(cancelMutation.error, '取消任务失败，请稍后重试。')}
        </p>
      )}
    </section>
  );
}
