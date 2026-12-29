import { DOCS, MULTI_EXAMPLES, SINGLE_EXAMPLES } from "../lib/format";

export type Mode = "multi" | "single";

interface Props {
  mode: Mode;
  question: string;
  docId: string;
  running: boolean;
  onMode: (mode: Mode) => void;
  onQuestion: (question: string) => void;
  onDoc: (docId: string) => void;
  onRun: () => void;
}

export function QueryPanel({
  mode,
  question,
  docId,
  running,
  onMode,
  onQuestion,
  onDoc,
  onRun,
}: Props) {
  const examples = mode === "multi" ? MULTI_EXAMPLES : SINGLE_EXAMPLES;

  const submit = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      if (!running && question.trim()) onRun();
    }
  };

  return (
    <section className="card query">
      <div className="card-head">
        <div>
          <div className="eyebrow">研究问题</div>
          <div className="card-hint">
            {mode === "multi"
              ? "一次问多家公司，答案会按文档分别取证后再合成"
              : "只在选定年报内检索，答案落到具体页码"}
          </div>
        </div>
        <div className="segmented" role="tablist" aria-label="检索范围">
          <button
            className={mode === "multi" ? "on" : ""}
            onClick={() => onMode("multi")}
            disabled={running}
          >
            多文档对比
          </button>
          <button
            className={mode === "single" ? "on" : ""}
            onClick={() => onMode("single")}
            disabled={running}
          >
            单文档
          </button>
        </div>
      </div>

      {mode === "single" && (
        <label className="doc-select">
          <span>检索文档</span>
          <select value={docId} onChange={(event) => onDoc(event.target.value)} disabled={running}>
            {DOCS.map((doc) => (
              <option key={doc.doc_id} value={doc.doc_id}>
                {doc.label}
              </option>
            ))}
          </select>
        </label>
      )}

      <textarea
        className="question"
        value={question}
        placeholder="例如：2023 年末应收账款账面余额和坏账准备余额分别是多少？"
        onChange={(event) => onQuestion(event.target.value)}
        onKeyDown={submit}
        rows={3}
        spellCheck={false}
      />

      <div className="query-foot">
        <div className="examples">
          {examples.map((example) => (
            <button
              key={example.label}
              className="chip"
              onClick={() => onQuestion(example.text)}
              disabled={running}
            >
              {example.label}
            </button>
          ))}
        </div>
        <div className="run-group">
          <span className="kbd-hint">⌘↵</span>
          <button className="run" onClick={onRun} disabled={running || !question.trim()}>
            {running ? (
              <>
                <span className="spinner" />
                研究中
              </>
            ) : (
              "开始研究"
            )}
          </button>
        </div>
      </div>
    </section>
  );
}
