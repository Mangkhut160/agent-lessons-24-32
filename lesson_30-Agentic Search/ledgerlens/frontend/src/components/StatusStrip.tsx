import { formatDuration, statusMeta } from "../lib/format";
import type { RunView } from "../types";

export function StatusStrip({ view }: { view: RunView }) {
  const meta = statusMeta(view.status);
  const verified = view.citations.filter((citation) => citation.verified).length;

  return (
    <div className={`status-strip tone-${meta.tone}`}>
      <span className="status-badge">{meta.label}</span>
      <span className="status-note">{meta.note}</span>
      <span className="status-sep" />
      <span className="status-stat">
        <span>用时</span>
        <b>{formatDuration(view.elapsedMs)}</b>
      </span>
      <span className="status-stat">
        <b>{view.steps}</b>
        <span>步</span>
      </span>
      {view.kind === "multi" && (
        <span className="status-stat">
          <b>{view.documents.length}</b>
          <span>份文档</span>
        </span>
      )}
      <span className="status-stat">
        <b>{view.citations.length}</b>
        <span>条引用</span>
      </span>
      {view.citations.length > 0 && (
        <span className="status-verified">
          {verified}/{view.citations.length} 逐字命中
        </span>
      )}
    </div>
  );
}
