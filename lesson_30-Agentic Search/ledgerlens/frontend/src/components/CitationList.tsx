import { useState } from "react";
import { docLabel, docTone } from "../lib/format";
import type { Citation } from "../types";

function CitationCard({ citation }: { citation: Citation }) {
  const [open, setOpen] = useState(false);
  const expandable = citation.quote.length > 110;

  return (
    <article className="cite">
      <div className="cite-top">
        <span className={`doctag ${docTone(citation.doc_id)}`}>{docLabel(citation.doc_id)}</span>
        <span className="page-tag">p.{citation.page}</span>
        <span className="grow" />
        <span className={`verify ${citation.verified ? "ok" : "warn"}`}>
          {citation.verified ? "逐字命中" : "未逐字命中"}
        </span>
      </div>
      {citation.section_title && <div className="cite-sec">{citation.section_title}</div>}
      <blockquote className={open ? "quote" : "quote clamped"}>{citation.quote || "（无摘录）"}</blockquote>
      {expandable && (
        <button className="mini" onClick={() => setOpen(!open)}>
          {open ? "收起" : "展开原文"}
        </button>
      )}
    </article>
  );
}

export function CitationList({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) return null;
  const verified = citations.filter((citation) => citation.verified).length;

  return (
    <section className="card cite-card">
      <div className="card-head">
        <div>
          <div className="eyebrow">引用</div>
          <div className="card-hint">
            {verified}/{citations.length} 条在原文中逐字命中
          </div>
        </div>
        <span className="count">{citations.length}</span>
      </div>
      <div className="cite-grid">
        {citations.map((citation, index) => (
          <CitationCard key={`${citation.doc_id}-${citation.page}-${index}`} citation={citation} />
        ))}
      </div>
    </section>
  );
}
