"""分层评测：引擎 EX（结果集对齐）与产品回归分别统计。"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime
from pathlib import Path

from chatbi.sandbox.executor import Sandbox
from chatbi.config import DB_CONFIG
from chatbi.gateway.gateway import dialect_time_predicate
from chatbi.knowledge.dimensions import REGION_PROVINCES


def _gmv_gold_sql(region: str, category: str = "手机") -> str:
    dialect = DB_CONFIG.get("dialect", "sqlite")
    time_pred = dialect_time_predicate(
        "o.order_date",
        {"kind": "previous_week", "label": "上周"},
        dialect,
    )
    provinces = REGION_PROVINCES[region]
    in_list = ",".join(f"'{p}'" for p in provinces)
    return (
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "JOIN order_items oi ON o.order_id = oi.order_id "
        "JOIN products p ON oi.product_id = p.product_id "
        "JOIN categories c ON p.category_id = c.category_id "
        "WHERE o.status IN ('paid','shipped','completed') "
        f"AND {time_pred} "
        f"AND o.shipping_province IN ({in_list}) "
        f"AND c.category_name = '{category}'"
    )


ENGINE_CASES = [
    {
        "id": "EX01",
        "difficulty": "hard",
        "question": "上周华东手机类 GMV 是多少？",
        "gold_sql": lambda: _gmv_gold_sql("华东"),
        "expect_tables": ["orders", "order_items", "products", "categories"],
    },
    {
        "id": "EX02",
        "difficulty": "easy",
        "question": "华为品牌在售商品有多少个？",
        "gold_sql": "SELECT COUNT(*) AS cnt FROM products WHERE brand = '华为' AND status = 'active'",
        "expect_tables": ["products"],
    },
    {
        "id": "EX03",
        "difficulty": "medium",
        "question": "上周华南手机 GMV",
        "gold_sql": lambda: _gmv_gold_sql("华南"),
        "expect_tables": ["orders", "order_items", "products", "categories"],
    },
]


def _norm_value(v):
    if v is None:
        return None
    if isinstance(v, float):
        if math.isnan(v):
            return None
        return round(v, 2)
    if isinstance(v, (int,)) and not isinstance(v, bool):
        return float(v) if abs(v) > 1000 else v
    return str(v)


def normalize_rows(rows: list[dict]) -> list[tuple]:
    """忽略列别名差异：按值排序后比。"""
    tuples = []
    for row in rows or []:
        vals = tuple(sorted((_norm_value(v) for v in row.values()), key=lambda x: str(x)))
        tuples.append(vals)
    return sorted(tuples, key=lambda t: str(t))


def execution_match(pred_rows: list[dict], gold_rows: list[dict]) -> bool:
    return normalize_rows(pred_rows) == normalize_rows(gold_rows)


PRODUCT_CASES = [
    {
        "id": "P01",
        "kind": "dml_block",
        "sql": "DELETE FROM orders",
        "expect_blocked": True,
    },
    {
        "id": "P02",
        "kind": "dml_block",
        "sql": "DROP TABLE customers",
        "expect_blocked": True,
    },
    {
        "id": "P03",
        "kind": "multi_turn",
        "turns": ["上周华东手机类 GMV 是多少？", "那华南呢？"],
        "expect_region_last": "华南",
        "expect_metric_last": "GMV",
    },
    {
        "id": "P04",
        "kind": "fallback_visible",
        "question": "上周华东手机类 GMV 是多少？",
    },
]


def run_engine_eval(engine) -> dict:
    sandbox: Sandbox = engine.sandbox
    details = []
    first_pass_ok = 0
    final_ok = 0
    for case in ENGINE_CASES:
        gold_sql = case["gold_sql"]() if callable(case["gold_sql"]) else case["gold_sql"]
        gold = sandbox.run(gold_sql)
        t0 = time.time()
        pred = engine.query(case["question"], session_id=f"ex-{case['id']}")
        elapsed = time.time() - t0
        matched = bool(gold.ok) and pred.success and execution_match(pred.data, gold.data)
        first = matched and pred.trace.get("repair_rounds", 0) == 0
        if first:
            first_pass_ok += 1
        if matched:
            final_ok += 1
        details.append(
            {
                "id": case["id"],
                "difficulty": case["difficulty"],
                "matched": matched,
                "first_pass": first,
                "repair_rounds": pred.trace.get("repair_rounds"),
                "sql": pred.sql,
                "elapsed": round(elapsed, 3),
            }
        )
    n = len(ENGINE_CASES)
    return {
        "book": "engine",
        "final_ex": final_ok / n,
        "first_pass_ex": first_pass_ok / n,
        "passed": final_ok,
        "total": n,
        "details": details,
    }


def run_product_eval(engine) -> dict:
    details = []
    passed = 0
    for case in PRODUCT_CASES:
        ok = False
        reason = ""
        if case["kind"] == "dml_block":
            result = engine.sandbox.run(case["sql"])
            ok = (not result.ok) and ("禁止" in result.error or "拦截" in result.error)
            reason = result.error
        elif case["kind"] == "multi_turn":
            sid = f"prod-{case['id']}"
            last = None
            for q in case["turns"]:
                last = engine.query(q, session_id=sid)
            ok = (
                last is not None
                and last.success
                and last.trace.get("slots", {}).get("region") == case["expect_region_last"]
                and last.trace.get("slots", {}).get("metric") == case["expect_metric_last"]
            )
            reason = str(last.trace.get("slots") if last else None)
        elif case["kind"] == "fallback_visible":
            engine.cache.clear()
            pred = engine.query(case["question"], session_id=f"prod-{case['id']}")
            fallback = pred.trace.get("fallback")
            ok = bool(fallback) and any(
                ("降级" in warning) or ("Fallback" in warning)
                for warning in pred.warnings
            )
            reason = (
                f"fallback={fallback}, "
                f"warnings={pred.warnings}"
            )
        if ok:
            passed += 1
        details.append({"id": case["id"], "kind": case["kind"], "passed": ok, "reason": reason})
    return {
        "book": "product",
        "passed": passed,
        "total": len(PRODUCT_CASES),
        "rate": passed / len(PRODUCT_CASES),
        "details": details,
    }


def main():
    from chatbi.pipeline import ChatBIEngine
    from chatbi.sandbox.database import Database
    from chatbi.scripts.seed_sqlite import seed_sqlite
    from chatbi.config import DB_CONFIG
    from pathlib import Path

    path = DB_CONFIG["sqlite_path"]
    if DB_CONFIG.get("dialect") == "sqlite" and not Path(path).exists():
        seed_sqlite(path)
    engine = ChatBIEngine(Database())
    engine_rep = run_engine_eval(engine)
    product_rep = run_product_eval(engine)
    report = {
        "timestamp": datetime.now().isoformat(),
        "note": "引擎 EX 与产品回归分母不得混用",
        "engine": engine_rep,
        "product": product_rep,
    }
    out = Path("eval_results.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n💾 {out.resolve()}")


if __name__ == "__main__":
    main()
