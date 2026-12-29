import { useState } from "react";
import { actionMeta, docLabel, docTone, formatDuration } from "../lib/format";
import type { DocResearch, RunView, TraceStep } from "../types";

const TABLE_ROW = /^\s*\|.*\|\s*$/;
const SEP_ROW = /^\s*\|?[\s:|-]{3,}\|?\s*$/;

/** 步骤摘要是答案的前 300 字，可能带表格、标题和 Markdown 记号，展示前先压成纯文本。 */
function cleanSummary(text: string): string {
  return text
    .split("\n")
    .map((line) => line.trim().replace(/^#{1,6}\s*/, ""))
    .filter((line) => line && !SEP_ROW.test(line) && !TABLE_ROW.test(line))
    .join(" ")
    .replace(/\|/g, " ")
    .replace(/\*\*|`/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function StepItem({ step, compact = false }: { step: TraceStep; compact?: boolean }) {
  const [showArgs, setShowArgs] = useState(false);
  const meta = actionMeta(step.action);
  const args = step.args ?? {};
  const argKeys = Object.keys(args);
  const pages = step.pages ?? [];

  return (
    <li className={`step kind-${meta.kind} ${compact ? "compact" : ""}`}>
      <span className="dot">{step.step}</span>
      <div className="step-body">
        <div className="step-head">
          <span className="step-action">{meta.label}</span>
          {step.latency_ms > 0 && <span className="step-lat">{formatDuration(step.latency_ms)}</span>}
        </div>
        {step.summary && <p className="step-sum">{cleanSummary(step.summary)}</p>}
        {pages.length > 0 && (
          <div className="pages">
            {pages.slice(0, 8).map((page) => (
              <span key={page}>p.{page}</span>
            ))}
            {pages.length > 8 && <span>+{pages.length - 8}</span>}
          </div>
        )}
        {argKeys.length > 0 && (
          <>
            <button className="mini" onClick={() => setShowArgs(!showArgs)}>
              {showArgs ? "收起参数" : `查看参数（${argKeys.length}）`}
            </button>
            {showArgs && <pre className="args">{JSON.stringify(args, null, 2)}</pre>}
          </>
        )}
      </div>
    </li>
  );
}

function ResearchItem({ step, doc }: { step: TraceStep; doc?: DocResearch }) {
  const [open, setOpen] = useState(false);
  const docId = (step.args?.doc_id as string | undefined) ?? actionMeta(step.action).docId;
  const subQuestion = step.args?.sub_question as string | undefined;
  const steps = doc?.trace ?? [];

  return (
    <li className="step kind-orchestrate">
      <span className="dot">{step.step}</span>
      <div className="step-body">
        <div className="step-head">
          <span className="step-action">研究员检索</span>
          {step.latency_ms > 0 && <span className="step-lat">{formatDuration(step.latency_ms)}</span>}
        </div>
        <div className="doc-line">
          <span className={`doctag ${docTone(docId)}`}>{docLabel(docId)}</span>
          <span className="doc-meta">
            {doc?.steps ?? steps.length} 步 · {doc?.citations.length ?? 0} 条引用
          </span>
        </div>
        {subQuestion && <p className="subq">{subQuestion}</p>}
        {step.summary && <p className="step-sum">{cleanSummary(step.summary)}</p>}
        {steps.length > 0 && (
          <>
            <button className="mini" onClick={() => setOpen(!open)}>
              {open ? "收起轨迹" : `展开 ${steps.length} 步轨迹`}
            </button>
            {open && (
              <ol className="timeline sublist">
                {steps.map((item) => (
                  <StepItem key={item.step} step={item} compact />
                ))}
              </ol>
            )}
          </>
        )}
      </div>
    </li>
  );
}

function PlanBlock({ view }: { view: RunView }) {
  if (!view.plan) return null;
  return (
    <div className="plan">
      <div className="plan-head">
        <span className="eyebrow">研究计划</span>
      </div>
      {view.plan.strategy && <p className="plan-strategy">{view.plan.strategy}</p>}
      <ul className="plan-tasks">
        {view.plan.tasks.map((task) => (
          <li key={task.doc_id}>
            <span className={`doctag ${docTone(task.doc_id)}`}>{docLabel(task.doc_id)}</span>
            <span className="plan-q">{task.sub_question}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const TOOLS = ["读目录", "读章节", "读页", "搜页", "找表", "读表", "校验引用"];

export function TracePanel({ view, running = false }: { view: RunView | null; running?: boolean }) {
  return (
    <section className="card trace-card">
      <div className="card-head">
        <div>
          <div className="eyebrow">研究轨迹</div>
          <div className="card-hint">
            {running
              ? "研究进行中，完成后一次性返回"
              : view
                ? `共 ${view.steps} 步 · ${view.trace.length} 个顶层动作`
                : "每一步都会留痕"}
          </div>
        </div>
      </div>

      {running && (
        <div className="trace-pending">
          <p>后端一次返回完整结果，轨迹会在结束后整段出现在这里。</p>
          {[0, 1, 2].map((index) => (
            <div className="skel" key={index}>
              <span className="skel-dot" />
              <div className="skel-lines">
                <i style={{ width: `${74 - index * 12}%` }} />
                <i style={{ width: `${42 + index * 9}%` }} />
              </div>
            </div>
          ))}
        </div>
      )}

      {!running && !view && (
        <div className="trace-empty">
          <p>一次提问会留下完整轨迹：看了哪一章、读了哪一页、查了哪张表、引用是否逐字命中。</p>
          <div className="toolchips">
            {TOOLS.map((tool) => (
              <span key={tool}>{tool}</span>
            ))}
          </div>
        </div>
      )}

      {view && <PlanBlock view={view} />}

      {view && view.trace.length > 0 && (
        <ol className="timeline">
          {view.trace.map((step) => {
            const meta = actionMeta(step.action);
            if (meta.docId) {
              const doc = view.documents.find((item) => item.doc_id === meta.docId);
              return <ResearchItem key={step.step} step={step} doc={doc} />;
            }
            return <StepItem key={step.step} step={step} />;
          })}
        </ol>
      )}

      {view && view.trace.length === 0 && (
        <div className="trace-empty">
          <p>这次运行没有产生轨迹{view.status === "error" ? "，先看后端日志。" : "。"}</p>
        </div>
      )}
    </section>
  );
}
