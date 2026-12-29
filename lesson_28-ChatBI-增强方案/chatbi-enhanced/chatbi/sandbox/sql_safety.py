"""Read-only SQL validation and LIMIT enforcement."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp


FORBIDDEN_NODES = tuple(
    node
    for node in (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Alter,
        exp.Create,
        exp.Merge,
        exp.Command,
        getattr(exp, "TruncateTable", None),
    )
    if node is not None
)

DANGEROUS_PATTERNS = (
    r"\bLOAD_FILE\s*\(",
    r"\bLOAD_EXTENSION\s*\(",
    r"\bSLEEP\s*\(",
    r"\bBENCHMARK\s*\(",
    r"\bINTO\s+(OUTFILE|DUMPFILE)\b",
    r"\bINFORMATION_SCHEMA\b",
    r"\bPERFORMANCE_SCHEMA\b",
    r"\bMYSQL\.",
    r"\bFOR\s+UPDATE\b",
)


@dataclass
class SqlValidationResult:
    ok: bool
    message: str
    sql: str
    warnings: list[str] = field(default_factory=list)


def _cte_names(expression: exp.Expression) -> set[str]:
    names: set[str] = set()
    for cte in expression.find_all(exp.CTE):
        alias = cte.alias
        if alias:
            names.add(alias.lower())
    return names


def validate_readonly_sql(
    sql: str,
    *,
    dialect: str = "sqlite",
    allowed_tables: set[str] | None = None,
    max_rows: int = 200,
    max_sql_length: int = 10000,
) -> SqlValidationResult:
    raw = (sql or "").strip().rstrip(";")
    warnings: list[str] = []

    if not raw:
        return SqlValidationResult(False, "SQL 为空", raw)
    if len(raw) > max_sql_length:
        return SqlValidationResult(False, "SQL 长度超过限制", raw)

    upper = raw.upper()
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, upper):
            return SqlValidationResult(False, f"包含危险片段：{pattern}", raw)

    try:
        expressions = sqlglot.parse(raw, read=dialect)
    except Exception as exc:
        return SqlValidationResult(False, f"SQL 解析失败：{exc}", raw)

    if len(expressions) != 1:
        return SqlValidationResult(False, "禁止一次执行多条 SQL", raw)

    statement = expressions[0]
    if not isinstance(statement, (exp.Select, exp.Union)):
        return SqlValidationResult(False, "只允许单条 SELECT / WITH 查询", raw)

    for node in statement.walk():
        if FORBIDDEN_NODES and isinstance(node, FORBIDDEN_NODES):
            return SqlValidationResult(False, "检测到写操作或 DDL", raw)
        if isinstance(node, exp.Table):
            table = node.name.lower()
            if table in _cte_names(statement):
                continue
            if allowed_tables is not None and table not in allowed_tables:
                return SqlValidationResult(False, f"表不在白名单：{table}", raw)

    limit_node = statement.args.get("limit")
    existing_limit: int | None = None
    if limit_node is not None:
        value = limit_node.expression
        if isinstance(value, exp.Literal) and value.is_int:
            existing_limit = int(value.this)

    if existing_limit is None or existing_limit > max_rows:
        statement = statement.limit(max_rows)
        warnings.append(f"已强制 LIMIT {max_rows}")

    normalized = statement.sql(dialect=dialect)
    return SqlValidationResult(True, "SQL 只读校验通过", normalized, warnings)
