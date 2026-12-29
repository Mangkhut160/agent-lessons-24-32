"""Few-shot 示例库：只注入 Coder 仿写，不参与选表/压缩。"""

FEW_SHOT_EXAMPLES = [
    {
        "question": "各商品分类的销售额是多少？",
        "sql": (
            "SELECT c.category_name, SUM(oi.subtotal) AS sales "
            "FROM order_items oi "
            "JOIN products p ON oi.product_id = p.product_id "
            "JOIN categories c ON p.category_id = c.category_id "
            "JOIN orders o ON oi.order_id = o.order_id "
            "WHERE o.status IN ('paid','shipped','completed') "
            "GROUP BY c.category_name ORDER BY sales DESC"
        ),
        "tables": ["order_items", "products", "categories", "orders"],
        "metric": "GMV",
        "skeleton": "{品类} GMV/销售额",
    },
    {
        "question": "昨天成交订单有多少笔？",
        "sql": (
            "SELECT COUNT(*) AS order_cnt FROM orders "
            "WHERE order_date >= DATE('now','localtime','-1 day') "
            "AND order_date < DATE('now','localtime') "
            "AND status IN ('paid','shipped','completed')"
        ),
        "tables": ["orders"],
        "metric": "成交订单数",
        "skeleton": "{时间} 成交订单数",
    },
    {
        "question": "华为品牌在售商品有多少个？",
        "sql": (
            "SELECT COUNT(*) AS cnt FROM products "
            "WHERE brand = '华为' AND status = 'active'"
        ),
        "tables": ["products"],
        "metric": "在售商品数",
        "skeleton": "{品牌} 在售商品数",
    },
    {
        "question": "上周华东手机类 GMV 是多少？",
        "sql": (
            "SELECT SUM(oi.subtotal) AS gmv "
            "FROM orders o "
            "JOIN order_items oi ON o.order_id = oi.order_id "
            "JOIN products p ON oi.product_id = p.product_id "
            "JOIN categories c ON p.category_id = c.category_id "
            "WHERE o.status IN ('paid','shipped','completed') "
            "AND o.order_date >= DATE('now','localtime','-6 days','weekday 1','-7 day') "
            "AND o.order_date < DATE('now','localtime','-6 days','weekday 1') "
            "AND o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东') "
            "AND c.category_name = '手机'"
        ),
        "tables": ["orders", "order_items", "products", "categories"],
        "metric": "GMV",
        "skeleton": "{时间}{地区}{品类} GMV/销售额",
    },
    {
        "question": "消费金额最高的前5位客户是谁？",
        "sql": (
            "SELECT c.name, ROUND(SUM(oi.subtotal), 2) AS total_spent "
            "FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status IN ('paid','shipped','completed') "
            "GROUP BY c.customer_id, c.name ORDER BY total_spent DESC LIMIT 5"
        ),
        "tables": ["customers", "orders", "order_items"],
        "metric": "GMV",
        "skeleton": "客户消费排名",
    },
    {
        "question": "本月退款金额是多少？",
        "sql": (
            "SELECT SUM(amount) AS refund_amount FROM payments "
            "WHERE status = 'refunded' "
            "AND payment_date >= DATE('now','localtime','start of month')"
        ),
        "tables": ["payments"],
        "metric": "退款金额",
        "skeleton": "{时间} 退款金额",
    },
]
