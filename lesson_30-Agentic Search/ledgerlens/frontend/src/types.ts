export interface Citation {
  doc_id?: string | null;
  page: number;
  section_id?: string | null;
  section_title?: string | null;
  quote: string;
  verified: boolean;
}

export interface TraceStep {
  step: number;
  action: string;
  args: Record<string, unknown>;
  reason: string;
  summary: string;
  pages: number[];
  latency_ms: number;
}

export interface DocResearch {
  doc_id: string;
  sub_question: string;
  answer: string;
  citations: Citation[];
  status: string;
  steps: number;
  trace: TraceStep[];
}

export interface MultiDocResult {
  question: string;
  plan: {
    tasks: { doc_id: string; sub_question: string; reason: string }[];
    strategy: string;
  };
  documents: DocResearch[];
  answer: string;
  citations: Citation[];
  trace: TraceStep[];
  status: "answered" | "insufficient" | "error";
  steps: number;
}

export interface AskResult {
  question: string;
  doc_id: string;
  answer: string;
  citations: Citation[];
  trace: TraceStep[];
  status: "answered" | "insufficient" | "max_steps" | "error";
  steps: number;
}

export type RunStatus = "answered" | "insufficient" | "max_steps" | "error";

/** 把单文档和多文档结果收敛成界面使用的一种形状。 */
export interface RunView {
  kind: "multi" | "single";
  status: RunStatus;
  steps: number;
  answer: string;
  citations: Citation[];
  trace: TraceStep[];
  documents: DocResearch[];
  plan?: { tasks: { doc_id: string; sub_question: string; reason: string }[]; strategy: string };
  question: string;
  elapsedMs: number;
}
