import { useEffect, useState } from 'react';

import { toApiAssetUrl } from '@/shared/api/client';
import { Icon } from '@/shared/components/Icon';
import { AssetKind } from '@/shared/contracts';

import { formatDuration, formatNumber } from './logic';

import type { FormEvent, ReactNode } from 'react';
import type { Asset } from '@/shared/contracts';
import type {
  KeyframeDropMode,
  KeyframeGenerateInput,
  ScriptSplitRequest,
  StoryboardErrorView,
  StoryboardScene,
  StoryboardScript,
  StoryboardSubshot,
} from './types';
import { ScriptSplitRequestMode } from '@contracts/types';

export function ErrorDetailContent({
  error,
}: {
  error: StoryboardErrorView;
}) {
  return (
    <>
      <p className="text-xs font-medium">{error.title}</p>
      <p className="mt-1 text-xs leading-5">{error.message}</p>
      {error.details.length > 0 && (
        <ul className="mt-2 space-y-1 text-[11px] leading-4">
          {error.details.map((detail) => (
            <li key={detail}>· {detail}</li>
          ))}
        </ul>
      )}
    </>
  );
}

function DialogError({ error }: { error: StoryboardErrorView | null }) {
  if (!error) {
    return null;
  }
  return (
    <div
      role="alert"
      className="rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-danger"
    >
      <ErrorDetailContent error={error} />
    </div>
  );
}

interface DialogShellProps {
  titleId: string;
  title: string;
  pending: boolean;
  onClose: () => void;
  children: ReactNode;
  footer: ReactNode;
  widthClass?: string;
}

function DialogShell({
  titleId,
  title,
  pending,
  onClose,
  children,
  footer,
  widthClass = 'max-w-lg',
}: DialogShellProps) {
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing && !pending) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose, pending]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !pending) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={`w-full ${widthClass} overflow-hidden rounded-lg border border-line bg-surface shadow-xl`}
      >
        <header className="flex h-12 items-center justify-between border-b border-line px-4">
          <h2 id={titleId} className="text-sm font-medium text-ink">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            aria-label={`关闭${title}`}
            className="rounded p-1 text-faint hover:bg-subtle hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </header>
        <div className="space-y-4 px-5 py-4">{children}</div>
        <footer className="flex justify-end gap-2 border-t border-line bg-canvas/60 px-5 py-3">
          {footer}
        </footer>
      </div>
    </div>
  );
}

interface GenerateScriptDialogProps {
  scene: StoryboardScene;
  estimatedPoints?: number;
  pending: boolean;
  error: StoryboardErrorView | null;
  onClose: () => void;
  onConfirm: (input: { prompt?: string; targetDuration?: number }) => void;
}

export function GenerateScriptDialog({
  scene,
  estimatedPoints,
  pending,
  error,
  onClose,
  onConfirm,
}: GenerateScriptDialogProps) {
  const [prompt, setPrompt] = useState('');
  const [durationText, setDurationText] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    let targetDuration: number | undefined;
    if (durationText.trim()) {
      const parsed = Number(durationText);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setFormError('目标时长必须是大于 0 的数字。');
        return;
      }
      targetDuration = parsed;
    }
    setFormError(null);
    onConfirm({
      ...(prompt.trim() ? { prompt: prompt.trim() } : {}),
      ...(targetDuration !== undefined ? { targetDuration } : {}),
    });
  }

  return (
    <DialogShell
      titleId="generate-script-title"
      title="生成分镜脚本"
      pending={pending}
      onClose={onClose}
      footer={
        <>
          {estimatedPoints !== undefined && (
            <span className="mr-auto self-center text-[11px] text-faint">
              预估 {estimatedPoints} 积分
            </span>
          )}
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="submit"
            form="generate-script-form"
            disabled={pending || !scene.confirmed}
            className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {pending ? '正在提交' : '开始生成'}
          </button>
        </>
      }
    >
      <p className="text-xs leading-5 text-muted">
        将按当前场次“{scene.number}. {scene.title}”生成分镜脚本。未填写提示词时使用场次摘要。
      </p>

      {!scene.confirmed && (
        <div className="rounded border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
          场次尚未确认，请先在剧本工作台确认场次后再生成分镜脚本。
        </div>
      )}

      <form id="generate-script-form" onSubmit={handleSubmit} noValidate>
        <label className="block text-xs font-medium text-ink" htmlFor="generate-script-prompt">
          生成提示词（可选）
        </label>
        <textarea
          id="generate-script-prompt"
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          disabled={pending}
          rows={3}
          placeholder="不填则使用场次摘要"
          className="mt-1.5 w-full resize-y rounded border border-line bg-surface px-2.5 py-2 text-xs leading-5 placeholder:text-faint focus:border-accent disabled:bg-subtle"
        />

        <div className="mt-3 max-w-[220px]">
          <label
            className="block text-xs font-medium text-ink"
            htmlFor="generate-script-duration"
          >
            目标时长（秒，可选）
          </label>
          <input
            id="generate-script-duration"
            type="number"
            min="1"
            step="1"
            value={durationText}
            onChange={(event) => setDurationText(event.target.value)}
            disabled={pending}
            placeholder="使用服务端默认"
            className="mt-1.5 h-8 w-full rounded border border-line bg-surface px-2.5 text-xs tabular-nums focus:border-accent disabled:bg-subtle"
          />
        </div>

        {(formError || error) && (
          <div className="mt-4">
            {formError && (
              <p role="alert" className="text-xs text-danger">
                {formError}
              </p>
            )}
            <DialogError error={formError ? null : error} />
          </div>
        )}
      </form>
    </DialogShell>
  );
}

