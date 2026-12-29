"""Multi-document research: supervisor -> researchers -> synthesis."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.agent.llm import build_chat_llm
from ledgerlens.config import get_settings
from ledgerlens.index.store import DocumentStore
from ledgerlens.models import (
    Citation,
    DocResearchResult,
    MultiDocAnswer,
    MultiDocResult,
    ResearchPlan,
    ResearchTask,
    TraceStep,
)
from ledgerlens.tools.navigation import NavigationTools

DOC_LABELS = {
    "catl_2023": "宁德时代",
    "byd_2023": "比亚迪",
    "eve_2023": "亿纬锂能",
}

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def _docs_text(documents: list[dict]) -> str:
    lines = []
    for doc in documents:
        label = DOC_LABELS.get(doc["doc_id"], doc["doc_id"])
        lines.append(
            f"- {doc['doc_id']}（{label}）：{doc['pages']} 页，"
            f"{doc['toc_nodes']} 个目录节点，{doc['tables']} 张表"
        )
    return "\n".join(lines)


class LLMSupervisor:
    """Decide which documents to read and what to ask each researcher."""

    def __init__(self, llm: ChatOpenAI) -> None:
        self.llm = llm
        self.structured = llm.with_structured_output(ResearchPlan, method="function_calling")

    def __call__(self, question: str, documents: list[dict]) -> ResearchPlan:
        prompt = f"""你是 LedgerLens 的多文档研究主管。你决定去查哪几份年报，以及每份年报的子问题。

文档库：
{_docs_text(documents)}

用户问题：{question}

规则：
- 比较题（谁更高、对比、分别）要覆盖问题涉及的所有公司；
- 单公司题只查对应公司；
- 每个子问题必须能独立交给该公司的单文档 Agent；
- 不要编造文档 id。
"""
        try:
            plan = self.structured.invoke(prompt)
            if plan is None or not hasattr(plan, "tasks"):
                raise ValueError("supervisor returned no plan")
        except Exception:
            plan = self._fallback(prompt)
        if not plan.tasks:
            plan = ResearchPlan(
                tasks=[
                    ResearchTask(
                        doc_id=doc["doc_id"],
                        sub_question=question,
                        reason="主管没有给出计划，默认逐份检索。",
                    )
                    for doc in documents
                ],
                strategy="fallback: all documents",
            )
        valid = {doc["doc_id"] for doc in documents}
        unique: list[ResearchTask] = []
        seen: set[str] = set()
        for task in plan.tasks:
            if task.doc_id in valid and task.doc_id not in seen:
                seen.add(task.doc_id)
                unique.append(task)
        plan.tasks = unique
        if not plan.tasks:
            plan = ResearchPlan(
                tasks=[
                    ResearchTask(doc_id=doc["doc_id"], sub_question=question)
                    for doc in documents
                ],
                strategy="fallback: all documents",
            )
        return plan

    def _fallback(self, prompt: str) -> ResearchPlan:
        response = self.llm.invoke(
            prompt + "\n只输出 JSON，字段为 tasks:[{doc_id,sub_question,reason}], strategy。"
        )
        content = response.content if hasattr(response, "content") else str(response)
        match = _JSON_BLOCK.search(str(content))
        if not match:
            return ResearchPlan()
        return ResearchPlan.model_validate(json.loads(match.group(0)))


class LLMSynthesizer:
    """Combine per-document research into one cited comparison."""

    def __init__(self, llm: ChatOpenAI) -> None:
        self.llm = llm
        self.structured = llm.with_structured_output(MultiDocAnswer, method="function_calling")

    def __call__(self, question: str, results: list[DocResearchResult]) -> MultiDocAnswer:
        evidence = []
        for result in results:
            label = DOC_LABELS.get(result.doc_id, result.doc_id)
            citations = "; ".join(
                f"p.{item.page} {item.quote[:80]}" for item in result.citations[:4]
            )
            evidence.append(f"## {label}（{result.doc_id}）\n{result.answer}\n引用：{citations}")
        prompt = f"""你是 LedgerLens 的对比分析助手。只根据下面的分文档研究结果回答，不要用外部知识。

