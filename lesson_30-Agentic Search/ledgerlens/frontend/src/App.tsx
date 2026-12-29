import { useEffect, useRef, useState } from "react";
import { askMulti, askSingle, fetchHealth, type HealthInfo } from "./api";
import { AnswerPanel } from "./components/AnswerPanel";
import { CitationList } from "./components/CitationList";
import { QueryPanel, type Mode } from "./components/QueryPanel";
import { RunningPanel } from "./components/RunningPanel";
import { StatusStrip } from "./components/StatusStrip";
import { TracePanel } from "./components/TracePanel";
import { DOCS, MULTI_EXAMPLES, SINGLE_EXAMPLES } from "./lib/format";
import type { RunView } from "./types";

function LensMark() {
  return (
    <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
      <rect width="30" height="30" rx="9" fill="#123a5c" />
      <circle cx="13.6" cy="13.6" r="5.4" fill="none" stroke="#8ad3c6" strokeWidth="1.7" />
      <path d="M17.6 17.6 L21.4 21.4" stroke="#8ad3c6" strokeWidth="1.9" strokeLinecap="round" />
      <path d="M9 20.4 h9.2" stroke="#5b7f9e" strokeWidth="1.1" strokeLinecap="round" />
    </svg>
  );
}

export default function App() {
  const [mode, setMode] = useState<Mode>("multi");
  const [question, setQuestion] = useState(MULTI_EXAMPLES[0].text);
  const [docId, setDocId] = useState(DOCS[0].doc_id);
  const [running, setRunning] = useState(false);
  const [view, setView] = useState<RunView | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const startedAt = useRef(0);

  useEffect(() => {
    fetchHealth().then(setHealth);
  }, []);

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setElapsedMs(performance.now() - startedAt.current), 200);
    return () => window.clearInterval(timer);
  }, [running]);

  const switchMode = (next: Mode) => {
    if (next === mode) return;
    const currentExamples = mode === "multi" ? MULTI_EXAMPLES : SINGLE_EXAMPLES;
    if (!question.trim() || currentExamples.some((example) => example.text === question)) {
      setQuestion((next === "multi" ? MULTI_EXAMPLES : SINGLE_EXAMPLES)[0].text);
    }
    setMode(next);
  };

  const run = async () => {
    const started = performance.now();
    startedAt.current = started;
    setRunning(true);
    setElapsedMs(0);
    setView(null);
    try {
      if (mode === "multi") {
        const result = await askMulti(question);
        setView({
          kind: "multi",
          status: result.status,
          steps: result.steps,
          answer: result.answer,
          citations: result.citations,
          trace: result.trace,
          documents: result.documents,
          plan: result.plan,
          question: result.question,
          elapsedMs: performance.now() - started,
        });
      } else {
        const result = await askSingle(question, docId);
        setView({
          kind: "single",
          status: result.status,
          steps: result.steps,
          answer: result.answer,
          citations: result.citations,
          trace: result.trace,
          documents: [],
          question: result.question,
          elapsedMs: performance.now() - started,
        });
      }
    } catch (error) {
      setView({
        kind: mode,
        status: "error",
        steps: 0,
        answer: error instanceof Error ? error.message : String(error),
        citations: [],
        trace: [],
        documents: [],
        question,
        elapsedMs: performance.now() - started,
      });
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <LensMark />
            <div className="brand-text">
              <div className="brand-name">LedgerLens</div>
              <div className="brand-sub">年报深读 Agent</div>
            </div>
          </div>
          <div className="topbar-meta">
            <span className="dataset">宁德时代 · 比亚迪 · 亿纬锂能 2023 年报</span>
            <span className={`health ${health ? "ok" : "off"}`}>
              <span className="health-dot" />
              {health ? `${health.documents} 份年报已索引` : "服务未连接"}
            </span>
          </div>
        </div>
      </header>

      <main className="shell">
        <div className="col-main">
          <QueryPanel
            mode={mode}
            question={question}
            docId={docId}
            running={running}
            onMode={switchMode}
            onQuestion={setQuestion}
            onDoc={setDocId}
            onRun={run}
          />

          {running && <RunningPanel elapsedMs={elapsedMs} mode={mode} />}

          {!running && view && (
            <>
              <StatusStrip view={view} />
              <AnswerPanel view={view} />
              <CitationList citations={view.citations} />
            </>
          )}

          {!running && !view && (
            <section className="card primer">
              <div className="primer-item">
                <span className="primer-index">01</span>
                <b>答案落到页码</b>
                <p>每条结论带文档、物理页与原文摘录，不是一句无法核对的总结。</p>
              </div>
              <div className="primer-item">
                <span className="primer-index">02</span>
                <b>引用逐字校验</b>
                <p>摘录在那一页找不到原句，就标“未逐字命中”，不假装通过。</p>
              </div>
              <div className="primer-item">
                <span className="primer-index">03</span>
                <b>过程可回放</b>
                <p>看目录、搜页、读表，每一步的参数、页码与耗时都留在轨迹里。</p>
              </div>
            </section>
          )}
        </div>

        <aside className="col-side">
          <TracePanel view={running ? null : view} running={running} />
        </aside>
      </main>

      <footer className="foot">
        本地运行 · 三份 2023 年报 · 所有引用可回查原文
      </footer>
    </div>
  );
}
