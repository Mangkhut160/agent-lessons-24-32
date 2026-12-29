"""
ChatBI 电商数据分析 MCP Server
提供 6 个工具：list_tables / get_table_schema / get_sample_data /
              validate_sql / run_sql / explain_result
"""

from mcp.server.fastmcp import FastMCP

from chatbi.config import (
    EFFECTIVE_TABLES,
    MCP_SERVER_PORT,
    SANDBOX_CONFIG,
    SENSITIVE_SAMPLE_COLUMNS,
)
from chatbi.mcp_server.database import query
from chatbi.sql_safety import validate_readonly_sql

mcp = FastMCP("Ecommerce-DB-Query-Mcp-Server")

SCHEMA_SQL = """
SELECT COLUMN_NAME, DATA_TYPE, COLUMN_COMMENT, IS_NULLABLE, COLUMN_KEY
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = 'ecommerce' AND TABLE_NAME = '{table}'
ORDER BY ORDINAL_POSITION
"""

SAMPLE_COLUMNS = {
    "customers": "name, gender, age, city, province, register_date, vip_level",
    "categories": "category_name, parent_id, description",
    "products": "product_name, category_id, brand, price, stock, create_date, status",
    "orders": (
        "order_id, customer_id, order_date, total_amount, status, "
        "shipping_city, shipping_province"
    ),
    "order_items": (
        "item_id, order_id, product_id, quantity, unit_price, discount, subtotal"
    ),
    "payments": (
        "payment_id, order_id, payment_date, payment_method, amount, status"
    ),
    "reviews": "review_id, product_id, customer_id, rating, review_date",
}


# ==================== Tool 1: list_tables ====================

@mcp.tool()
def list_tables() -> str:
    """列出数据库中所有可用的数据表及其业务描述。
    在生成 SQL 之前，先调用此工具了解有哪些表可用。"""
    lines = []
    for table, desc in EFFECTIVE_TABLES.items():
        lines.append(f"- `{table}`: {desc}")
    return "可用数据表：\n" + "\n".join(lines)


# ==================== Tool 2: get_table_schema ====================

@mcp.tool()
def get_table_schema(table_names: str) -> str:
    """获取指定表的完整 Schema 信息（字段名、类型、注释、主键等）。
    参数 table_names: 表名，多个表用逗号分隔，例如 "orders,order_items"。
    生成 SQL 之前，你应该先使用该工具获取相关表的完整结构。"""
    tables = [t.strip() for t in table_names.split(",")]
    results = []

    for table in tables:
        if table not in EFFECTIVE_TABLES:
            results.append(f"⚠️ 表 `{table}` 不存在或不在有效表列表中")
            continue

        try:
            schemas = query(SCHEMA_SQL.format(table=table))
            lines = [f"TABLE `{table}` ({EFFECTIVE_TABLES[table]}):"]
            for s in schemas:
                key_info = ""
                if s['COLUMN_KEY'] == 'PRI':
                    key_info = " [主键]"
                elif s['COLUMN_KEY'] == 'MUL':
                    key_info = " [外键/索引]"
                comment = s['COLUMN_COMMENT'] or ''
                lines.append(
                    f"  - {s['COLUMN_NAME']} ({s['DATA_TYPE']}){key_info}: {comment}"
                )
            results.append("\n".join(lines))
        except Exception as e:
            results.append(f"❌ 获取表 `{table}` 结构失败: {str(e)}")

    return "\n\n".join(results)


# ==================== Tool 3: get_sample_data ====================

@mcp.tool()
def get_sample_data(table_name: str, limit: int = 5) -> str:
    """获取指定表的样例数据，帮助理解数据格式和内容。
    参数 table_name: 表名。
    参数 limit: 返回行数，默认5行，最大20行。"""
    if table_name not in EFFECTIVE_TABLES:
        return f"⚠️ 表 `{table_name}` 不存在或不在有效表列表中"

    limit = min(max(1, limit), 20)
    try:
        columns = SAMPLE_COLUMNS[table_name]
        rows = query(
            f"SELECT {columns} FROM `{table_name}` LIMIT {limit}",
            max_rows=limit,
        )
        if not rows:
            return f"表 `{table_name}` 暂无数据"

        lines = [f"表 `{table_name}` 样例数据（{len(rows)} 行）:"]
        for i, row in enumerate(rows, 1):
            row_str = ", ".join(f"{k}={v}" for k, v in row.items())
            lines.append(f"  [{i}] {row_str}")
        return "\n".join(lines)
    except Exception as e:
        return f"❌ 获取样例数据失败: {str(e)}"