interface SplitScriptDialogProps {
  script: StoryboardScript;
  estimatedPoints?: number;
  pending: boolean;
  error: StoryboardErrorView | null;
  onClose: () => void;
  onConfirm: (
    payload: Pick<
      ScriptSplitRequest,
      'mode' | 'generateFirstFrames' | 'targetDuration'
    >,
  ) => void;
}

export function SplitScriptDialog({
  script,
  estimatedPoints,
  pending,
  error,
  onClose,
  onConfirm,
}: SplitScriptDialogProps) {
  const [mode, setMode] = useState<ScriptSplitRequestMode>(
    ScriptSplitRequestMode.replace,
  );
  const [generateFirstFrames, setGenerateFirstFrames] = useState(true);
  const [durationText, setDurationText] = useState(
    script.targetDuration !== null ? formatNumber(script.targetDuration) : '',
  );
  const [formError, setFormError] = useState<string | null>(null);

  if (script.locked) {
    return (
      <DialogShell
        titleId="split-script-title"
        title="拆分子分镜"
        pending={pending}
        onClose={onClose}
        footer={
          <button
            type="button"
            onClick={onClose}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink"
          >
            关闭
          </button>
        }
      >
        <div className="rounded border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
          脚本已锁定，请先解锁后再拆分子分镜。
        </div>
      </DialogShell>
    );
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    let targetDuration: number | undefined;
    if (durationText.trim()) {
      const parsed = Number(durationText);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setFormError('目标时长必须是大于 0 的数字。');
        return;
      }
      targetDuration = parsed;
    }
    setFormError(null);
    onConfirm({
      mode,
      generateFirstFrames,
      ...(targetDuration !== undefined ? { targetDuration } : {}),
    });
  }

  return (
    <DialogShell
      titleId="split-script-title"
      title="拆分子分镜"
      pending={pending}
      onClose={onClose}
      footer={
        <>
          {estimatedPoints !== undefined && (
            <span className="mr-auto self-center text-[11px] text-faint">
              预估 {estimatedPoints} 积分
            </span>
          )}
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="submit"
            form="split-script-form"
            disabled={pending}
            className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {pending ? '正在提交' : '生成子分镜'}
          </button>
        </>
      }
    >
      <p className="text-xs leading-5 text-muted">
        脚本 {String(script.number).padStart(2, '0')} · 当前{' '}
        {formatDuration(script.totalDuration)}。
      </p>

      {script.subshotCount > 0 && (
        <fieldset>
          <legend className="mb-2 text-xs font-medium text-ink">已有子分镜处理方式</legend>
          <div className="grid gap-2">
            <label
              className={`flex cursor-pointer items-start gap-2 rounded border px-3 py-2 text-xs ${
                mode === ScriptSplitRequestMode.replace
                  ? 'border-accent bg-accent-soft/50 text-ink'
                  : 'border-line text-muted'
              }`}
            >
              <input
                type="radio"
                name="split-mode"
                value={ScriptSplitRequestMode.replace}
                checked={mode === ScriptSplitRequestMode.replace}
                onChange={() => setMode(ScriptSplitRequestMode.replace)}
                className="mt-0.5"
              />
              <span>
                <span className="block font-medium">替换全部</span>
                <span className="mt-0.5 block text-[11px] leading-4 text-muted">
                  将作废现有 {script.subshotCount} 个子分镜及其关键帧引用。
                </span>
              </span>
            </label>
            <label
              className={`flex cursor-pointer items-start gap-2 rounded border px-3 py-2 text-xs ${
                mode === ScriptSplitRequestMode.append
                  ? 'border-accent bg-accent-soft/50 text-ink'
                  : 'border-line text-muted'
              }`}
            >
              <input
                type="radio"
                name="split-mode"
                value={ScriptSplitRequestMode.append}
                checked={mode === ScriptSplitRequestMode.append}
                onChange={() => setMode(ScriptSplitRequestMode.append)}
                className="mt-0.5"
              />
              <span>
                <span className="block font-medium">追加到末尾</span>
                <span className="mt-0.5 block text-[11px] leading-4 text-muted">
                  保留现有子分镜，新片段从最后一段结束时间继续。
                </span>
              </span>
            </label>
          </div>
        </fieldset>
      )}

      <form id="split-script-form" onSubmit={handleSubmit} noValidate className="space-y-3">
        <div className="max-w-[220px]">
          <label
            className="block text-xs font-medium text-ink"
            htmlFor="split-target-duration"
          >
            目标时长（秒）
          </label>
          <input
            id="split-target-duration"
            type="number"
            min="1"
            step="1"
            value={durationText}
            onChange={(event) => setDurationText(event.target.value)}
            disabled={pending}
            className="mt-1.5 h-8 w-full rounded border border-line bg-surface px-2.5 text-xs tabular-nums focus:border-accent disabled:bg-subtle"
          />
        </div>

        <label className="flex cursor-pointer items-center gap-2 text-xs text-muted">
          <input
            type="checkbox"
            checked={generateFirstFrames}
            onChange={(event) => setGenerateFirstFrames(event.target.checked)}
            disabled={pending}
          />
          同时为每段生成首帧
        </label>

        {(formError || error) && (
          <div>
            {formError && (
              <p role="alert" className="text-xs text-danger">
                {formError}
              </p>
            )}
            <DialogError error={formError ? null : error} />
          </div>
        )}
      </form>
    </DialogShell>
  );
}

