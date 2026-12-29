"""LangGraph 双 Agent 状态机：Planner 只出计划，Coder 写/修 SQL，沙盒闭环 ≤3 轮。"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class ChatBIState(TypedDict, total=False):
    question: str
    enriched_question: str
    session_id: str
    trace_id: str
    slots: dict
    cache_hit: bool
    cached_sql: str
    retrieval: Any
    schema_context: dict
    plan: dict
    fallback: bool
    sql_candidates: list
    current_sql: str
    error_history: list
    repair_round: int
    data: list
    warnings: list
    success: bool
    error: str
    tables_used: list
    first_pass: bool


def build_graph(engine):
    graph = StateGraph(ChatBIState)

    graph.add_node("retrieve", engine.node_retrieve)
    graph.add_node("schema", engine.node_schema)
    graph.add_node("planner", engine.node_planner)
    graph.add_node("coder", engine.node_coder)
    graph.add_node("sandbox", engine.node_sandbox)
    graph.add_node("fill_cache", engine.node_fill_cache)

    def after_gateway(state: ChatBIState) -> str:
        if state.get("cache_hit") and state.get("cached_sql"):
            return "fill_cache"
        return "retrieve"

    graph.add_conditional_edges(
        START,
        after_gateway,
        {"fill_cache": "fill_cache", "retrieve": "retrieve"},
    )
    graph.add_edge("fill_cache", "sandbox")
    graph.add_edge("retrieve", "schema")
    graph.add_edge("schema", "planner")
    graph.add_edge("planner", "coder")
    graph.add_edge("coder", "sandbox")

    def after_sandbox(state: ChatBIState) -> str:
        if state.get("success"):
            return END
        if state.get("repair_round", 0) >= engine.max_repair:
            return END
        # 缓存短路没有 plan/schema；失败必须重走检索，不能直接进 Coder
        if not state.get("plan"):
            return "retrieve"
        # mock 启发式不会看 error_history，再修也是同一条 SQL
        if getattr(getattr(engine, "coder", None), "llm", None) is not None:
            if getattr(engine.coder.llm, "mode", None) == "mock":
                return END
        return "coder"

    graph.add_conditional_edges("sandbox", after_sandbox, {END: END, "retrieve": "retrieve", "coder": "coder"})
    return graph.compile()
