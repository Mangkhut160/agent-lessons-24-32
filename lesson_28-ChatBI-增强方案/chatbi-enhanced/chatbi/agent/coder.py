"""Coder：按计划写 SQL；默认 N=1；修复轮带完整 error_history。"""

from __future__ import annotations

import re

from chatbi.agent.llm import LLMClient
from chatbi.agent.prompts import (
    CODER_SYSTEM,
    CODER_REPAIR_HINT,
    format_entities,
    format_fewshots,
    format_error_history,
)
from chatbi.config import CODER_CONFIG, FEATURE_FLAGS, DB_CONFIG
from chatbi.gateway.gateway import dialect_time_predicate, sql_string_literal
from chatbi.knowledge.metrics import find_metric_by_name


_SQL_BLOCK = re.compile(r"```sql\s*(.*?)```", re.I | re.S)
_SELECT = re.compile(r"((?:WITH\b[\s\S]+?)?SELECT\b[\s\S]+)", re.I)


def extract_sql(text: str) -> str:
    if not text:
        return ""
    m = _SQL_BLOCK.search(text)
    if m:
        return m.group(1).strip().rstrip(";")
    m = _SELECT.search(text)
    if m:
        sql = m.group(1).strip()
        sql = sql.split(";")[0].strip()
        return sql
    return text.strip().rstrip(";")


_IDENT = re.compile(r"^[A-Za-z_][\w.]*$")


def _safe_idents(items: list) -> list[str]:
    out = []
    for item in items or []:
        token = str(item).strip()
        if _IDENT.match(token):
            out.append(token)
    return out


def heuristic_sql(plan: dict, dialect: str | None = None) -> str:
    """规则写手：覆盖方案示例中的 GMV / 计数 / 退款等主路径，保证 Demo 可跑。"""
    dialect = dialect or DB_CONFIG.get("dialect", "sqlite")
    metric = find_metric_by_name(plan.get("metric") or "GMV")
    hint = (metric or {}).get("sql_hint") or {}
    alias = hint.get("alias", "value")
    expr = hint.get("expr", "COUNT(*)")
    tables = set(plan.get("tables") or [])
    filters = plan.get("filters") or []

    def _raw_status():
        for f in filters:
            if f.get("op") == "RAW":
                return f["value"]
        return hint.get("status_filter")

    where = []
    status = _raw_status()
    if status:
        where.append(status)

    need_category = any(f.get("column") == "categories.category_name" for f in filters)
    need_brand = any(f.get("column") == "products.brand" for f in filters)
    need_payment = any(str(f.get("column", "")).startswith("payments.") for f in filters)
    group_items = plan.get("group_by") or []
    need_category_group = any(
        str(item) in {"c.category_name", "categories.category_name"}
        for item in group_items
    )
    need_brand_group = any(
        str(item) in {"p.brand", "products.brand"}
        for item in group_items
    )
    need_payment_group = any(
        str(item) in {"pay.payment_method", "payments.payment_method"}
        for item in group_items
    )
    need_items = (
        "order_items" in tables
        or "oi.subtotal" in expr
        or need_category
        or need_category_group
    )
    need_products = (
        need_category
        or need_brand
        or need_category_group
        or need_brand_group
        or "products" in tables
    )
    need_categories = (
        need_category
        or need_category_group
        or "categories" in tables
    )
    need_orders = "orders" in tables or "o.status" in (status or "") or any(
        str(f.get("column", "")).startswith("orders.") for f in filters
    )
    need_payments = (
        need_payment
        or need_payment_group
        or "payments" in tables
        or "pay." in (status or "")
    )

    for f in filters:
        col = f.get("column")
        op = f.get("op")
        val = f.get("value")
        if op == "RAW" or col == "_status":
            continue
        if op == "TIME":
            if str(col).startswith("payments.") or "payment_date" in str(col):
                time_col = "pay.payment_date"
            elif need_orders:
                time_col = "o.order_date"
            else:
                time_col = col
            where.append(dialect_time_predicate(time_col, val, dialect))
            continue
        if op == "IN" and isinstance(val, (list, tuple)):
            literals = ",".join(sql_string_literal(v) for v in val)
            mapped = {
                "orders.shipping_province": "o.shipping_province",
            }.get(col, col)
            where.append(f"{mapped} IN ({literals})")
            continue
        if op == "=":
            mapped = {
                "categories.category_name": "c.category_name",
                "products.brand": "p.brand",
                "payments.payment_method": "pay.payment_method",
            }.get(col, col)
            where.append(f"{mapped} = {sql_string_literal(val)}")

    if need_items and need_orders:
        from_sql = "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id"
        if need_products:
            from_sql += " JOIN products p ON oi.product_id = p.product_id"
        if need_categories:
            from_sql += " JOIN categories c ON p.category_id = c.category_id"
        if need_payments:
            from_sql += " JOIN payments pay ON o.order_id = pay.order_id"
    elif need_payments:
        from_sql = "FROM payments pay"
        if need_orders:
            from_sql += " JOIN orders o ON pay.order_id = o.order_id"
        expr = hint.get("expr", expr)
        alias = hint.get("alias", alias)
    elif "products" in tables and not need_orders:
        from_sql = "FROM products p"
        if need_categories:
            from_sql += " JOIN categories c ON p.category_id = c.category_id"
    elif "orders" in tables:
        from_sql = "FROM orders o"
        if need_payments:
            from_sql += " JOIN payments pay ON o.order_id = pay.order_id"
    else:
        main = next(iter(tables), "orders")
        from_sql = f"FROM {main}"

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    group = _safe_idents(group_items)
    group_sql = f" GROUP BY {', '.join(group)}" if group else ""
    order = _safe_idents(plan.get("order_by") or [])
    order_sql = f" ORDER BY {', '.join(order)}" if order else ""
    select_parts = [*group, f"{expr} AS {alias}"]
    return (
        f"SELECT {', '.join(select_parts)} "
        f"{from_sql}{where_sql}{group_sql}{order_sql}"
    )


