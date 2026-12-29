"""Planner：单次调用只出计划；失败则启发式 Fallback 并打标。"""

from __future__ import annotations

import json
import re

from chatbi.agent.llm import LLMClient
from chatbi.agent.prompts import PLANNER_SYSTEM, format_entities, format_metrics
from chatbi.gateway.gateway import extract_slots
from chatbi.knowledge.metrics import find_metric_by_name, METRICS
from chatbi.knowledge.dimensions import REGION_PROVINCES, CATEGORY_ALIASES


def _parse_plan(text: str) -> dict | None:
    if not text:
        return None
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if "tables" not in data:
        return None
    return data


def _ground_tables(
    plan: dict,
    allowed: list[str],
    fallback_to_allowed: bool = True,
) -> dict:
    allowed_set = set(allowed)
    plan["tables"] = [t for t in plan.get("tables") or [] if t in allowed_set]
    if not plan["tables"]:
        if fallback_to_allowed:
            plan["tables"] = list(allowed)
        else:
            raise ValueError("Planner 计划中没有合法表名")
    return plan


def _align_category(slots: dict, bundle) -> str | None:
    """用户提到品类才过滤；库内规范值优先于抽槽别名（Demo 手机 / 原库电子产品）。"""
    slot = (slots or {}).get("category")
    if not slot:
        return None
    mapped = CATEGORY_ALIASES.get(slot, slot)
    db_canons: list[str] = []
    for hit in getattr(bundle, "entities", []) or []:
        meta = hit.metadata if hasattr(hit, "metadata") else {}
        if meta.get("column") != "category_name" and meta.get("kind") != "category":
            continue
        canon = meta.get("canonical") or meta.get("text")
        if not canon:
            continue
        if meta.get("kind") == "db_value" or (
            meta.get("column") == "category_name" and meta.get("kind") != "category"
        ):
            db_canons.append(str(canon))
        if str(canon) in (slot, mapped) and meta.get("kind") == "db_value":
            return str(canon)
    if mapped in db_canons:
        return mapped
    if slot in db_canons:
        return slot
    return mapped


def fallback_plan(question: str, allowed_tables: list[str], bundle, slots: dict) -> dict:
    """保底下场：用检索材料拼一份降级计划，准确率预期低，必须 fallback=true。"""
    slots = slots or extract_slots(question)
    metric_name = slots.get("metric")
    if not metric_name and bundle.metrics:
        metric_name = bundle.metrics[0].metadata.get("name")
    metric = find_metric_by_name(metric_name or "GMV") or METRICS[0]
    hint = metric.get("sql_hint") or {}
    tables = list(hint.get("main_tables") or [])
    category_val = _align_category(slots, bundle)
    if category_val:
        tables.extend(hint.get("join_tables_for_category") or [])
    if slots.get("brand"):
        tables.extend(hint.get("join_tables_for_brand") or [])
    if slots.get("payment"):
        tables.extend(hint.get("join_tables_for_payment") or ["payments"])
    if slots.get("region"):
        tables.extend(hint.get("join_tables_for_region") or [])
        if "orders" not in tables:
            tables.append("orders")
    tables = [t for t in tables if t in allowed_tables] or list(allowed_tables)

    filters = []
    if slots.get("region") and "orders" in tables:
        filters.append(
            {
                "column": "orders.shipping_province",
                "op": "IN",
                "value": slots.get("region_values") or REGION_PROVINCES.get(slots["region"], []),
                "note": f"地区={slots['region']}",
            }
        )
    if category_val:
        filters.append(
            {
                "column": "categories.category_name",
                "op": "=",
                "value": category_val,
                "note": "品类对齐",
            }
        )
    if slots.get("brand"):
        filters.append(
            {
                "column": "products.brand",
                "op": "=",
                "value": slots["brand"],
                "note": "品牌对齐",
            }
        )
    if slots.get("payment"):
        filters.append(
            {
                "column": "payments.payment_method",
                "op": "=",
                "value": slots["payment"],
                "note": "支付方式对齐",
            }
        )
    if slots.get("time_spec") and metric["name"] != "在售商品数":
        time_column = "payments.payment_date" if metric["name"] == "退款金额" else "orders.order_date"
        filters.append(
            {
                "column": time_column,
                "op": "TIME",
                "value": slots["time_spec"],
                "note": slots.get("time"),
            }
        )
    if hint.get("status_filter"):
        filters.append(
            {
                "column": "_status",
                "op": "RAW",
                "value": hint["status_filter"],
                "note": "口径状态",
            }
        )
    group_by = []
    dimensions = set((slots or {}).get("dimensions") or [])
    if "category" in dimensions:
        group_by.append("c.category_name")
    if "brand" in dimensions:
        group_by.append("p.brand")
    if "payment" in dimensions:
        group_by.append("pay.payment_method")
    if "province" in dimensions:
        group_by.append("o.shipping_province")

    return {
        "rewrite": question,
        "metric": metric["name"],
        "tables": tables,
        "filters": filters,
        "aggregations": [{"expr": hint.get("expr", "COUNT(*)"), "alias": hint.get("alias", "value")}],
        "group_by": group_by,
        "order_by": [],
        "limit": None,
        "notes": metric.get("definition", ""),
        "fallback": True,
    }


class Planner:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient("planner")

    def plan(self, question: str, schema_context: dict, bundle, slots: dict) -> dict:
        allowed = schema_context["tables"]
        user = (
            f"用户问题：{question}\n\n"
            f"选中表 Schema：\n{schema_context['ddl']}\n\n"
            f"口径说明：\n{format_metrics(bundle.metrics)}\n\n"
            f"维度对齐：\n{format_entities(bundle.entities)}\n\n"
            f"已抽取槽位：{json.dumps(slots, ensure_ascii=False, default=str)}"
        )
        if self.llm.mode == "mock":
            plan = fallback_plan(question, allowed, bundle, slots)
            plan["fallback"] = True
            return _ground_tables(plan, allowed)
        try:
            text = self.llm.chat(PLANNER_SYSTEM, user)
            parsed = _parse_plan(text)
            if not parsed:
                plan = fallback_plan(question, allowed, bundle, slots)
                plan["fallback"] = True
                return _ground_tables(plan, allowed)
            parsed["fallback"] = False
            return _ground_tables(
                parsed,
                allowed,
                fallback_to_allowed=False,
            )
        except Exception:
            plan = fallback_plan(question, allowed, bundle, slots)
            plan["fallback"] = True
            return _ground_tables(plan, allowed)
