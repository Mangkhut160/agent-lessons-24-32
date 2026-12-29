import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { ApiError } from '@/shared/api/client';
import { AspectRatio } from '@/shared/contracts';
import { Icon } from '@/shared/components/Icon';
import { useCreateProject } from '@/features/project/queries';

const STYLE_PRESETS = ['写实', '三渲二', '国漫', '古装'] as const;

function parseAspectRatio(value: string): AspectRatio | '' {
  if (value === AspectRatio.Value9_16 || value === AspectRatio.Value16_9) {
    return value;
  }
  return '';
}

function createErrorMessage(error: Error): string {
  if (error instanceof ApiError) {
    if (error.status === 422) {
      return '提交内容未通过校验，请检查项目名称、题材与风格后重试。';
    }
    if (error.status >= 500) {
      return `${error.message}，请检查后端服务后重试。`;
    }
  }
  return error.message || '项目创建未完成，请检查网络与后端服务后重试。';
}

interface CreateProjectDialogProps {
  onClose: () => void;
}

export function CreateProjectDialog({ onClose }: CreateProjectDialogProps) {
  const navigate = useNavigate();
  const createProject = useCreateProject();
  const nameRef = useRef<HTMLInputElement>(null);

  const [name, setName] = useState('');
  const [genre, setGenre] = useState('');
  const [aspectRatio, setAspectRatio] = useState<AspectRatio | ''>('');
  const [stylePreset, setStylePreset] = useState('');
  const [nameError, setNameError] = useState<string | null>(null);

  const isPending = createProject.isPending;
  const submitError = createProject.error;

  useEffect(() => {
    nameRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing && !isPending) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isPending, onClose]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();

    if (!trimmedName) {
      setNameError('请输入项目名称');
      nameRef.current?.focus();
      return;
    }
    if (trimmedName.length > 200) {
      setNameError('项目名称不能超过 200 个字符');
      nameRef.current?.focus();
      return;
    }

    setNameError(null);
    try {
      const project = await createProject.mutateAsync({
        name: trimmedName,
        genre: genre.trim() || null,
        aspectRatio: aspectRatio || null,
        stylePreset: stylePreset || null,
        // 新建时不录入正文，剧本工作台再导入；该字段在契约中必填。
        originalText: '',
      });
      navigate(`/p/${encodeURIComponent(project.id)}/script`);
    } catch {
      // 错误由 mutation 状态保存并在表单下方展示，保留用户已填写内容。
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isPending) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-project-title"
        className="w-full max-w-lg overflow-hidden rounded-lg border border-line bg-surface shadow-xl"
      >
        <div className="flex h-14 items-center justify-between border-b border-line px-6">
          <h2 id="create-project-title" className="text-base font-semibold">
            新建项目
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={isPending}
            aria-label="关闭新建项目对话框"
            className="rounded p-1.5 text-faint hover:bg-subtle hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate>
          <div className="space-y-5 px-6 py-6">
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label htmlFor="project-name" className="text-[13px] font-medium">
                  项目名称
                </label>
                <span className="text-[11px] text-faint">必填</span>
              </div>
              <input
                ref={nameRef}
                id="project-name"
                name="name"
                type="text"
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  if (nameError) {
                    setNameError(null);
                  }
                }}
                maxLength={200}
                disabled={isPending}
                aria-invalid={Boolean(nameError)}
                aria-describedby={nameError ? 'project-name-error' : undefined}
                placeholder="输入项目名称"
                className="h-9 w-full rounded border border-line bg-surface px-3 text-sm placeholder:text-faint focus:border-accent disabled:bg-subtle"
              />
              {nameError && (
                <p id="project-name-error" className="mt-1.5 text-xs text-danger">
                  {nameError}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="project-genre" className="mb-1.5 block text-[13px] font-medium">
                题材
              </label>
              <input
                id="project-genre"
                name="genre"
                type="text"
                value={genre}
                onChange={(event) => setGenre(event.target.value)}
                maxLength={100}
                disabled={isPending}
                placeholder="填写题材，如都市、悬疑"
                className="h-9 w-full rounded border border-line bg-surface px-3 text-sm placeholder:text-faint focus:border-accent disabled:bg-subtle"
              />
            </div>

            <div>
              <label htmlFor="project-aspect-ratio" className="mb-1.5 block text-[13px] font-medium">
                画幅
              </label>
              <select
                id="project-aspect-ratio"
                name="aspectRatio"
                value={aspectRatio}
                onChange={(event) => setAspectRatio(parseAspectRatio(event.target.value))}
                disabled={isPending}
                className="h-9 w-full rounded border border-line bg-surface px-2.5 text-sm disabled:bg-subtle"
              >
                <option value="">暂不设置</option>
                <option value={AspectRatio.Value9_16}>9:16（竖屏）</option>
                <option value={AspectRatio.Value16_9}>16:9（横屏）</option>
              </select>
            </div>

            <fieldset>
              <legend className="mb-2 text-[13px] font-medium">视觉风格预设</legend>
              <div className="flex flex-wrap gap-2">
                {STYLE_PRESETS.map((preset) => {
                  const selected = stylePreset === preset;
                  return (
                    <button
                      key={preset}
                      type="button"
                      aria-pressed={selected}
                      disabled={isPending}
                      onClick={() => setStylePreset(selected ? '' : preset)}
                      className={`rounded border px-3 py-1.5 text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                        selected
                          ? 'border-accent bg-accent-soft font-medium text-accent'
                          : 'border-line bg-surface text-muted hover:border-faint hover:text-ink'
                      }`}
                    >
                      {preset}
                    </button>
                  );
                })}
              </div>
              <p className="mt-2 text-[11px] text-faint">
                预设将作为后续脚本级默认视觉设定。
              </p>
            </fieldset>

            {submitError && (
              <div
                role="alert"
                className="rounded border border-danger/25 bg-danger/5 px-3 py-2.5 text-xs leading-5 text-danger"
              >
                {createErrorMessage(submitError)}
              </div>
            )}
          </div>

          <div className="flex justify-end gap-2 border-t border-line bg-canvas/60 px-6 py-4">
            <button
              type="button"
              onClick={onClose}
              disabled={isPending}
              className="h-9 rounded border border-line bg-surface px-4 text-sm text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={isPending}
              className="h-9 rounded bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isPending ? '正在创建' : '创建项目'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
