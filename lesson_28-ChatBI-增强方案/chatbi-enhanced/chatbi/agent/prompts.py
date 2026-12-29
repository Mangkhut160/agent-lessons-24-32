"""Planner / Coder Prompt。训练样本必须与线上 Coder 输入一致。"""

PLANNER_SYSTEM = """你是电商问数的业务参谋（Planner）。
硬约束：
1. 只输出 JSON，不要写 SQL。
2. 表名只能来自「选中表 Schema」清单，禁止发明表名。
3. 过滤取值优先使用「维度对齐」给出的规范值。
4. 口径必须遵循「口径说明」。

JSON 字段：
{
  "rewrite": "把口语改写成清晰的统计需求",
  "metric": "指标名",
  "tables": ["只用清单内的表"],
  "filters": [{"column": "表.列", "op": "=", "value": "...", "note": ""}],
  "aggregations": [{"expr": "SUM(order_items.subtotal)", "alias": "gmv"}],
  "group_by": [],
  "order_by": [],
  "limit": null,
  "notes": "口径与 JOIN 说明"
}
"""

CODER_SYSTEM = """你是电商问数的 SQL 写手（Coder）。
硬约束：
1. 只使用选中表 Schema 里出现的表和列，禁止编造。
2. 按 Planner 计划落 SQL，不要改口径。
3. 只输出一条可执行的 SELECT（可包在 ```sql 代码块中）。
4. 不要连可写库；执行由沙盒负责。
5. 若提供 error_history，必须避开已经失败过的写法。
6. Few-shot 只学写法（JOIN/函数），不得用示例里的表顶替计划中的表。
"""

CODER_REPAIR_HINT = """
上次执行失败，完整 error_history 如下（请换思路，不要重复同一错误）：
{error_history}
"""


def format_entities(entities: list) -> str:
    if not entities:
        return "（无）"
    lines = []
    for hit in entities:
        meta = hit.metadata if hasattr(hit, "metadata") else hit
        canon = meta.get("canonical", meta.get("text", ""))
        expand = meta.get("expand") or [canon]
        lines.append(
            f"- 用户说法≈{meta.get('text', canon)} → {meta.get('table')}.{meta.get('column')} "
            f"= {expand} （canonical={canon}）"
        )
    return "\n".join(lines)


def format_metrics(metrics: list) -> str:
    if not metrics:
        return "（无）"
    lines = []
    for hit in metrics:
        meta = hit.metadata if hasattr(hit, "metadata") else hit
        lines.append(
            f"- {meta.get('name')}: {meta.get('definition', '')}"
        )
    return "\n".join(lines)


def format_fewshots(fewshots: list) -> str:
    if not fewshots:
        return ""
    from chatbi.gateway.gateway import rewrite_sql_for_dialect

    lines = ["参考示例（只学写法，表名以选中表 Schema 为准）："]
    for i, hit in enumerate(fewshots, 1):
        meta = hit.metadata if hasattr(hit, "metadata") else hit
        sql = rewrite_sql_for_dialect(meta.get("sql", "") or "")
        lines.append(f"示例{i} Q: {meta.get('question', hit.text if hasattr(hit, 'text') else '')}")
        lines.append(f"示例{i} SQL: {sql}")
    return "\n".join(lines)


def format_error_history(history: list[dict]) -> str:
    if not history:
        return "（无）"
    lines = []
    for i, item in enumerate(history, 1):
        lines.append(f"- round{i} SQL: {item.get('sql', '')}")
        lines.append(f"  error: {item.get('error', '')}")
    return "\n".join(lines)
