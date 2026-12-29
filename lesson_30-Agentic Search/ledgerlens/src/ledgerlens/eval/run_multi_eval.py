"""Run cross-document evaluation and print a compact score table."""

from __future__ import annotations

import json
from pathlib import Path

from ledgerlens.agent.multi_doc import MultiDocAgent
from ledgerlens.config import get_settings
from ledgerlens.index.store import DocumentStore

QUESTIONS = Path(__file__).with_name("multi_questions.jsonl")


def keyword_hits(answer: str, keywords: list[str]) -> int:
    compact = answer.replace(",", "").replace("，", "")
    return sum(1 for keyword in keywords if keyword.replace(",", "") in compact)


def main() -> None:
    settings = get_settings()
    store = DocumentStore(settings.index_dir)
    agent = MultiDocAgent(store)
    questions = [
        json.loads(line)
        for line in QUESTIONS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = []
    details = []
    for item in questions:
        result = agent.ask(item["question"])
        cited_docs = {citation.doc_id for citation in result.citations}
        hits = keyword_hits(result.answer, item["keywords"])
        verified = sum(1 for citation in result.citations if citation.verified)
        row = {
            "id": item["id"],
            "status": result.status,
            "hits": f"{hits}/{len(item['keywords'])}",
            "doc_coverage": f"{len(cited_docs & set(item['docs']))}/{len(item['docs'])}",
            "verified": f"{verified}/{len(result.citations)}",
            "steps": result.steps,
        }
        rows.append(row)
        details.append({"row": row, "result": result.model_dump()})
        print(
            f"{row['id']} status={row['status']} hits={row['hits']} "
            f"docs={row['doc_coverage']} cites={row['verified']} steps={row['steps']}"
        )

    out = settings.data_dir / "multi_eval_results.json"
    out.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out}")

    print("\n| 题号 | 状态 | 关键词命中 | 文档覆盖 | 引用校验 | 步数 |")
    print("| --- | --- | --- | --- | --- | --- |")
    for row in rows:
        print(
            f"| {row['id']} | {row['status']} | {row['hits']} | "
            f"{row['doc_coverage']} | {row['verified']} | {row['steps']} |"
        )


if __name__ == "__main__":
    main()