interface UnlockScriptDialogProps {
  script: StoryboardScript;
  pending: boolean;
  error: StoryboardErrorView | null;
  onClose: () => void;
  onConfirm: () => void;
}

export function UnlockScriptDialog({
  script,
  pending,
  error,
  onClose,
  onConfirm,
}: UnlockScriptDialogProps) {
  return (
    <DialogShell
      titleId="unlock-script-title"
      title="解锁脚本"
      pending={pending}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={pending}
            className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {pending ? '正在解锁' : '确认解锁'}
          </button>
        </>
      }
    >
      <p className="text-xs leading-5 text-muted">
        解锁后将允许编辑脚本、拆分与重抽关键帧。已出视频不会自动作废，但后续依赖变更会显示内容变更提示。
      </p>
      {script.currentVideoVersionId && (
        <div className="rounded border border-warning/30 bg-warning/5 px-3 py-2 text-xs leading-5 text-warning">
          该脚本已有视频版本，请确认需要继续返修。
        </div>
      )}
      <DialogError error={error} />
    </DialogShell>
  );
}

function assetVersionId(asset: Asset): string {
  return (
    asset.currentVersionId ??
    asset.thumbnailVersionId ??
    asset.versions?.[0]?.id ??
    ''
  );
}

function assetName(asset: Asset): string {
  if (asset.group === 'portrait' && asset.description.trim()) {
    return asset.description.trim();
  }
  return asset.originalName?.trim() || asset.description.trim() || '未命名素材';
}

