"""SFT 三类样本（输入 Schema 与线上选中表 Schema 一致）。"""

from __future__ import annotations

import json
from pathlib import Path

from chatbi.schema.compress import compress_schema

BASIC = {
    "type": "basic",
    "input": {
        "question": "昨天订单总量是多少？",
        "schema": compress_schema(
            ["orders"],
            {"orders": ["order_date", "status"]},
        )["ddl"],
    },
    "output": (
        "SELECT COUNT(*) AS order_cnt FROM orders "
        "WHERE order_date >= DATE('now','localtime','-1 day') "
        "AND order_date < DATE('now','localtime')"
    ),
}

HARD = {
    "type": "hard_cot",
    "input": {
        "question": "上周华东手机类 GMV 是多少？",
        "metric": "GMV = 统计周期内 status∈(paid,shipped,completed) 的 SUM(order_items.subtotal)",
        "entities": "华东 → ('上海','江苏','浙江','安徽','福建','江西','山东')；手机 → category_name = '手机'",
        "schema": compress_schema(
            ["orders", "order_items", "products", "categories"],
            {
                "orders": ["order_date", "status", "shipping_province"],
                "order_items": ["subtotal"],
                "categories": ["category_name"],
            },
        )["ddl"],
    },
    "output": """<think>
1. 指标 GMV：成交单明细 subtotal 求和；订单状态 paid/shipped/completed。
2. 时间：上周；地区：shipping_province IN 华东省列表。
3. 品类：order_items → products → categories，category_name = '手机'。
</think>
SELECT SUM(oi.subtotal) AS gmv
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN categories c ON p.category_id = c.category_id
WHERE o.status IN ('paid','shipped','completed')
  AND o.order_date >= DATE('now', 'localtime', '-6 days', 'weekday 1', '-7 day')
  AND o.order_date < DATE('now', 'localtime', '-6 days', 'weekday 1')
  AND o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东')
  AND c.category_name = '手机'
""",
}

REPAIR = {
    "type": "repair",
    "turns": [
        {
            "role": "user",
            "content": "问题：上周华东手机类 GMV 是多少？\n（选中表 Schema 同 Hard 样例）",
        },
        {
            "role": "assistant",
            "content": (
                "SELECT SUM(o.amount) AS gmv FROM orders o "
                "JOIN categories c ON o.category_id = c.category_id "
                "WHERE c.category_name = '手机' AND o.region = '华东'"
            ),
        },
        {
            "role": "user",
            "content": (
                "error_history:\n"
                "- round1 SQL: SELECT SUM(o.amount)...\n"
                "  error: no such column: o.amount\n"
                "- 提示：金额用 order_items.subtotal；品类需经 order_items/products；"
                "地区用 shipping_province；状态用 paid/shipped/completed"
            ),
        },
        {
            "role": "assistant",
            "content": HARD["output"].split("</think>")[-1].strip(),
        },
    ],
}

SFT_MIX = [BASIC, HARD, REPAIR]


def export_jsonl(path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in SFT_MIX:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path
