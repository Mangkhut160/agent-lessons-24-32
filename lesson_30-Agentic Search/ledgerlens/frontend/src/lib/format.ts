import { marked } from "marked";

export interface DocInfo {
  doc_id: string;
  label: string;
  short: string;
}

export const DOCS: DocInfo[] = [
  { doc_id: "catl_2023", label: "宁德时代 2023 年报", short: "宁德时代" },
  { doc_id: "byd_2023", label: "比亚迪 2023 年报", short: "比亚迪" },
  { doc_id: "eve_2023", label: "亿纬锂能 2023 年报", short: "亿纬锂能" },
];

const DOC_MAP = new Map(DOCS.map((doc) => [doc.doc_id, doc]));

export function docLabel(docId?: string | null): string {
  if (!docId) return "未标注文档";
  return DOC_MAP.get(docId)?.short ?? docId;
}

export function docTone(docId?: string | null): string {
  if (docId === "catl_2023") return "catl";
  if (docId === "byd_2023") return "byd";
  if (docId === "eve_2023") return "eve";
  return "plain";
}

export const ACTION_META: Record<string, { label: string; kind: string }> = {
  supervise: { label: "主管分派", kind: "orchestrate" },
  research: { label: "研究员检索", kind: "orchestrate" },
  synthesize: { label: "合成答案", kind: "answer" },
  list_sections: { label: "读目录", kind: "navigate" },
  read_section: { label: "读章节", kind: "navigate" },
  read_pages: { label: "读页", kind: "navigate" },
  search_pages: { label: "搜页", kind: "navigate" },
  find_tables: { label: "找表", kind: "table" },
  read_table: { label: "读表", kind: "table" },
  answer: { label: "作答", kind: "answer" },
};

export function actionMeta(action: string): { label: string; kind: string; docId?: string } {
  if (action.startsWith("research:")) {
    return { label: "研究员检索", kind: "orchestrate", docId: action.slice("research:".length) };
  }
  return ACTION_META[action] ?? { label: action, kind: "navigate" };
}

export const STATUS_META: Record<string, { label: string; tone: string; note: string }> = {
  answered: { label: "answered", tone: "ok", note: "已作答" },
  insufficient: { label: "insufficient", tone: "warn", note: "证据不足，未作答" },
  max_steps: { label: "max_steps", tone: "warn", note: "步数用尽" },
  error: { label: "error", tone: "bad", note: "运行失败" },
};

export function statusMeta(status: string) {
  return STATUS_META[status] ?? { label: status, tone: "warn", note: status };
}

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return `${minutes} 分 ${String(rest).padStart(2, "0")} 秒`;
}

export function renderMarkdown(text: string): string {
  // 模型输出的尖括号一律当文本，避免把答案里的 HTML 直接注入页面。
  const safe = text.replace(/</g, "&lt;");
  marked.setOptions({ gfm: true, breaks: true });
  return marked.parse(safe) as string;
}

export interface Example {
  label: string;
  text: string;
}

export const MULTI_EXAMPLES: Example[] = [
  {
    label: "三家营收对比",
    text: "对比宁德时代、比亚迪、亿纬锂能 2023 年营业收入及同比增速，谁最高？",
  },
  {
    label: "三家研发投入",
    text: "对比三家公司 2023 年研发投入金额及研发投入占营业收入比例，谁最高？",
  },
];

export const SINGLE_EXAMPLES: Example[] = [
  {
    label: "应收账款余额",
    text: "2023 年末应收账款账面余额和坏账准备余额分别是多少？",
  },
  {
    label: "动力电池毛利率",
    text: "2023 年公司动力电池系统毛利率是多少？同比变化多少个百分点？",
  },
  {
    label: "境外收入占比",
    text: "2023 年境外收入金额及占营业收入比例是多少？",
  },
];
