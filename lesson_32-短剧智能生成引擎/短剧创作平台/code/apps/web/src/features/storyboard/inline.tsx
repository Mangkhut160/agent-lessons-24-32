import { useEffect, useRef, useState } from 'react';

import { formatNumber, getConflictCurrent, isRevisionConflict } from './logic';

import type { ChangeEvent } from 'react';
import type {
  SaveStatus,
  ScriptPatchRequest,
  StoryboardScript,
  StoryboardSubshot,
  SubshotEditFields,
  SubshotPatchRequest,
} from './types';

export const INLINE_SAVE_DEBOUNCE_MS = 600;

export type FlushResult<T> =
  | { ok: true; value: T }
  | { ok: false };

interface ConflictState {
  message: string;
  revision: number;
}

interface UseScriptContentEditorOptions {
  script: StoryboardScript;
  disabled?: boolean;
  delayMs?: number;
  save: (payload: ScriptPatchRequest) => Promise<StoryboardScript>;
}

export interface ScriptContentEditor {
  value: string;
  status: SaveStatus;
  message: string | null;
  conflict: ConflictState | null;
  hasDraft: boolean;
  setValue: (value: string) => void;
  flushNow: () => Promise<FlushResult<StoryboardScript>>;
  overwriteLatest: () => void;
  discardDraft: () => void;
  retrySave: () => void;
}

