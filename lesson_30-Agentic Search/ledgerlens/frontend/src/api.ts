import type { AskResult, MultiDocResult } from "./types";

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = (data as { detail?: string } | null)?.detail;
    throw new Error(detail || `请求失败（HTTP ${res.status}）`);
  }
  return data as T;
}

export function askMulti(question: string, maxSteps = 8): Promise<MultiDocResult> {
  return post<MultiDocResult>("/ask-multi", { question, max_steps: maxSteps });
}

export function askSingle(
  question: string,
  docId: string,
  maxSteps = 8,
): Promise<AskResult> {
  return post<AskResult>("/ask", { question, doc_id: docId, max_steps: maxSteps });
}

export interface HealthInfo {
  status: string;
  documents: number;
}

export async function fetchHealth(): Promise<HealthInfo | null> {
  try {
    const res = await fetch("/health");
    if (!res.ok) return null;
    return (await res.json()) as HealthInfo;
  } catch {
    return null;
  }
}