function assetGroupLabel(group: string): string {
  if (group === 'portrait') {
    return '定妆';
  }
  if (group === 'upload') {
    return '上传';
  }
  return group === 'keyframe' ? '关键帧' : '图片';
}

function AssetTile({
  asset,
  selected,
  onSelect,
}: {
  asset: Asset;
  selected: boolean;
  onSelect: () => void;
}) {
  const preview = toApiAssetUrl(asset.thumbnailUrl);
  const name = assetName(asset);
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={`选择素材 ${name}`}
      onClick={onSelect}
      className={`overflow-hidden rounded-md border text-left transition-colors ${
        selected
          ? 'border-accent bg-accent-soft'
          : 'border-line bg-surface hover:border-faint'
      }`}
    >
      <span className="relative block aspect-[4/3] overflow-hidden bg-subtle">
        {preview ? (
          <img
            src={preview}
            alt=""
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <span className="flex h-full w-full items-center justify-center text-faint">
            <Icon name="assets" className="h-6 w-6" />
          </span>
        )}
        <span className="absolute left-1.5 top-1.5 rounded bg-surface/90 px-1.5 py-0.5 text-[9px] text-muted">
          {assetGroupLabel(asset.group)}
        </span>
        {selected && (
          <span className="absolute right-1.5 top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-accent text-white">
            <Icon name="check" className="h-3 w-3" />
          </span>
        )}
      </span>
      <span className="block p-2">
        <span className="block truncate text-[11px] font-medium text-ink">
          {name}
        </span>
        <span className="mt-0.5 block text-[10px] text-faint">
          {asset.versionCount} 个版本
        </span>
      </span>
    </button>
  );
}

interface AssetPickerDialogProps {
  subshotNumber: number;
  assets: Asset[];
  loading: boolean;
  assetsError: boolean;
  pending: boolean;
  error: StoryboardErrorView | null;
  onRetryAssets: () => void;
  onClose: () => void;
  onConfirm: (asset: Asset, mode: KeyframeDropMode) => void;
}

