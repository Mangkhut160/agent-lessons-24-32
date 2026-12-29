"""GRPO Reward：R = R_format × (R_exec + λ × R_quality − R_penalty)。"""

from __future__ import annotations

import re

from chatbi.evaluation.runner import execution_match, normalize_rows
from chatbi.sandbox.executor import SqlValidator, Sandbox

THINK_RE = re.compile(r"<think>(.*?)</think>", re.S | re.I)
SQL_RE = re.compile(r"(SELECT\b[\s\S]+)", re.I)
EMPTY_HACK_RE = re.compile(r"\b1\s*=\s*0\b|\b1\s*!=\s*1\b|\bWHERE\s+FALSE\b", re.I)


def parse_completion(text: str, require_think: bool = True) -> dict:
    think = THINK_RE.search(text or "")
    sql_m = SQL_RE.search(text or "")
    return {
        "has_think": bool(think),
        "think": think.group(1).strip() if think else "",
        "sql": sql_m.group(1).split(";")[0].strip() if sql_m else "",
        "raw": text or "",
    }


def r_format(parsed: dict, require_think: bool = True) -> float:
    if require_think:
        if not parsed["has_think"] or not parsed["sql"]:
            return 0.0
        # think 未闭合会在正则失败
        return 1.0
    return 1.0 if parsed["sql"] else 0.0


def r_exec(sandbox: Sandbox, sql: str, gold_rows: list[dict]) -> float:
    result = sandbox.run(sql)
    if not result.ok:
        return 0.0
    if execution_match(result.data, gold_rows):
        if not gold_rows:
            return 0.2
        return 1.0
    return 0.2


def r_quality(sql: str, explain_full_scan: bool = False) -> float:
    score = 0.5
    upper = sql.upper()
    if explain_full_scan:
        score -= 0.3
    if "SELECT *" in upper:
        score -= 0.2
    if re.search(r"\bJOIN\b", upper) and re.search(r"\bWHERE\b", upper):
        score += 0.3
    return max(0.0, min(1.0, score))


def r_penalty(sql: str, pred_rows: list[dict], gold_rows: list[dict]) -> float:
    penalty = 0.0
    ok, _, _, _ = SqlValidator().validate(sql)
    if not ok:
        penalty += 1.0
    if EMPTY_HACK_RE.search(sql) or (
        gold_rows and not pred_rows and EMPTY_HACK_RE.search(sql)
    ):
        penalty += 0.5
    if gold_rows and not pred_rows:
        penalty += 0.5
    return penalty


def compute_reward(
    completion: str,
    gold_rows: list[dict],
    sandbox: Sandbox,
    require_think: bool = True,
    lam: float = 0.2,
    include_quality: bool = False,
) -> dict:
    parsed = parse_completion(completion, require_think)
    fmt = r_format(parsed, require_think)
    if fmt == 0:
        return {"R": 0.0, "R_format": 0.0, "R_exec": 0, "R_quality": 0, "R_penalty": 0, "sql": parsed["sql"]}
    exec_s = r_exec(sandbox, parsed["sql"], gold_rows)
    result = sandbox.run(parsed["sql"])
    pred_rows = result.data if result.ok else []
    quality = r_quality(parsed["sql"]) if include_quality else 0.0
    penalty = r_penalty(parsed["sql"], pred_rows, gold_rows)
    raw = fmt * (exec_s + lam * quality - penalty)
    r = max(0.0, raw)
    return {
        "R": r,
        "R_format": fmt,
        "R_exec": exec_s,
        "R_quality": quality,
        "R_penalty": penalty,
        "sql": parsed["sql"],
    }