class Coder:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient("coder")

    def generate(
        self,
        question: str,
        plan: dict,
        schema_context: dict,
        bundle,
        error_history: list[dict] | None = None,
        n: int | None = None,
        low_confidence: bool = False,
    ) -> list[str]:
        n = n or CODER_CONFIG["default_n"]
        plan = plan or {}
        schema_context = schema_context or {"ddl": ""}
        if FEATURE_FLAGS["multi_candidate"] and (low_confidence or plan.get("hard")):
            n = CODER_CONFIG["hard_n"]
        n = max(1, n)

        candidates = []
        if self.llm.mode == "mock":
            candidates.append(heuristic_sql(plan))
            return candidates

        user = self._build_user(question, plan, schema_context, bundle, error_history)
        for _ in range(n):
            try:
                text = self.llm.chat(CODER_SYSTEM, user)
                sql = extract_sql(text)
                if sql:
                    candidates.append(sql)
            except Exception:
                break
        if not candidates:
            candidates.append(heuristic_sql(plan))
        # 去重保序
        uniq = []
        for s in candidates:
            if s not in uniq:
                uniq.append(s)
        return uniq

    def _build_user(self, question, plan, schema_context, bundle, error_history) -> str:
        import json

        dialect = DB_CONFIG.get("dialect", "sqlite")
        parts = [
            f"用户问题：{question}",
            f"SQL 方言：{dialect}（sqlite 用 DATE('now', 'localtime', ...)；mysql 用 DATE_ADD/CURDATE，不要抄错方言的日期函数）",
            f"执行计划：{json.dumps(plan, ensure_ascii=False, default=str)}",
            f"选中表 Schema：\n{schema_context['ddl']}",
            f"维度对齐：\n{format_entities(getattr(bundle, 'entities', None) or [])}",
        ]
        fs = format_fewshots(getattr(bundle, "fewshots", None) or [])
        if fs:
            parts.append(fs)
        if error_history:
            parts.append(
                CODER_REPAIR_HINT.format(error_history=format_error_history(error_history))
            )
        return "\n\n".join(parts)
