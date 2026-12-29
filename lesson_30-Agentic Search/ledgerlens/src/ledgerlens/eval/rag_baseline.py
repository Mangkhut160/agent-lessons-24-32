"""A deliberately simple RAG baseline: BM25 top-k pages, then one answer call.

It is not meant to be the best possible RAG system.  It represents the common
"retrieve once, then answer" pattern that LedgerLens is compared against.
"""

from __future__ import annotations

from ledgerlens.agent.llm import LLMAnswerer, build_chat_llm
from ledgerlens.index.search import BM25
from ledgerlens.index.store import DocumentStore
from ledgerlens.models import Citation, FinalAnswer
from ledgerlens.tools.navigation import NavigationTools


def answer_with_rag(
    question: str,
    doc_id: str,
    store: DocumentStore,
    top_k: int = 5,
) -> tuple[FinalAnswer, list[int]]:
    tree, pages, _ = store.load(doc_id)
    bm25 = BM25([pages.get(page, "") for page in range(1, tree.meta.pages + 1)])
    hits = bm25.search(question, top_k=top_k)

    observations = []
    used_pages = []
    for rank, (index, score) in enumerate(hits, start=1):
        page = index + 1
        used_pages.append(page)
        observations.append(
            {
                "step": rank,
                "action": "rag_topk",
                "args": {"page": page, "score": round(score, 2)},
                "summary": f"[p.{page}] {pages.get(page, '')[:2200]}",
                "pages": [page],
            }
        )

    answerer = LLMAnswerer(build_chat_llm(temperature=0.0))
    final = answerer(question, observations, tree.meta.model_dump())

    # Validate page citations against the document so the comparison uses the
    # same contract as the agent.
    tools = NavigationTools(store, doc_id)
    citations: list[Citation] = []
    for citation in final.citations:
        quote = citation.quote or tools.suggest_quote(citation.page, question)
        citations.append(Citation.model_validate(tools.cite(citation.page, quote).data))
    final.citations = citations
    return final, used_pages
