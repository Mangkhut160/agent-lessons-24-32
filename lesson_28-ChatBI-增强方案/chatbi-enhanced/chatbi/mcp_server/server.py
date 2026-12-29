"""MCP 工具契约：P0 仅 validate_sql / run_sql；explain 为 P1；list/schema/sample 仅 Fallback。"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from chatbi.config import (
    EFFECTIVE_TABLES,
    MCP_SERVER_PORT,
    SENSITIVE_COLUMNS,
)
from chatbi.knowledge.catalog import TABLE_CATALOG
from chatbi.pipeline import get_engine
from chatbi.sandbox.executor import SqlValidator

mcp = FastMCP("ChatBI-Enhanced-Sandbox")


@mcp.tool()
def validate_sql(sql: str) -> str:
    """校验 SQL 安全性（禁写、禁多语句、禁危险函数，强制 LIMIT）。与沙盒规则一致。"""
    ok, msg, normalized, warnings = SqlValidator().validate(sql)
    if not ok:
        return f"❌ {msg}"
    extra = f" warnings={warnings}" if warnings else ""
    return f"✅ 校验通过。规范化 SQL: {normalized}{extra}"


@mcp.tool()
def run_sql(sql: str) -> str:
    """只读执行 SELECT。这是唯一入数通道。"""
    engine = get_engine()
    result = engine.sandbox.run(sql)
    if not result.ok:
        return f"❌ {result.error}"
    if not result.data:
        return "查询结果为空（0行）"
    lines = [f"查询结果（共 {len(result.data)} 行）:"]
    for i, row in enumerate(result.data, 1):
        redacted = {
            key: "***" if key in SENSITIVE_COLUMNS else value
            for key, value in row.items()
        }
        lines.append(
            "  [{}] {}".format(
                i,
                " | ".join(f"{k}: {v}" for k, v in redacted.items()),
            )
        )
    return "\n".join(lines)


@mcp.tool()
def explain(sql: str) -> str:
    """可选 EXPLAIN 成本检查。大表开启；小规模环境可忽略。"""
    ok, msg, normalized, _warnings = SqlValidator().validate(sql)
    if not ok:
        return f"❌ {msg}"
    engine = get_engine()
    try:
        rows = engine.db.query(f"EXPLAIN {normalized}")
    except Exception as exc:
        return f"❌ {exc}"
    return str(rows)


@mcp.tool()
def get_table_schema(table_names: str) -> str:
    """仅补查，返回压缩/裁剪结果，禁止作为选表主路径。"""
    from chatbi.schema.compress import compress_schema

    tables = [t.strip() for t in table_names.split(",") if t.strip()]
    schema_context = compress_schema(
        tables,
        {
            table: list(TABLE_CATALOG[table]["columns"])
            for table in tables
            if table in TABLE_CATALOG
        },
    )
    return schema_context["ddl"]


@mcp.tool()
def list_tables() -> str:
    """仅 Fallback/调试。禁止作选表主路径。"""
    return "\n".join(f"- {k}: {v}" for k, v in EFFECTIVE_TABLES.items())


def main():
    mcp.settings.port = MCP_SERVER_PORT
    print(f"ChatBI Enhanced MCP Server :{MCP_SERVER_PORT}")
    mcp.run(transport="sse")


if __name__ == "__main__":
    main()
