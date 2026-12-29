import { useRef, useState } from 'react';
import type { ChangeEvent, RefObject } from 'react';

import { getErrorMessage } from './api';
import { MAX_SOURCE_LENGTH, readSourceTextFile } from './sourceText';

interface SourceInputPanelProps {
  textareaRef: RefObject<HTMLTextAreaElement>;
  draft: string;
  dirty: boolean;
  saving: boolean;
  generating: boolean;
  hasScenes: boolean;
  replaceExisting: boolean;
  error: string | null;
  notice: string | null;
  onDraftChange: (value: string) => void;
  onReplaceExistingChange: (checked: boolean) => void;
  onSave: () => void;
  onGenerate: () => void;
  generateEstimate?: number;
}

export function SourceInputPanel({
  textareaRef,
  draft,
  dirty,
  saving,
  generating,
  hasScenes,
  replaceExisting,
  error,
  notice,
  onDraftChange,
  onReplaceExistingChange,
  onSave,
  onGenerate,
  generateEstimate,
}: SourceInputPanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [fileReading, setFileReading] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const isTooLong = draft.length > MAX_SOURCE_LENGTH;

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    setFileError(null);
    setFileReading(true);
    try {
      const text = await readSourceTextFile(file);
      onDraftChange(text);
    } catch (readError) {
      setFileError(
        getErrorMessage(readError, '文件读取失败，请改用粘贴正文后重试。'),
      );
    } finally {
      setFileReading(false);
      event.target.value = '';
    }
  }

  const cannotSubmit =
    !draft.trim() || isTooLong || saving || generating || fileReading;
  const generateLabel = generating
    ? '正在提交'
    : dirty
      ? '保存并生成场次'
      : hasScenes && !replaceExisting
        ? '追加生成场次'
        : '生成场次';

  return (
    <section
      aria-labelledby="source-input-title"
      className="border-b border-line bg-surface px-6 py-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2
            id="source-input-title"
            className="text-[15px] font-semibold text-ink"
          >
            原始素材
          </h2>
        </div>
        <span
          className={`text-xs tabular-nums ${
            isTooLong ? 'font-medium text-danger' : 'text-faint'
          }`}
        >
          {draft.length.toLocaleString('zh-CN')} /{' '}
          {MAX_SOURCE_LENGTH.toLocaleString('zh-CN')} 字
        </span>
      </div>

      <div className="mt-3">
        <label htmlFor="source-textarea" className="sr-only">
          小说原文或梗概
        </label>
        <textarea
          ref={textareaRef}
          id="source-textarea"
          aria-label="小说原文或梗概"
          value={draft}
          onChange={(event) => onDraftChange(event.target.value)}
          disabled={saving || generating}
          rows={6}
          placeholder="输入小说正文或梗概"
          className="block min-h-[144px] w-full resize-y rounded border border-line bg-canvas/45 px-3 py-2.5 text-[13px] leading-6 text-ink placeholder:text-faint focus:border-accent disabled:bg-subtle disabled:text-muted"
        />
      </div>

      {isTooLong && (
        <p role="alert" className="mt-2 text-xs leading-5 text-danger">
          单次输入上限为 30,000 字，请按章节拆分后分别导入。
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            aria-label="选择文本文件"
            accept=".txt,.md,.markdown,.docx,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={handleFileChange}
            disabled={saving || generating || fileReading}
            className="sr-only"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={saving || generating || fileReading}
            className="h-8 rounded border border-line bg-surface px-3 text-[12px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            {fileReading ? '正在读取文件' : '上传文本文件'}
          </button>
          <button
            type="button"
            onClick={onSave}
            disabled={!dirty || isTooLong || saving || generating}
            className="h-8 rounded border border-line bg-surface px-3 text-[12px] text-muted hover:border-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            {saving ? '正在保存' : '保存原文'}
          </button>
          {hasScenes && (
            <label className="ml-1 flex items-center gap-1.5 text-xs text-muted">
              <input
                type="checkbox"
                checked={replaceExisting}
                onChange={(event) =>
                  onReplaceExistingChange(event.target.checked)
                }
                disabled={saving || generating}
                className="h-3.5 w-3.5 rounded border-line text-accent"
              />
              替换现有场次
            </label>
          )}
        </div>

        <div className="flex items-center gap-2">
          {generateEstimate !== undefined && (
            <span className="text-[11px] text-faint">
              预估 {generateEstimate} 积分
            </span>
          )}
          <button
            type="button"
            onClick={onGenerate}
            disabled={cannotSubmit}
            className="h-8 rounded bg-accent px-4 text-[13px] font-medium text-white hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {generateLabel}
          </button>
        </div>
      </div>

      {fileError && (
        <div
          role="alert"
          className="mt-3 rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs leading-5 text-danger"
        >
          {fileError}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mt-3 rounded border border-danger/25 bg-danger/5 px-3 py-2 text-xs leading-5 text-danger"
        >
          {error}
        </div>
      )}

      {notice && !error && (
        <p role="status" className="mt-3 text-xs text-success">
          {notice}
        </p>
      )}
    </section>
  );
}
