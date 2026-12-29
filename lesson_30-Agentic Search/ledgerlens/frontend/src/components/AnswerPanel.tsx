import { useState } from "react";
import { renderMarkdown } from "../lib/format";
import type { RunView } from "../types";

export function AnswerPanel({ view }: { view: RunView }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(view.answer);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="card answer-card">
      <div className="card-head">
        <div>
          <div className="eyebrow">答案</div>
          <div className="card-hint">数字带口径，结论可回查原文</div>
        </div>
        <button className="ghost" onClick={copy} disabled={!view.answer}>
          {copied ? "已复制" : "复制"}
        </button>
      </div>

      {view.status === "insufficient" && (
        <div className="callout warn">
          <b>证据不足</b>
          <span>检索没有找到能支撑结论的原文，以下是已知信息，不构成答案。</span>
        </div>
      )}
      {view.status === "error" && (
        <div className="callout bad">
          <b>运行失败</b>
          <span>请求没有正常完成，检查后端日志后重试。</span>
        </div>
      )}

      <div
        className="prose"
        dangerouslySetInnerHTML={{ __html: renderMarkdown(view.answer || "（无答案）") }}
      />
    </section>
  );
}