export function AssetPickerDialog({
  subshotNumber,
  assets,
  loading,
  assetsError,
  pending,
  error,
  onRetryAssets,
  onClose,
  onConfirm,
}: AssetPickerDialogProps) {
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState('');
  const [mode, setMode] = useState<KeyframeDropMode>('replace');
  const images = assets.filter(
    (asset) => asset.kind === AssetKind.image && assetVersionId(asset),
  );
  const needle = search.trim().toLowerCase();
  const filtered = needle
    ? images.filter((asset) =>
        `${assetName(asset)} ${asset.description} ${(asset.tags ?? []).join(' ')}`
          .toLowerCase()
          .includes(needle),
      )
    : images;
  const selected = images.find((asset) => asset.id === selectedId) ?? null;

  return (
    <DialogShell
      titleId="asset-picker-title"
      title="从素材库选择关键帧"
      pending={pending}
      onClose={onClose}
      widthClass="max-w-2xl"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="button"
            disabled={pending || !selected}
            onClick={() => {
              if (selected) {
                onConfirm(selected, mode);
              }
            }}
            className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {pending
              ? '正在挂载'
              : mode === 'replace'
                ? '设为首帧'
                : '追加为参考帧'}
          </button>
        </>
      }
    >
      <p className="text-xs leading-5 text-muted">
        选择子分镜 {subshotNumber} 要使用的一张图片。设为
        首帧后会替换原来的首帧；追加参考帧不会改变当前首帧。
      </p>

      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="搜索关键帧素材"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="搜索名称、描述或标签"
          className="h-8 min-w-[200px] flex-1 rounded border border-line bg-surface px-2.5 text-xs placeholder:text-faint focus:border-accent"
        />
        <div
          className="flex items-center rounded border border-line bg-surface p-0.5"
          aria-label="关键帧挂载方式"
        >
          {(
            [
              ['replace', '替换首帧'],
              ['append', '追加参考帧'],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => setMode(value)}
              className={`h-7 rounded px-2 text-[11px] ${
                mode === value
                  ? 'bg-accent-soft font-medium text-accent'
                  : 'text-muted hover:bg-subtle hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {loading && (
        <p role="status" className="py-8 text-center text-xs text-faint">
          正在读取素材库
        </p>
      )}
      {assetsError && (
        <div
          role="alert"
          className="flex items-center justify-between rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs text-danger"
        >
          <span>素材库读取失败</span>
          <button
            type="button"
            onClick={onRetryAssets}
            className="rounded border border-current/30 px-2 py-0.5"
          >
            重新读取
          </button>
        </div>
      )}
      {!loading && !assetsError && filtered.length === 0 && (
        <div className="rounded border border-dashed border-line px-4 py-10 text-center text-xs text-faint">
          {images.length === 0 ? '项目里还没有图片素材' : '没有匹配的图片素材'}
        </div>
      )}
      {!loading && !assetsError && filtered.length > 0 && (
        <div className="grid max-h-[360px] grid-cols-2 gap-3 overflow-y-auto pr-1 sm:grid-cols-3">
          {filtered.map((asset) => (
            <AssetTile
              key={asset.id}
              asset={asset}
              selected={asset.id === selectedId}
              onSelect={() => setSelectedId(asset.id)}
            />
          ))}
        </div>
      )}
      <DialogError error={error} />
    </DialogShell>
  );
}

interface KeyframeGenerateDialogProps {
  subshot: StoryboardSubshot;
  assets: Asset[];
  loading: boolean;
  assetsError: boolean;
  pending: boolean;
  error: StoryboardErrorView | null;
  onRetryAssets: () => void;
  onClose: () => void;
  onConfirm: (input: KeyframeGenerateInput) => void;
}

export function KeyframeGenerateDialog({
  subshot,
  assets,
  loading,
  assetsError,
  pending,
  error,
  onRetryAssets,
  onClose,
  onConfirm,
}: KeyframeGenerateDialogProps) {
  const [prompt, setPrompt] = useState(
    subshot.imagePrompt || subshot.description || '',
  );
  const [mode, setMode] = useState<'text' | 'reference'>('text');
  const [group, setGroup] = useState<'portrait' | 'all'>('portrait');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [isFirst, setIsFirst] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);
  const images = assets.filter(
    (asset) => asset.kind === AssetKind.image && assetVersionId(asset),
  );
  const referenceAssets = images.filter(
    (asset) => group === 'all' || asset.group === 'portrait',
  );

  function toggleAsset(assetId: string): void {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(assetId)) {
        next.delete(assetId);
      } else {
        next.add(assetId);
      }
      return next;
    });
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed) {
      setFormError('请填写关键帧生图提示词。');
      return;
    }
    const references =
      mode === 'reference'
        ? images.flatMap((asset) => {
            if (!selectedIds.has(asset.id)) {
              return [];
            }
            const versionId = assetVersionId(asset);
            return versionId
              ? [
                  {
                    assetId: asset.id,
                    assetVersionId: versionId,
                    role: (asset.group === 'portrait'
                      ? 'character'
                      : 'style') as 'character' | 'style',
                    name: assetName(asset),
                  },
                ]
              : [];
          })
        : [];
    if (mode === 'reference' && references.length === 0) {
      setFormError('参考图生图至少选择一张素材库图片。');
      return;
    }
    setFormError(null);
    onConfirm({ prompt: trimmed, references, isFirst });
  }

  const selectedAssets = images.filter((asset) => selectedIds.has(asset.id));

  return (
    <DialogShell
      titleId="generate-keyframe-title"
      title={`生成关键帧 · 子分镜 ${subshot.number}`}
      pending={pending}
      onClose={onClose}
      widthClass="max-w-2xl"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="submit"
            form="generate-keyframe-form"
            disabled={pending}
            className="h-8 rounded bg-accent px-3 text-xs font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {pending ? '正在提交' : '开始生成'}
          </button>
        </>
      }
    >
      <form
        id="generate-keyframe-form"
        onSubmit={handleSubmit}
        className="space-y-4"
        noValidate
      >
        <div>
          <label
            htmlFor="keyframe-prompt"
            className="block text-xs font-medium text-ink"
          >
            生图提示词
          </label>
          <textarea
            id="keyframe-prompt"
            aria-label="关键帧生图提示词"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            disabled={pending}
            rows={4}
            placeholder="描述画面、人物动作、景别与光影"
            className="mt-1.5 w-full resize-y rounded border border-line bg-surface px-2.5 py-2 text-xs leading-5 placeholder:text-faint focus:border-accent disabled:bg-subtle"
          />
        </div>

        <div>
          <p className="mb-1.5 text-xs font-medium text-ink">生成模式</p>
          <div
            className="inline-flex rounded border border-line bg-surface p-0.5"
            aria-label="生图模式"
          >
            {(
              [
                ['text', '文生图'],
                ['reference', '参考图生图'],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={mode === value}
                onClick={() => {
                  setMode(value);
                  setFormError(null);
                }}
                className={`h-7 rounded px-3 text-[11px] ${
                  mode === value
                    ? 'bg-accent-soft font-medium text-accent'
                    : 'text-muted hover:bg-subtle hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="mt-1.5 text-[11px] leading-4 text-faint">
            {mode === 'text'
              ? '仅使用提示词生成一张新的关键帧。'
              : '从项目素材库选择定妆图或关键帧作为参考，再结合提示词生成。'}
          </p>
        </div>

        {mode === 'reference' && (
          <div className="space-y-2 rounded border border-line bg-canvas/60 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-ink">参考图</p>
              <div
                className="flex items-center rounded border border-line bg-surface p-0.5"
                aria-label="参考图分组"
              >
                {(
                  [
                    ['portrait', '角色定妆'],
                    ['all', '全部图片'],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={group === value}
                    onClick={() => setGroup(value)}
                    className={`h-6 rounded px-2 text-[10px] ${
                      group === value
                        ? 'bg-accent-soft font-medium text-accent'
                        : 'text-muted hover:bg-subtle hover:text-ink'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {selectedAssets.length > 0 && (
              <div className="flex flex-wrap gap-1" aria-label="已选参考图">
                {selectedAssets.map((asset) => (
                  <button
                    key={asset.id}
                    type="button"
                    onClick={() => toggleAsset(asset.id)}
                    className="inline-flex max-w-full items-center gap-1 rounded bg-accent-soft px-1.5 py-0.5 text-[10px] text-accent"
                    aria-label={`移除参考图 ${assetName(asset)}`}
                  >
                    <span className="max-w-[180px] truncate">
                      {assetName(asset)}
                    </span>
                    <Icon name="close" className="h-2.5 w-2.5" />
                  </button>
                ))}
              </div>
            )}

            {loading && (
              <p role="status" className="py-6 text-center text-xs text-faint">
                正在读取素材库
              </p>
            )}
            {assetsError && (
              <div className="flex items-center justify-between text-xs text-danger">
                <span>素材库读取失败</span>
                <button
                  type="button"
                  onClick={onRetryAssets}
                  className="rounded border border-current/30 px-2 py-0.5"
                >
                  重新读取
                </button>
              </div>
            )}
            {!loading && !assetsError && referenceAssets.length === 0 && (
              <p className="py-6 text-center text-xs text-faint">
                {group === 'portrait'
                  ? '项目里还没有角色定妆图，可切换到“全部图片”。'
                  : '项目里还没有可用的图片素材。'}
              </p>
            )}
            {!loading && !assetsError && referenceAssets.length > 0 && (
              <div className="grid max-h-[250px] grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-4">
                {referenceAssets.map((asset) => (
                  <AssetTile
                    key={asset.id}
                    asset={asset}
                    selected={selectedIds.has(asset.id)}
                    onSelect={() => toggleAsset(asset.id)}
                  />
                ))}
              </div>
            )}
          </div>
        )}

        <label className="flex cursor-pointer items-center gap-2 text-xs text-muted">
          <input
            type="checkbox"
            checked={isFirst}
            onChange={(event) => setIsFirst(event.target.checked)}
            disabled={pending}
          />
          生成后设为首帧
        </label>

        {(formError || error) && (
          <div>
            {formError && (
              <p role="alert" className="text-xs text-danger">
                {formError}
              </p>
            )}
            <DialogError error={formError ? null : error} />
          </div>
        )}
      </form>
    </DialogShell>
  );
}
