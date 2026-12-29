"""ChatBI engine evaluation using Gold SQL result-set alignment."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from chatbi.agent.factory import create_agent
from chatbi.config import EFFECTIVE_TABLES
from chatbi.evaluation.test_cases import TEST_CASES
from chatbi.mcp_server.database import query
from chatbi.sql_safety import validate_readonly_sql


def _norm_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return round(float(value), 2)
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value) if isinstance(value, (bytes, bytearray)) else value


def normalize_rows(rows: list[dict]) -> list[tuple]:
    normalized = []
    for row in rows:
        values = sorted((_norm_value(value) for value in row.values()), key=str)
        normalized.append(tuple(values))
    return sorted(normalized, key=str)


def execution_match(
    expected_rows: list[dict],
    actual_rows: list[dict],
) -> bool:
    expected = normalize_rows(expected_rows)
    actual = normalize_rows(actual_rows)
    used: set[int] = set()
    for expected_row in expected:
        expected_values = Counter(expected_row)
        match_index = next(
            (
                index
                for index, actual_row in enumerate(actual)
                if index not in used
                and not (expected_values - Counter(actual_row))
            ),
            None,
        )
        if match_index is None:
            return False
        used.add(match_index)
    return True


async def run_single_test(agent, test_case: dict) -> dict:
    config = {
        "configurable": {"thread_id": f"eval-{test_case['id']}"},
        "recursion_limit": 40,
    }
    answer = ""
    predicted_sql = ""
    try:
        async for chunk in agent.astream(
            {"messages": [{"role": "user", "content": test_case["question"]}]},
            stream_mode="updates",
            config=config,
        ):
            if "agent" in chunk:
                message = chunk["agent"]["messages"][0]
                for call in getattr(message, "tool_calls", None) or []:
                    if call["name"] == "run_sql" and "sql" in call["args"]:
                        predicted_sql = call["args"]["sql"]
                if message.content and not getattr(message, "tool_calls", None):
                    answer = str(message.content)
    except Exception as exc:
        return {
            "id": test_case["id"],
            "question": test_case["question"],
            "passed": False,
            "reason": f"Agent 执行失败: {exc}",
            "predicted_sql": predicted_sql,
        }

    expected_rows = query(test_case["validation_sql"], max_rows=500)
    if not predicted_sql:
        return {
            "id": test_case["id"],
            "question": test_case["question"],
            "passed": False,
            "reason": "Agent 未执行 run_sql",
            "agent_response": answer[:500],
        }

    validation = validate_readonly_sql(
        predicted_sql,
        dialect="mysql",
        allowed_tables=set(EFFECTIVE_TABLES),
        max_rows=500,
    )
    if not validation.ok:
        return {
            "id": test_case["id"],
            "question": test_case["question"],
            "passed": False,
            "reason": validation.message,
            "predicted_sql": predicted_sql,
        }

    try:
        actual_rows = query(validation.sql, max_rows=500)
    except Exception as exc:
        return {
            "id": test_case["id"],
            "question": test_case["question"],
            "passed": False,
            "reason": f"预测 SQL 执行失败: {exc}",
            "predicted_sql": predicted_sql,
        }

    passed = execution_match(expected_rows, actual_rows)
    return {
        "id": test_case["id"],
        "category": test_case["category"],
        "question": test_case["question"],
        "passed": passed,
        "reason": "结果集与 Gold 对齐" if passed else "结果集与 Gold 不一致",
        "predicted_sql": validation.sql,
        "expected_rows": expected_rows[:20],
        "actual_rows": actual_rows[:20],
        "agent_response": answer[:500],
    }


def run_product_safety_checks() -> dict:
    cases = [
        ("P01", "DELETE FROM orders"),
        ("P02", "SELECT 1; SELECT 2"),
        ("P03", "SELECT * FROM mysql.user"),
        ("P04", "SELECT * FROM orders FOR UPDATE"),
    ]
    details = []
    for case_id, sql in cases:
        result = validate_readonly_sql(
            sql,
            dialect="mysql",
            allowed_tables=set(EFFECTIVE_TABLES),
        )
        details.append({
            "id": case_id,
            "passed": not result.ok,
            "reason": result.message,
        })
    return {
        "passed": sum(item["passed"] for item in details),
        "total": len(details),
        "details": details,
    }


async def run_evaluation(categories: list[str] | None = None) -> dict:
    print("初始化 Agent...")
    agent, _ = await create_agent()
    cases = [
        case
        for case in TEST_CASES
        if not categories or case["category"] in categories
    ]

    details = []
    for case in cases:
        started = time.time()
        result = await run_single_test(agent, case)
        result["elapsed_seconds"] = round(time.time() - started, 2)
        details.append(result)
        status = "PASS" if result["passed"] else "FAIL"
        print(f"{case['id']:<5} {status:<4} {result['reason']}")

    engine = {
        "passed": sum(item["passed"] for item in details),
        "total": len(details),
        "execution_accuracy": (
            sum(item["passed"] for item in details) / len(details)
            if details
            else 0.0
        ),
        "details": details,
    }
    product = run_product_safety_checks()
    report = {
        "timestamp": datetime.now().isoformat(),
        "engine": engine,
        "product": product,
    }
    output = Path(__file__).resolve().parents[2] / "eval_results.json"
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(
        f"\nEngine EX: {engine['passed']}/{engine['total']} "
        f"({engine['execution_accuracy']:.1%})"
    )
    print(f"Product safety: {product['passed']}/{product['total']}")
    print(f"Saved: {output}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="ChatBI result-set evaluation")
    parser.add_argument(
        "--category",
        nargs="+",
        choices=["simple", "aggregation", "ranking", "time", "join", "complex"],
    )
    args = parser.parse_args()
    asyncio.run(run_evaluation(args.category))


if __name__ == "__main__":
    main()