问题：{question}

分文档结果：
{chr(10).join(evidence)}

要求：
- 多公司问题给出对比结论，必要时用表格；
- 每条关键结论带 doc_id、页码、原文摘录；
- 证据不足时 sufficient=false，并写 missing。
"""
        try:
            answer = self.structured.invoke(prompt)
            if answer is None:
                raise ValueError("synthesizer returned no answer")
            return answer
        except Exception:
            response = self.llm.invoke(
                prompt + "\n只输出 JSON，字段为 answer,citations,sufficient,missing。"
            )
            content = response.content if hasattr(response, "content") else str(response)
            match = _JSON_BLOCK.search(str(content))
            if not match:
                return MultiDocAnswer(answer="合成失败：模型没有返回 JSON。", sufficient=False)
            return MultiDocAnswer.model_validate(json.loads(match.group(0)))


class MultiState(TypedDict, total=False):
    question: str
    plan: dict
    task_index: int
    results: list[dict]
    answer: str
    citations: list[dict]
    trace: list[dict]
    status: str
    steps: int


class MultiDocAgent:
    def __init__(
        self,
        store: DocumentStore,
        supervisor: Callable[[str, list[dict]], ResearchPlan] | None = None,
        synthesizer: Callable[[str, list[DocResearchResult]], MultiDocAnswer] | None = None,
        researcher_factory: Callable[[str], Any] | None = None,
        max_steps: int | None = None,
    ) -> None:
        self.store = store
        self.documents = store.list_documents()
        self.max_steps = max_steps or get_settings().max_steps
        if supervisor is None or synthesizer is None:
            llm = build_chat_llm(temperature=0.0)
            supervisor = supervisor or LLMSupervisor(llm)
            synthesizer = synthesizer or LLMSynthesizer(llm)
        self.supervisor = supervisor
        self.synthesizer = synthesizer
        self.researcher_factory = researcher_factory or (
            lambda doc_id: LedgerLensAgent(store, doc_id, max_steps=self.max_steps)
        )
        self.graph = self._build()

    def _supervise(self, state: MultiState) -> dict[str, Any]:
        started = time.perf_counter()
        plan = self.supervisor(state["question"], self.documents)
        trace = list(state.get("trace", []))
        trace.append(
            TraceStep(
                step=1,
                action="supervise",
                args={"tasks": [task.model_dump() for task in plan.tasks]},
                reason=plan.strategy,
                summary=f"选择 {len(plan.tasks)} 份文档：{', '.join(task.doc_id for task in plan.tasks)}",
                latency_ms=int((time.perf_counter() - started) * 1000),
            ).model_dump()
        )
        return {"plan": plan.model_dump(), "task_index": 0, "results": [], "trace": trace}

    def _research(self, state: MultiState) -> dict[str, Any]:
        plan = ResearchPlan.model_validate(state["plan"])
        index = state.get("task_index", 0)
        if index >= len(plan.tasks):
            return {}
        task = plan.tasks[index]
        started = time.perf_counter()
        try:
            researcher = self.researcher_factory(task.doc_id)
            result = researcher.ask(task.sub_question, max_steps=self.max_steps)
            document = DocResearchResult(
                doc_id=task.doc_id,
                sub_question=task.sub_question,
                answer=result.answer,
                citations=result.citations,
                status=result.status,
                steps=result.steps,
                trace=result.trace,
            )
        except Exception as exc:
            document = DocResearchResult(
                doc_id=task.doc_id,
                sub_question=task.sub_question,
                answer=f"研究失败：{type(exc).__name__}: {exc}",
                status="error",
            )
        results = list(state.get("results", [])) + [document.model_dump()]
        trace = list(state.get("trace", []))
        trace.append(
            TraceStep(
                step=len(trace) + 1,
                action=f"research:{task.doc_id}",
                args={"sub_question": task.sub_question},
                reason=task.reason,
                summary=document.answer[:300],
                pages=sorted({citation.page for citation in document.citations}),
                latency_ms=int((time.perf_counter() - started) * 1000),
            ).model_dump()
        )
        return {
            "results": results,
            "task_index": index + 1,
            "trace": trace,
            "steps": state.get("steps", 0) + document.steps + 1,
        }

    def _synthesize(self, state: MultiState) -> dict[str, Any]:
        started = time.perf_counter()
        results = [DocResearchResult.model_validate(item) for item in state.get("results", [])]
        final = self.synthesizer(state["question"], results)
        citations = [self._validate_citation(item, state["question"]) for item in final.citations]
        citations = [item for item in citations if item]
        citations = self._dedupe(citations)
        usable = any(
            result.status in {"answered", "max_steps"} and result.citations
            for result in results
        )
        sufficient = final.sufficient and bool(citations) and usable
        status = "answered" if sufficient else "insufficient"
        trace = list(state.get("trace", []))
        trace.append(
            TraceStep(
                step=len(trace) + 1,
                action="synthesize",
                reason=final.missing[0] if final.missing else "",
                summary=final.answer[:300],
                pages=sorted({citation.page for citation in citations}),
                latency_ms=int((time.perf_counter() - started) * 1000),
            ).model_dump()
        )
        return {
            "answer": final.answer,
            "citations": [citation.model_dump() for citation in citations],
            "trace": trace,
            "status": status,
            "steps": state.get("steps", 0) + 1,
        }

    def _validate_citation(self, citation: Citation, question: str) -> Citation | None:
        doc_id = citation.doc_id
        if not doc_id:
            return None
        try:
            tools = NavigationTools(self.store, doc_id)
            quote = citation.quote or tools.suggest_quote(citation.page, question)
            verified = Citation.model_validate(tools.cite(citation.page, quote).data)
            if verified.verified:
                return verified
            fallback = tools.suggest_quote(citation.page, question)
            if fallback and fallback != quote:
                retry = Citation.model_validate(tools.cite(citation.page, fallback).data)
                if retry.verified:
                    return retry
            return verified
        except Exception:
            return None

    @staticmethod
    def _dedupe(citations: list[Citation]) -> list[Citation]:
        seen: set[tuple[str, int, str]] = set()
        unique = []
        for citation in citations:
            key = (citation.doc_id or "", citation.page, citation.quote[:50])
            if key not in seen:
                seen.add(key)
                unique.append(citation)
        return unique

    def _build(self):
        graph = StateGraph(MultiState)
        graph.add_node("supervisor", self._supervise)
        graph.add_node("researcher", self._research)
        graph.add_node("synthesizer", self._synthesize)
        graph.add_edge(START, "supervisor")
        graph.add_edge("supervisor", "researcher")
        graph.add_conditional_edges(
            "researcher",
            lambda state: "researcher"
            if state.get("task_index", 0) < len(state.get("plan", {}).get("tasks", []))
            else "synthesizer",
            {"researcher": "researcher", "synthesizer": "synthesizer"},
        )
        graph.add_edge("synthesizer", END)
        return graph.compile()

    def ask(self, question: str) -> MultiDocResult:
        state = self.graph.invoke(
            {"question": question, "results": [], "trace": [], "steps": 0},
            config={"recursion_limit": len(self.documents) * 3 + 10},
        )
        return MultiDocResult(
            question=question,
            plan=ResearchPlan.model_validate(state.get("plan", {"tasks": []})),
            documents=[
                DocResearchResult.model_validate(item) for item in state.get("results", [])
            ],
            answer=state.get("answer", ""),
            citations=[
                Citation.model_validate(item) for item in state.get("citations", [])
            ],
            trace=[TraceStep.model_validate(item) for item in state.get("trace", [])],
            status=state.get("status", "error"),  # type: ignore[arg-type]
            steps=state.get("steps", 0),
        )
