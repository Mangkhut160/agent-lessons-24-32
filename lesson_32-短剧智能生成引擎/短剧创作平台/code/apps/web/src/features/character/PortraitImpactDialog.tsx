import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';

import { Icon } from '@/shared/components/Icon';

import { CurrentPortraitRequestReplacementMode } from './types';

import type {
  CharacterImpactView,
  CharacterPortraitVersion,
} from './types';

interface PortraitImpactDialogProps {
  projectId: string;
  characterName: string;
  version: CharacterPortraitVersion;
  impact: CharacterImpactView | undefined;
  isLoading: boolean;
  impactError: Error | null;
  isSubmitting: boolean;
  submitError: string | null;
  onClose: () => void;
  onConfirm: (mode: CurrentPortraitRequestReplacementMode) => void;
  onRetryImpact: () => void;
}

function formatSeconds(value: number): string {
  return `${value.toFixed(1)}s`;
}

function storyboardPath(
  projectId: string,
  sceneId: string,
  scriptId: string,
  subshotId?: string,
): string {
  const params = new URLSearchParams({ scene: sceneId, script: scriptId });
  if (subshotId) {
    params.set('subshot', subshotId);
  }
  return `/p/${encodeURIComponent(projectId)}/storyboard?${params.toString()}`;
}

export function PortraitImpactDialog({
  projectId,
  characterName,
  version,
  impact,
  isLoading,
  impactError,
  isSubmitting,
  submitError,
  onClose,
  onConfirm,
  onRetryImpact,
}: PortraitImpactDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing && !isSubmitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSubmitting, onClose]);

  const canConfirm =
    Boolean(impact) && !isLoading && !impactError && !isSubmitting;
  const hasImpactItems = Boolean(
    impact &&
      (impact.affectedSubshots.length > 0 ||
        impact.affectedScripts.length > 0),
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="portrait-impact-title"
        tabIndex={-1}
        className="flex max-h-[min(760px,calc(100vh-2rem))] w-full max-w-2xl flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-xl outline-none"
      >
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-line px-6">
          <h2 id="portrait-impact-title" className="text-base font-semibold">
            更换当前定妆图
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="关闭影响范围对话框"
            className="rounded p-1.5 text-faint hover:bg-subtle hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-6 py-5">
          <p className="text-sm leading-6 text-muted">
            将「{characterName}」的当前定妆图切换为版本 v{version.versionNo}。
          </p>

          <dl
            aria-label="替换影响范围"
            className="grid grid-cols-2 divide-x divide-line rounded-md border border-line bg-canvas"
          >
            <div className="px-4 py-3">
              <dt className="text-[11px] text-faint">引用子分镜</dt>
              <dd className="mt-1 text-lg font-semibold tabular-nums text-ink">
                {impact ? impact.subshotCount : '—'}
              </dd>
            </div>
            <div className="px-4 py-3">
              <dt className="text-[11px] text-faint">其中已出视频脚本</dt>
              <dd className="mt-1 text-lg font-semibold tabular-nums text-ink">
                {impact ? impact.videoScriptCount : '—'}
              </dd>
            </div>
          </dl>

          {isLoading && !impact && (
            <p role="status" className="text-xs text-faint">
              正在计算影响范围
            </p>
          )}

          {impactError && (
            <div
              role="alert"
              className="flex items-center justify-between gap-3 rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs text-danger"
            >
              <span>{impactError.message || '影响范围读取失败'}</span>
              <button
                type="button"
                onClick={onRetryImpact}
                className="shrink-0 rounded border border-danger/30 px-2.5 py-1 text-[11px] hover:bg-danger/10"
              >
                重新读取
              </button>
            </div>
          )}

          {impact && !hasImpactItems && (
            <p className="text-xs text-faint">
              没有受影响的子分镜或视频脚本。
            </p>
          )}

          {impact && impact.affectedSubshots.length > 0 && (
            <section>
              <h3 className="text-xs font-medium text-muted">
                受影响子分镜 · {impact.affectedSubshots.length}
              </h3>
              <ul className="mt-2 max-h-40 divide-y divide-line overflow-y-auto rounded-md border border-line">
                {impact.affectedSubshots.map((subshot) => (
                  <li
                    key={subshot.subshotId}
                    className="flex items-center justify-between gap-3 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-ink">
                        子分镜 #{subshot.number}
                      </p>
                      <p className="mt-0.5 text-[11px] text-faint">
                        {formatSeconds(subshot.start)} -{' '}
                        {formatSeconds(subshot.end)}
                      </p>
                    </div>
                    <Link
                      to={storyboardPath(
                        projectId,
                        subshot.sceneId,
                        subshot.scriptId,
                        subshot.subshotId,
                      )}
                      aria-label={`定位子分镜 #${subshot.number}`}
                      className="shrink-0 text-[11px] font-medium text-accent hover:underline"
                    >
                      定位
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {impact && impact.affectedScripts.length > 0 && (
            <section>
              <h3 className="text-xs font-medium text-muted">
                受影响脚本 · {impact.affectedScripts.length}
              </h3>
              <ul className="mt-2 max-h-36 divide-y divide-line overflow-y-auto rounded-md border border-line">
                {impact.affectedScripts.map((script) => (
                  <li
                    key={script.scriptId}
                    className="flex items-center justify-between gap-3 px-3 py-2"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="text-xs font-medium text-ink">
                        脚本 #{script.number}
                      </span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          script.hasVideo
                            ? 'bg-warning/10 text-warning'
                            : 'bg-subtle text-muted'
                        }`}
                      >
                        {script.hasVideo ? '已有视频' : '暂无视频'}
                      </span>
                    </div>
                    <Link
                      to={storyboardPath(
                        projectId,
                        script.sceneId,
                        script.scriptId,
                      )}
                      aria-label={`定位脚本 #${script.number}`}
                      className="shrink-0 text-[11px] font-medium text-accent hover:underline"
                    >
                      定位
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {submitError && (
            <div
              role="alert"
              className="rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
            >
              {submitError}
            </div>
          )}

          <div className="grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
            <div>
              <p className="text-xs font-medium text-ink">仅新生成使用</p>
              <p className="mt-1 text-[11px] leading-5 text-muted">
                已有引用继续使用旧版本，后续生成使用版本 v{version.versionNo}。
              </p>
            </div>
            <div>
              <p className="text-xs font-medium text-ink">
                切换并标记需重抽
              </p>
              <p className="mt-1 text-[11px] leading-5 text-muted">
                当前定妆图立即切换，已有视频标记为需重抽，不自动重跑。
              </p>
            </div>
          </div>
        </div>

        <footer className="flex shrink-0 flex-wrap justify-end gap-2 border-t border-line bg-canvas/60 px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="h-9 rounded border border-line bg-surface px-4 text-sm text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="button"
            onClick={() =>
              onConfirm(CurrentPortraitRequestReplacementMode.newOnly)
            }
            disabled={!canConfirm}
            className="h-9 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isSubmitting ? '正在切换' : '仅新生成使用'}
          </button>
          <button
            type="button"
            onClick={() =>
              onConfirm(CurrentPortraitRequestReplacementMode.markStale)
            }
            disabled={!canConfirm}
            className="h-9 rounded border border-warning/40 bg-surface px-4 text-sm font-medium text-warning hover:bg-warning/5 disabled:cursor-not-allowed disabled:opacity-50"
          >
            切换并标记需重抽
          </button>
        </footer>
      </div>
    </div>
  );
}