# ==================== Tool 4: validate_sql ====================

@mcp.tool()
def validate_sql(sql: str) -> str:
    """校验 SQL 语句的安全性和基本语法。
    在执行查询前调用此工具，确保 SQL 不包含危险操作。
    参数 sql: 待校验的 SQL 语句。"""
    result = validate_readonly_sql(
        sql,
        dialect="mysql",
        allowed_tables=set(EFFECTIVE_TABLES),
        max_rows=SANDBOX_CONFIG["max_rows"],
        max_sql_length=SANDBOX_CONFIG["max_sql_length"],
    )
    if not result.ok:
        return f"❌ {result.message}"

    # 使用 EXPLAIN 做语法检查
    try:
        query(f"EXPLAIN {result.sql}", max_rows=100)
        warning_text = "；".join(result.warnings)
        suffix = f"（{warning_text}）" if warning_text else ""
        return f"✅ SQL 校验通过：只读、单语句、语法合规{suffix}"
    except Exception as e:
        return f"⚠️ SQL 语法检查发现问题：{str(e)}。请修正后重试。"


# ==================== Tool 5: run_sql ====================

@mcp.tool()
def run_sql(sql: str) -> str:
    """执行 MySQL SELECT 查询语句并返回结果。一次仅能执行一句 SQL！
    如果执行出错，请根据错误信息修正 SQL 后重新调用。
    参数 sql: 要执行的 SQL 查询语句。"""
    result = validate_readonly_sql(
        sql,
        dialect="mysql",
        allowed_tables=set(EFFECTIVE_TABLES),
        max_rows=SANDBOX_CONFIG["max_rows"],
        max_sql_length=SANDBOX_CONFIG["max_sql_length"],
    )
    if not result.ok:
        return f"❌ 安全拦截：{result.message}"

    try:
        rows = query(result.sql, max_rows=SANDBOX_CONFIG["max_rows"])
        if not rows:
            return "查询结果为空（0行）"

        row_count = len(rows)
        lines = [f"查询结果（共 {row_count} 行）:"]

        # 格式化输出
        for i, row in enumerate(rows, 1):
            row = {
                key: "***" if key in SENSITIVE_SAMPLE_COLUMNS else value
                for key, value in row.items()
            }
            row_str = " | ".join(f"{k}: {v}" for k, v in row.items())
            lines.append(f"  [{i}] {row_str}")

        if result.warnings:
            lines.append("\n提示：" + "；".join(result.warnings))

        return "\n".join(lines)
    except Exception as e:
        return f"❌ 执行SQL错误：{str(e)}。请分析错误原因，修正SQL后重新发起查询。"


# ==================== Tool 6: explain_result ====================

@mcp.tool()
def explain_result(sql: str) -> str:
    """分析 SQL 的执行计划，帮助理解查询效率和使用的索引。
    参数 sql: 要分析的 SELECT 语句。"""
    result = validate_readonly_sql(
        sql,
        dialect="mysql",
        allowed_tables=set(EFFECTIVE_TABLES),
        max_rows=SANDBOX_CONFIG["max_rows"],
        max_sql_length=SANDBOX_CONFIG["max_sql_length"],
    )
    if not result.ok:
        return f"❌ SQL 校验失败：{result.message}"
    try:
        explain_rows = query(f"EXPLAIN {result.sql}", max_rows=100)
        if not explain_rows:
            return "无法获取执行计划"

        lines = ["SQL 执行计划分析："]
        for i, row in enumerate(explain_rows, 1):
            parts = []
            for key in ['table', 'type', 'possible_keys', 'key', 'rows', 'Extra']:
                if key in row and row[key] is not None:
                    parts.append(f"{key}={row[key]}")
            lines.append(f"  步骤[{i}]: {' | '.join(parts)}")

        # 给出简单建议
        for row in explain_rows:
            if row.get('type') == 'ALL':
                lines.append("\n⚠️ 提示：存在全表扫描(type=ALL)，建议添加合适的索引或 WHERE 条件。")
                break

        return "\n".join(lines)
    except Exception as e:
        return f"❌ 执行计划分析失败: {str(e)}"


# ==================== 启动 ====================

def main():
    mcp.settings.port = MCP_SERVER_PORT
    print(f"🚀 Ecommerce MCP Server 启动在端口 {MCP_SERVER_PORT}")
    mcp.run(transport='sse')


if __name__ == "__main__":
    main()
