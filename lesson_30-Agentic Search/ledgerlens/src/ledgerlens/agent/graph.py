"""The LedgerLens agent loop: plan -> act -> observe -> answer."""

from __future__ import annotations

import time
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from ledgerlens.agent.llm import LLMAnswerer, LLMPlanner, build_chat_llm
from ledgerlens.config import get_settings
from ledgerlens.index.store import DocumentStore
from ledgerlens.models import AskResult, Citation, FinalAnswer, PlanAction, TraceStep
from ledgerlens.tools.navigation import NavigationTools

PlannerFn = Callable[[str, list[dict], dict], PlanAction]
AnswererFn = Callable[[str, list[dict], dict], FinalAnswer]


class AgentState(TypedDict, total=False):
    question: str
    doc_id: str
    step_count: int
    max_steps: int
    observations: list[dict]
    trace: list[dict]
    citations: list[dict]
    answer: str
    status: str
    pending: dict


class LedgerLensAgent:
    def __init__(
        self,
        store: DocumentStore,
        doc_id: str,
        planner: PlannerFn | None = None,
        answerer: AnswererFn | None = None,
        max_steps: int | None = None,
    ) -> None:
        self.store = store
        self.doc_id = doc_id
        self.tools = NavigationTools(store, doc_id)
        self.meta = self.tools.tree.meta.model_dump()
        self.max_steps = max_steps or get_settings().max_steps

        if planner is None or answerer is None:
            llm = build_chat_llm(temperature=0.0)
            planner = planner or LLMPlanner(llm)
            answerer = answerer or LLMAnswerer(llm)
        self.planner = planner
        self.answerer = answerer
        self.graph = self._build()

    # ------------------------------------------------------------------ nodes
    def _plan(self, state: AgentState) -> dict[str, Any]:
        if state.get("step_count", 0) >= state.get("max_steps", self.max_steps):
            return {
                "pending": PlanAction(
                    action="answer",
                    reason="达到最大步数，基于已有证据回答。",
                ).model_dump()
            }
        try:
            action = self.planner(
                state["question"], state.get("observations", []), self.meta
            )
        except Exception as exc:
            action = PlanAction(
                action="answer",
                reason=f"规划器失败，基于已有证据回答：{type(exc).__name__}",
            )
        action = self._normalise(action, state)
        return {"pending": action.model_dump()}

    def _normalise(self, action: PlanAction, state: AgentState) -> PlanAction:
        """Keep planner output executable even when a model omits arguments.

        A product cannot rely on every model filling every tool argument.  The
        guard below turns an incomplete action into a safe, useful one instead
        of letting the graph crash or repeat itself.
        """

        question = state["question"]
        args = dict(action.args or {})
        action_name = action.action

        if action_name == "search_pages" and not args.get("query"):
            args["query"] = question
        elif action_name == "find_tables" and not args.get("query"):
            args["query"] = question
        elif action_name == "read_section" and not args.get("section_id"):
            action_name, args = "search_pages", {"query": question}
        elif action_name == "read_pages" and not args.get("pages"):
            action_name, args = "search_pages", {"query": question}
        elif action_name == "read_table" and not (
            args.get("table_id") or args.get("page")
        ):
            action_name, args = "find_tables", {"query": question}

        if state.get("step_count", 0) == 0 and action_name not in (
            "list_sections",
            "search_pages",
        ):
            action_name, args = "search_pages", {"query": question}

        trace = state.get("trace", [])
        if trace and action_name != "answer":
            last = trace[-1]
            if last.get("action") == action_name and last.get("args") == args:
                return PlanAction(
                    action="answer",
                    args={},
                    reason="上一步已经做过完全相同的动作，停止重复并基于已有证据回答。",
                )

        return PlanAction(action=action_name, args=args, reason=action.reason)

    def _act(self, state: AgentState) -> dict[str, Any]:
        action = PlanAction.model_validate(state["pending"])
        step = state.get("step_count", 0) + 1
        observations = list(state.get("observations", []))
        trace = list(state.get("trace", []))
        started = time.perf_counter()

        if action.action == "answer":
            final = self._final_answer(state["question"], observations)
            citations = [
                self._validate_citation(item, state["question"]) for item in final.citations
            ]
            citations = self._dedupe(citations)
            sufficient = final.sufficient and bool(citations)
            status = "answered" if sufficient else "insufficient"
            if step > state.get("max_steps", self.max_steps):
                status = "max_steps"
            trace.append(
                TraceStep(
                    step=step,
                    action="answer",
                    reason=action.reason,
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
                "step_count": step,
            }

        result = self.tools.run(action.action, action.args)
        observations.append(
            {
                "step": step,
                "action": action.action,
                "args": action.args,
                "summary": result.summary,
                "pages": result.pages,
            }
        )
        trace.append(
            TraceStep(
                step=step,
                action=action.action,
                args=action.args,
                reason=action.reason,
                summary=result.summary[:300],
                pages=result.pages,
                latency_ms=int((time.perf_counter() - started) * 1000),
            ).model_dump()
        )
        return {
            "observations": observations,
            "trace": trace,
            "step_count": step,
            "pending": {},
        }

    def _final_answer(self, question: str, observations: list[dict]) -> FinalAnswer:
        try:
            return self.answerer(question, observations, self.meta)
        except Exception as exc:
            return FinalAnswer(
                answer=f"生成答案失败：{type(exc).__name__}: {exc}",
                citations=[],
                sufficient=False,
                missing=["final answer"],
            )

    def _validate_citation(self, citation: Citation, question: str) -> Citation:
        quote = citation.quote or self.tools.suggest_quote(citation.page, question)
        result = self.tools.cite(page=citation.page, quote=quote)
        return Citation.model_validate(result.data)

    @staticmethod
    def _dedupe(citations: list[Citation]) -> list[Citation]:
        seen: set[tuple[int, str]] = set()
        unique: list[Citation] = []
        for citation in citations:
            key = (citation.page, citation.quote[:60])
            if key not in seen:
                seen.add(key)
                unique.append(citation)
        return unique

    # ------------------------------------------------------------------- graph
    def _build(self):
        graph = StateGraph(AgentState)
        graph.add_node("planner", self._plan)
        graph.add_node("act", self._act)
        graph.add_edge(START, "planner")
        graph.add_edge("planner", "act")
        graph.add_conditional_edges(
            "act",
            lambda state: "end" if state.get("status") else "planner",
            {"end": END, "planner": "planner"},
        )
        return graph.compile()

    def ask(self, question: str, max_steps: int | None = None) -> AskResult:
        limit = max_steps or self.max_steps
        final_state = self.graph.invoke(
            {
                "question": question,
                "doc_id": self.doc_id,
                "step_count": 0,
                "max_steps": limit,
                "observations": [],
                "trace": [],
                "citations": [],
                "status": "",
            },
            config={"recursion_limit": limit * 3 + 5},
        )
        status = final_state.get("status") or "error"
        return AskResult(
            question=question,
            doc_id=self.doc_id,
            answer=final_state.get("answer", ""),
            citations=[Citation.model_validate(item) for item in final_state.get("citations", [])],
            trace=[TraceStep.model_validate(item) for item in final_state.get("trace", [])],
            status=status,  # type: ignore[arg-type]
            steps=final_state.get("step_count", 0),
        )
