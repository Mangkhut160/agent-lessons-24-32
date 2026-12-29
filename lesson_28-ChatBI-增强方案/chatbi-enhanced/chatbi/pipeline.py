"""在线主链路编排：入口 → 缓存 → 检索 → 压缩血缘 → Planner → Coder → 沙盒 → 返回。"""

from __future__ import annotations

import uuid
import threading
from dataclasses import dataclass

from chatbi.agent.coder import Coder
from chatbi.agent.graph import build_graph, ChatBIState
from chatbi.agent.planner import Planner
from chatbi.config import FEATURE_FLAGS, SANDBOX_CONFIG
from chatbi.gateway.gateway import (
    SessionStore,
    SemanticCache,
    extract_slots,
    merge_slots,
    apply_slots_to_question,
)
from chatbi.retrieval.retriever import KnowledgeIndex, Retriever, load_db_distinct_values
from chatbi.sandbox.database import Database
from chatbi.sandbox.executor import Sandbox
from chatbi.schema.compress import compress_schema


@dataclass
class QueryResult:
    data: list[dict]
    sql: str | None
    warnings: list[str]
    trace_id: str
    session_id: str
    trace: dict
    success: bool
    error: str = ""

    def as_dict(self) -> dict:
        return {
            "data": self.data,
            "sql": self.sql,
            "warnings": self.warnings,
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "trace": self.trace,
            "success": self.success,
            "error": self.error,
        }


