import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import type { ReactNode } from 'react';

interface ConfirmDialogProps {
  title: string;
  description: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  pending?: boolean;
  danger?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  cancelLabel = '取消',
  pending = false,
  danger = false,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    confirmRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing && !pending) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose, pending]);

  return createPortal(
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
        aria-labelledby="script-confirm-dialog-title"
        className="w-full max-w-md overflow-hidden rounded-lg border border-line bg-surface shadow-xl"
      >
        <div className="px-5 pb-4 pt-5">
          <h2
            id="script-confirm-dialog-title"
            className="text-[15px] font-semibold text-ink"
          >
            {title}
          </h2>
          <div className="mt-2 text-[13px] leading-6 text-muted">
            {description}
          </div>
        </div>
        <div className="flex justify-end gap-2 border-t border-line bg-canvas/60 px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="h-8 rounded border border-line bg-surface px-3.5 text-[13px] text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            ref={confirmRef}
            type="button"
            onClick={onConfirm}
            disabled={pending}
            className={`h-8 rounded px-3.5 text-[13px] font-medium text-white disabled:cursor-not-allowed disabled:opacity-60 ${
              danger
                ? 'bg-danger hover:bg-danger/90'
                : 'bg-accent hover:bg-accent/90'
            }`}
          >
            {pending ? '正在处理' : confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
