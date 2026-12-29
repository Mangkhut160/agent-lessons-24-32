"""口径 / 指标库。口径变更只更知识，不靠重训 Coder。"""

METRICS = [
    {
        "name": "GMV",
        "aliases": ["销售额", "成交额", "支付金额", "营收", "gmv"],
        "definition": (
            "统计周期内，订单状态为 paid/shipped/completed 的 "
            "SUM(order_items.subtotal)；不含 cancelled。"
        ),
        "sql_hint": {
            "expr": "SUM(oi.subtotal)",
            "alias": "gmv",
            "status_filter": "o.status IN ('paid','shipped','completed')",
            "main_tables": ["orders", "order_items"],
            "join_tables_for_category": ["products", "categories"],
            "join_tables_for_brand": ["products"],
            "join_tables_for_payment": ["payments"],
        },
        "questions": ["昨天GMV", "华东手机销售额", "本月各品类成交额", "上周华东手机类 GMV"],
    },
    {
        "name": "客单价",
        "aliases": ["aov", "平均客单价", "单均价"],
        "definition": (
            "GMV / 成交订单数（订单状态 paid/shipped/completed，按 order_id 去重）"
        ),
        "sql_hint": {
            "expr": "SUM(oi.subtotal) * 1.0 / COUNT(DISTINCT o.order_id)",
            "alias": "aov",
            "status_filter": "o.status IN ('paid','shipped','completed')",
            "main_tables": ["orders", "order_items"],
            "join_tables_for_payment": ["payments"],
        },
        "questions": ["上周客单价", "华东客单价"],
    },
    {
        "name": "成交订单数",
        "aliases": ["订单量", "订单数", "成交单量"],
        "definition": "订单状态为 paid/shipped/completed 的订单数，不含 cancelled。",
        "sql_hint": {
            "expr": "COUNT(DISTINCT o.order_id)",
            "alias": "order_cnt",
            "status_filter": "o.status IN ('paid','shipped','completed')",
            "main_tables": ["orders"],
            "join_tables_for_payment": ["payments"],
        },
        "questions": ["昨天成交订单有多少笔", "本周订单量"],
    },
    {
        "name": "退款金额",
        "aliases": ["退货金额", "退款", "退货额"],
        "definition": "payments.status = 'refunded' 的 SUM(amount)。与 GMV 口径互斥。",
        "sql_hint": {
            "expr": "SUM(pay.amount)",
            "alias": "refund_amount",
            "status_filter": "pay.status = 'refunded'",
            "main_tables": ["payments"],
            "join_tables_for_region": ["orders"],
        },
        "questions": ["本月退款金额", "华东退货率相关退款"],
        "mutex_with": ["GMV"],
    },
    {
        "name": "在售商品数",
        "aliases": ["在售商品", "上架商品数"],
        "definition": "products.status = 'active' 的商品条数。",
        "sql_hint": {
            "expr": "COUNT(*)",
            "alias": "cnt",
            "status_filter": "p.status = 'active'",
            "main_tables": ["products"],
        },
        "questions": ["华为品牌在售商品有多少个"],
    },
]


def metric_search_text(metric: dict) -> str:
    aliases = " ".join(metric.get("aliases", []))
    questions = " ".join(metric.get("questions", []))
    return f"{metric['name']} {aliases} {metric['definition']} {questions}"


def find_metric_by_name(name: str) -> dict | None:
    key = name.strip().lower()
    for m in METRICS:
        if m["name"].lower() == key:
            return m
        if any(a.lower() == key for a in m.get("aliases", [])):
            return m
    return None