export function useScriptContentEditor({
  script,
  disabled = false,
  delayMs = INLINE_SAVE_DEBOUNCE_MS,
  save,
}: UseScriptContentEditorOptions): ScriptContentEditor {
  const [draft, setDraft] = useState<string | null>(null);
  const [status, setStatus] = useState<SaveStatus>('idle');
  const [message, setMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState<ConflictState | null>(null);

  const latestScriptRef = useRef(script);
  const revisionRef = useRef(script.revision);
  const draftRef = useRef<string | null>(null);
  const versionRef = useRef(0);
  const conflictRef = useRef<ConflictState | null>(null);
  const timerRef = useRef<number | null>(null);
  const savedTimerRef = useRef<number | null>(null);
  const savingRef = useRef(false);
  const activeSaveRef = useRef<Promise<boolean> | null>(null);
  const mountedRef = useRef(true);
  const disabledRef = useRef(disabled);
  const delayRef = useRef(delayMs);
  const saveRef = useRef(save);

  latestScriptRef.current = script;
  disabledRef.current = disabled;
  delayRef.current = delayMs;
  saveRef.current = save;

  useEffect(() => {
    if (!savingRef.current) {
      revisionRef.current = script.revision;
    }
  }, [script.revision]);

  function clearTimer(): void {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }

  function clearSavedTimer(): void {
    if (savedTimerRef.current !== null) {
      window.clearTimeout(savedTimerRef.current);
      savedTimerRef.current = null;
    }
  }

  function setConflictState(next: ConflictState | null): void {
    conflictRef.current = next;
    setConflict(next);
  }

  const scheduleRef = useRef<() => void>(() => undefined);
  scheduleRef.current = () => {
    clearTimer();
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      void flushRef.current(false);
    }, delayRef.current);
  };

  const flushRef = useRef<(force?: boolean) => Promise<boolean>>(
    async () => false,
  );
  flushRef.current = async (force = false) => {
    if (activeSaveRef.current) {
      await activeSaveRef.current;
    }

    const currentDraft = draftRef.current;
    if (currentDraft === null) {
      return true;
    }
    if (disabledRef.current) {
      return false;
    }
    if (conflictRef.current && !force) {
      return false;
    }
    if (currentDraft === latestScriptRef.current.content && !conflictRef.current) {
      draftRef.current = null;
      if (mountedRef.current) {
        setDraft(null);
        setStatus('idle');
        setMessage(null);
      }
      return true;
    }

    clearTimer();
    clearSavedTimer();
    const snapshot = currentDraft;
    const snapshotVersion = versionRef.current;
    savingRef.current = true;
    if (conflictRef.current) {
      setConflictState(null);
    }
    if (mountedRef.current) {
      setStatus('saving');
      setMessage(null);
    }

    const run = (async (): Promise<boolean> => {
      try {
        const updated = await saveRef.current({
          revision: revisionRef.current,
          content: snapshot,
        });
        latestScriptRef.current = updated;
        revisionRef.current = updated.revision;
        if (versionRef.current === snapshotVersion) {
          draftRef.current = null;
          if (mountedRef.current) {
            setDraft(null);
            setStatus('saved');
            setMessage(null);
            savedTimerRef.current = window.setTimeout(() => {
              savedTimerRef.current = null;
              if (
                mountedRef.current &&
                draftRef.current === null &&
                versionRef.current === snapshotVersion
              ) {
                setStatus('idle');
              }
            }, 1_200);
          }
          return true;
        }
        if (mountedRef.current) {
          setStatus('dirty');
        }
        scheduleRef.current();
        return true;
      } catch (error) {
        if (isRevisionConflict(error)) {
          const current = getConflictCurrent<StoryboardScript>(error);
          if (current) {
            latestScriptRef.current = current;
            revisionRef.current = current.revision;
          }
          const nextConflict = {
            message: error.message,
            revision: current?.revision ?? revisionRef.current,
          };
          if (mountedRef.current) {
            setConflictState(nextConflict);
            setStatus('conflict');
            setMessage(error.message);
          }
          return false;
        }
        if (mountedRef.current) {
          setStatus('error');
          setMessage(
            error instanceof Error && error.message
              ? error.message
              : '保存失败，请重试',
          );
        }
        return false;
      } finally {
        savingRef.current = false;
        activeSaveRef.current = null;
      }
    })();
    activeSaveRef.current = run;
    return run;
  };

  function setValue(next: string): void {
    if (disabledRef.current) {
      return;
    }
    clearSavedTimer();
    versionRef.current += 1;

    if (!conflictRef.current && next === latestScriptRef.current.content) {
      clearTimer();
      draftRef.current = null;
      setDraft(null);
      setStatus('idle');
      setMessage(null);
      return;
    }

    draftRef.current = next;
    setDraft(next);
    if (conflictRef.current) {
      // 409 后不允许自动重试覆盖，只保留草稿，等待用户显式选择。
      return;
    }
    setStatus('dirty');
    setMessage(null);
    scheduleRef.current();
  }

  async function flushNow(): Promise<FlushResult<StoryboardScript>> {
    if (activeSaveRef.current) {
      await activeSaveRef.current;
    }
    if (draftRef.current === null) {
      return { ok: true, value: latestScriptRef.current };
    }
    if (conflictRef.current) {
      return { ok: false };
    }
    const ok = await flushRef.current(true);
    return ok
      ? { ok: true, value: latestScriptRef.current }
      : { ok: false };
  }

  function overwriteLatest(): void {
    if (disabledRef.current || draftRef.current === null) {
      return;
    }
    setConflictState(null);
    setStatus('dirty');
    setMessage(null);
    void flushRef.current(true);
  }

  function discardDraft(): void {
    clearTimer();
    clearSavedTimer();
    draftRef.current = null;
    revisionRef.current = latestScriptRef.current.revision;
    setDraft(null);
    setConflictState(null);
    setStatus('idle');
    setMessage(null);
  }

  function retrySave(): void {
    if (disabledRef.current || draftRef.current === null) {
      return;
    }
    void flushRef.current(true);
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimer();
      clearSavedTimer();
      const pending = draftRef.current;
      if (
        pending !== null &&
        pending !== latestScriptRef.current.content &&
        !disabledRef.current &&
        !conflictRef.current
      ) {
        void saveRef.current({
          revision: revisionRef.current,
          content: pending,
        }).catch(() => undefined);
      }
    };
  }, []);

  return {
    value: draft ?? script.content,
    status,
    message,
    conflict,
    hasDraft: draft !== null,
    setValue,
    flushNow,
    overwriteLatest,
    discardDraft,
    retrySave,
  };
}

interface UseSubshotEditorOptions {
  subshot: StoryboardSubshot;
  disabled?: boolean;
  delayMs?: number;
  save: (payload: SubshotPatchRequest) => Promise<StoryboardSubshot>;
  onDraftChange?: (draft: Partial<SubshotEditFields> | null) => void;
}

export interface SubshotEditor {
  display: StoryboardSubshot;
  status: SaveStatus;
  message: string | null;
  conflict: ConflictState | null;
  hasDraft: boolean;
  setField: <K extends keyof SubshotEditFields>(
    field: K,
    value: SubshotEditFields[K] | undefined,
  ) => void;
  flushNow: () => Promise<FlushResult<StoryboardSubshot>>;
  overwriteLatest: () => void;
  discardDraft: () => void;
  retrySave: () => void;
}