class ChatBIEngine:
    def __init__(
        self,
        db: Database | None = None,
        index: KnowledgeIndex | None = None,
        load_db_values: bool = True,
    ):
        self.db = db or Database()
        self.sandbox = Sandbox(self.db)
        self.sessions = SessionStore()
        self.cache = SemanticCache()
        self.index = index or KnowledgeIndex()
        if not self.index._built:
            self.index.build()
        if load_db_values:
            try:
                extra = load_db_distinct_values(self.db)
                if extra:
                    self.index.ingest_db_values(extra)
            except Exception:
                pass
        self.retriever = Retriever(self.index)
        self.planner = Planner()
        self.coder = Coder()
        self.max_repair = SANDBOX_CONFIG["max_repair_rounds"]
        self.graph = build_graph(self)
        self._schema_cache: dict[tuple, dict] = {}
        self._schema_cache_lock = threading.RLock()

    def query(self, question: str, session_id: str | None = None) -> QueryResult:
        question = (question or "").strip()
        if not question:
            return QueryResult(
                data=[],
                sql=None,
                warnings=[],
                trace_id=str(uuid.uuid4()),
                session_id=session_id or "",
                trace={},
                success=False,
                error="问题为空",
            )
        session = self.sessions.get(session_id)
        current_slots = extract_slots(question)
        slots = merge_slots(session.slots, current_slots)
        enriched = apply_slots_to_question(question, slots)
        trace_id = str(uuid.uuid4())

        cache_res = self.cache.lookup(enriched, slots)
        init: ChatBIState = {
            "question": question,
            "enriched_question": enriched,
            "session_id": session.session_id,
            "trace_id": trace_id,
            "slots": slots,
            "cache_hit": bool(cache_res),
            "cached_sql": (cache_res or {}).get("sql", ""),
            "error_history": [],
            "repair_round": 0,
            "warnings": [],
            "success": False,
            "first_pass": True,
        }
        final = self.graph.invoke(init, {"recursion_limit": 16})

        warnings = list(final.get("warnings") or [])
        if final.get("fallback"):
            warnings.append("本次为降级计划（Fallback）")
        if final.get("repair_round", 0) > 0 and final.get("success"):
            warnings.append(f"曾经自动修复 {final['repair_round']} 轮")
        if final.get("cache_hit") and final.get("success"):
            warnings.append("命中语义缓存模板")

        session.slots = slots
        session.history.append({"question": question, "sql": final.get("current_sql")})
        session.traces.append(final.get("trace_id"))

        first_pass = int(final.get("repair_round") or 0) == 0
        if final.get("fallback"):
            from chatbi.config import LLM_MODE

            # mock 的 Fallback 就是主路径，允许入缓存；live 降级结果不入
            if LLM_MODE != "mock":
                first_pass = False
        if final.get("success") and not final.get("cache_hit"):
            self.cache.admit(enriched, slots, final.get("current_sql") or "", first_pass)

        trace = {
            "tables": final.get("tables_used") or [],
            "fallback": bool(final.get("fallback")),
            "repair_rounds": final.get("repair_round", 0),
            "candidate_count": len(final.get("sql_candidates") or []),
            "schema_mode": (final.get("schema_context") or {}).get("mode"),
            "cache_hit": bool(final.get("cache_hit") and final.get("success")),
            "slots": {
                k: slots.get(k)
                for k in (
                    "time",
                    "region",
                    "province",
                    "category",
                    "brand",
                    "payment",
                    "metric",
                    "dimensions",
                )
                if slots.get(k)
            },
            "allowed_tables": (final.get("schema_context") or {}).get("tables", []),
        }
        return QueryResult(
            data=final.get("data") or [],
            sql=final.get("current_sql"),
            warnings=warnings,
            trace_id=trace_id,
            session_id=session.session_id,
            trace=trace,
            success=bool(final.get("success")),
            error=final.get("error") or "",
        )

    # ----- graph nodes -----

    def node_retrieve(self, state: ChatBIState) -> dict:
        bundle = self.retriever.retrieve(state["enriched_question"])
        bundle = self.retriever.boost_from_knowledge(bundle, state.get("slots") or {})
        out = {
            "retrieval": bundle,
            "cache_hit": False,
            "cached_sql": "",
        }
        # 缓存填槽失败后重走检索：不占用 Coder 修复轮次，也不把缓存 SQL 当 error_history
        if not state.get("plan"):
            out["repair_round"] = 0
            out["error_history"] = []
            out["warnings"] = []
        return out

    def node_schema(self, state: ChatBIState) -> dict:
        bundle = state["retrieval"]
        tables = tuple(sorted(bundle.table_names))
        prune_columns = FEATURE_FLAGS["schema_column_pruning"]
        columns = tuple(
            sorted(
                (table, tuple(sorted(columns)))
                for table, columns in bundle.target_columns.items()
            )
        ) if prune_columns else ()
        cache_key = (prune_columns, tables, columns)
        with self._schema_cache_lock:
            schema_context = self._schema_cache.get(cache_key)
        if schema_context is None:
            schema_context = compress_schema(
                list(tables),
                {
                    table: list(table_columns)
                    for table, table_columns in columns
                },
                prune_columns=prune_columns,
            )
            with self._schema_cache_lock:
                self._schema_cache[cache_key] = schema_context
        return {
            "schema_context": schema_context,
            "tables_used": schema_context["tables"],
        }

    def node_planner(self, state: ChatBIState) -> dict:
        plan = self.planner.plan(
            state["enriched_question"],
            state["schema_context"],
            state["retrieval"],
            state.get("slots") or {},
        )
        return {"plan": plan, "fallback": bool(plan.get("fallback"))}

    def node_coder(self, state: ChatBIState) -> dict:
        bundle = state["retrieval"]
        low_confidence = bool(state.get("fallback")) or not getattr(
            bundle,
            "metrics",
            [],
        )
        candidates = self.coder.generate(
            state["enriched_question"],
            state["plan"],
            state["schema_context"],
            bundle,
            error_history=state.get("error_history") or [],
            low_confidence=low_confidence,
        )
        return {
            "sql_candidates": candidates,
            "current_sql": candidates[0] if candidates else "",
        }

    def node_fill_cache(self, state: ChatBIState) -> dict:
        return {
            "sql_candidates": [state["cached_sql"]],
            "current_sql": state["cached_sql"],
            "first_pass": True,
        }

    def node_sandbox(self, state: ChatBIState) -> dict:
        warnings = list(state.get("warnings") or [])
        history = list(state.get("error_history") or [])
        candidates = state.get("sql_candidates") or [state.get("current_sql")]
        last_error = ""
        last_sql = state.get("current_sql") or ""
        allowed_tables = set((state.get("schema_context") or {}).get("tables") or [])

        runnable = []
        for sql in candidates:
            if not sql:
                continue
            result = self.sandbox.run(
                sql,
                allowed_tables=allowed_tables or None,
            )
            warnings.extend(result.warnings)
            if result.ok:
                runnable.append(result)
            else:
                history.append({"sql": result.sql, "error": result.error})
                last_error = result.error
                last_sql = result.sql

        if runnable:
            # 多候选：能跑通优先；多条都通取第一条（可后续加一致性）
            chosen = runnable[0]
            return {
                "success": True,
                "data": chosen.data,
                "current_sql": chosen.sql,
                "warnings": warnings,
                "error_history": history,
                "error": "",
            }

        round_n = int(state.get("repair_round") or 0) + 1
        return {
            "success": False,
            "data": [],
            "current_sql": last_sql,
            "error": last_error or "SQL 执行失败",
            "error_history": history,
            "repair_round": round_n,
            "warnings": warnings,
            "cache_hit": False,
        }


_ENGINE: ChatBIEngine | None = None
_ENGINE_LOCK = threading.Lock()


def get_engine() -> ChatBIEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = ChatBIEngine()
        return _ENGINE


def reset_engine() -> None:
    global _ENGINE
    with _ENGINE_LOCK:
        _ENGINE = None
