"""Run the agent and the RAG baseline over a small fixed question set."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.eval.rag_baseline import answer_with_rag
from ledgerlens.index.store import DocumentStore


def load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def keyword_score(answer: str, keywords: list[str]) -> float:
    compact = answer.replace(" ", "").replace(",", "")
    hits = sum(
        1 for keyword in keywords if keyword.replace(" ", "").replace(",", "") in compact
    )
    return hits / max(1, len(keywords))


def page_hit(citations: list[int], expected: list[int]) -> bool:
    return bool(set(citations) & set(expected))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc-id", default="catl_2023")
    parser.add_argument("--index-dir", default="data/index")
    parser.add_argument("--questions", default="src/ledgerlens/eval/questions.jsonl")
    parser.add_argument("--out", default="data/eval_results.json")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--skip-rag", action="store_true")
    args = parser.parse_args()

    questions = load_questions(Path(args.questions))
    if args.limit:
        questions = questions[: args.limit]
    store = DocumentStore(args.index_dir)
    agent = LedgerLensAgent(store, args.doc_id, max_steps=8)

    results = []
    for item in questions:
        print(f"running {item['id']}: {item['question']}")
        agent_result = agent.ask(item["question"], max_steps=8)
        agent_citations = sorted({citation.page for citation in agent_result.citations})
        record = {
            "id": item["id"],
            "category": item["category"],
            "question": item["question"],
            "agent": {
                "answer": agent_result.answer,
                "status": agent_result.status,
                "steps": agent_result.steps,
                "citations": agent_citations,
                "keyword_score": keyword_score(agent_result.answer, item["keywords"]),
                "page_hit": page_hit(agent_citations, item["pages"]),
                "trace": [step.model_dump() for step in agent_result.trace],
            },
        }
        if not args.skip_rag:
            final, used_pages = answer_with_rag(
                item["question"], args.doc_id, store, top_k=args.top_k
            )
            rag_citations = sorted({citation.page for citation in final.citations})
            record["rag"] = {
                "answer": final.answer,
                "citations": rag_citations,
                "retrieved_pages": used_pages,
                "keyword_score": keyword_score(final.answer, item["keywords"]),
                "page_hit": page_hit(rag_citations, item["pages"]),
            }
        results.append(record)

    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n| id | category | agent keyword | agent page | rag keyword | rag page |")
    print("| --- | --- | --- | --- | --- | --- |")
    for record in results:
        rag = record.get("rag", {})
        print(
            f"| {record['id']} | {record['category']} | "
            f"{record['agent']['keyword_score']:.2f} | {record['agent']['page_hit']} | "
            f"{rag.get('keyword_score', 0):.2f} | {rag.get('page_hit', False)} |"
        )


if __name__ == "__main__":
    main()