export function useSubshotEditor({
  subshot,
  disabled = false,
  delayMs = INLINE_SAVE_DEBOUNCE_MS,
  save,
  onDraftChange,
}: UseSubshotEditorOptions): SubshotEditor {
  const [draft, setDraft] = useState<Partial<SubshotEditFields> | null>(null);
  const [status, setStatus] = useState<SaveStatus>('idle');
  const [message, setMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState<ConflictState | null>(null);

  const latestSubshotRef = useRef(subshot);
  const revisionRef = useRef(subshot.revision);
  const draftRef = useRef<Partial<SubshotEditFields> | null>(null);
  const versionRef = useRef(0);
  const conflictRef = useRef<ConflictState | null>(null);
  const timerRef = useRef<number | null>(null);
  const savedTimerRef = useRef<number | null>(null);
  const savingRef = useRef(false);
  const activeSaveRef = useRef<Promise<boolean> | null>(null);
  const mountedRef = useRef(true);
  const disabledRef = useRef(disabled);
  const delayRef = useRef(delayMs);
  const saveRef = useRef(save);
  const draftChangeRef = useRef(onDraftChange);

  latestSubshotRef.current = subshot;
  disabledRef.current = disabled;
  delayRef.current = delayMs;
  saveRef.current = save;
  draftChangeRef.current = onDraftChange;

  useEffect(() => {
    if (!savingRef.current) {
      revisionRef.current = subshot.revision;
    }
  }, [subshot.revision]);

  function clearTimer(): void {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }

  function clearSavedTimer(): void {
    if (savedTimerRef.current !== null) {
      window.clearTimeout(savedTimerRef.current);
      savedTimerRef.current = null;
    }
  }

  function setConflictState(next: ConflictState | null): void {
    conflictRef.current = next;
    setConflict(next);
  }

  function publishDraft(next: Partial<SubshotEditFields> | null): void {
    draftChangeRef.current?.(next);
  }

  const scheduleRef = useRef<() => void>(() => undefined);
  scheduleRef.current = () => {
    clearTimer();
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      void flushRef.current(false);
    }, delayRef.current);
  };

  const flushRef = useRef<(force?: boolean) => Promise<boolean>>(
    async () => false,
  );
  flushRef.current = async (force = false) => {
    if (activeSaveRef.current) {
      await activeSaveRef.current;
    }

    const currentDraft = draftRef.current;
    if (!currentDraft || Object.keys(currentDraft).length === 0) {
      return true;
    }
    if (disabledRef.current) {
      return false;
    }
    if (conflictRef.current && !force) {
      return false;
    }

    clearTimer();
    clearSavedTimer();
    const snapshot = { ...currentDraft };
    const snapshotVersion = versionRef.current;
    savingRef.current = true;
    if (conflictRef.current) {
      setConflictState(null);
    }
    if (mountedRef.current) {
      setStatus('saving');
      setMessage(null);
    }

    const run = (async (): Promise<boolean> => {
      try {
        const updated = await saveRef.current({
          ...snapshot,
          revision: revisionRef.current,
        });
        latestSubshotRef.current = updated;
        revisionRef.current = updated.revision;
        if (versionRef.current === snapshotVersion) {
          draftRef.current = null;
          publishDraft(null);
          if (mountedRef.current) {
            setDraft(null);
            setStatus('saved');
            setMessage(null);
            savedTimerRef.current = window.setTimeout(() => {
              savedTimerRef.current = null;
              if (
                mountedRef.current &&
                draftRef.current === null &&
                versionRef.current === snapshotVersion
              ) {
                setStatus('idle');
              }
            }, 1_200);
          }
          return true;
        }
        publishDraft(draftRef.current);
        if (mountedRef.current) {
          setStatus('dirty');
        }
        scheduleRef.current();
        return true;
      } catch (error) {
        if (isRevisionConflict(error)) {
          const current = getConflictCurrent<StoryboardSubshot>(error);
          if (current) {
            latestSubshotRef.current = current;
            revisionRef.current = current.revision;
          }
          const nextConflict = {
            message: error.message,
            revision: current?.revision ?? revisionRef.current,
          };
          if (mountedRef.current) {
            setConflictState(nextConflict);
            setStatus('conflict');
            setMessage(error.message);
          }
          return false;
        }
        if (mountedRef.current) {
          setStatus('error');
          setMessage(
            error instanceof Error && error.message
              ? error.message
              : '保存失败，请重试',
          );
        }
        return false;
      } finally {
        savingRef.current = false;
        activeSaveRef.current = null;
      }
    })();
    activeSaveRef.current = run;
    return run;
  };

  function setField<K extends keyof SubshotEditFields>(
    field: K,
    value: SubshotEditFields[K] | undefined,
  ): void {
    if (disabledRef.current) {
      return;
    }
    clearSavedTimer();
    versionRef.current += 1;

    const nextDraft: Partial<SubshotEditFields> = {
      ...(draftRef.current ?? {}),
      [field]: value,
    };
    const serverRecord = latestSubshotRef.current as unknown as Record<
      string,
      unknown
    >;
    if (Object.is(value, serverRecord[field])) {
      delete nextDraft[field];
    }

    if (Object.keys(nextDraft).length === 0) {
      clearTimer();
      draftRef.current = null;
      setDraft(null);
      publishDraft(null);
      if (!conflictRef.current) {
        setStatus('idle');
        setMessage(null);
      }
      return;
    }

    draftRef.current = nextDraft;
    setDraft(nextDraft);
    publishDraft(nextDraft);
    if (conflictRef.current) {
      return;
    }
    setStatus('dirty');
    setMessage(null);
    scheduleRef.current();
  }

  async function flushNow(): Promise<FlushResult<StoryboardSubshot>> {
    if (activeSaveRef.current) {
      await activeSaveRef.current;
    }
    if (!draftRef.current) {
      return { ok: true, value: latestSubshotRef.current };
    }
    if (conflictRef.current) {
      return { ok: false };
    }
    const ok = await flushRef.current(true);
    return ok
      ? { ok: true, value: latestSubshotRef.current }
      : { ok: false };
  }

  function overwriteLatest(): void {
    if (disabledRef.current || !draftRef.current) {
      return;
    }
    setConflictState(null);
    setStatus('dirty');
    setMessage(null);
    void flushRef.current(true);
  }

  function discardDraft(): void {
    clearTimer();
    clearSavedTimer();
    draftRef.current = null;
    revisionRef.current = latestSubshotRef.current.revision;
    setDraft(null);
    publishDraft(null);
    setConflictState(null);
    setStatus('idle');
    setMessage(null);
  }

  function retrySave(): void {
    if (disabledRef.current || !draftRef.current) {
      return;
    }
    void flushRef.current(true);
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimer();
      clearSavedTimer();
      const pending = draftRef.current;
      if (
        pending &&
        Object.keys(pending).length > 0 &&
        !disabledRef.current &&
        !conflictRef.current
      ) {
        void saveRef.current({
          ...pending,
          revision: revisionRef.current,
        }).catch(() => undefined);
      }
    };
  }, []);

  const display = draft
    ? ({ ...subshot, ...draft } as StoryboardSubshot)
    : subshot;

  return {
    display,
    status,
    message,
    conflict,
    hasDraft: draft !== null,
    setField,
    flushNow,
    overwriteLatest,
    discardDraft,
    retrySave,
  };
}

interface NumberInputProps {
  value: number;
  label: string;
  onChange: (value: number) => void;
  onBlurCommit: () => void;
  disabled?: boolean;
  step?: string;
  min?: string;
  className?: string;
}

export function NumberInput({
  value,
  label,
  onChange,
  onBlurCommit,
  disabled = false,
  step = '0.1',
  min = '0',
  className = '',
}: NumberInputProps) {
  const [text, setText] = useState(formatNumber(value));
  const focusedRef = useRef(false);

  useEffect(() => {
    if (!focusedRef.current) {
      setText(formatNumber(value));
    }
  }, [value]);

  function handleChange(event: ChangeEvent<HTMLInputElement>): void {
    const raw = event.target.value;
    setText(raw);
    if (raw.trim() === '') {
      return;
    }
    const parsed = Number(raw);
    if (Number.isFinite(parsed)) {
      onChange(parsed);
    }
  }

  return (
    <input
      type="number"
      inputMode="decimal"
      aria-label={label}
      value={text}
      step={step}
      min={min}
      disabled={disabled}
      onFocus={() => {
        focusedRef.current = true;
      }}
      onChange={handleChange}
      onBlur={() => {
        focusedRef.current = false;
        const parsed = Number(text);
        if (text.trim() !== '' && Number.isFinite(parsed)) {
          onChange(parsed);
        } else {
          setText(formatNumber(value));
        }
        onBlurCommit();
      }}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          event.currentTarget.blur();
        }
      }}
      className={`h-7 w-full rounded border border-line bg-surface px-1.5 text-[11px] tabular-nums text-ink focus:border-accent disabled:cursor-not-allowed disabled:bg-subtle disabled:text-faint ${className}`}
    />
  );
}
