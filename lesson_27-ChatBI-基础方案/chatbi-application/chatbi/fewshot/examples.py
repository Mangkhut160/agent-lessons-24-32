"""Few-shot 示例库

精选的 question-SQL 示例对，覆盖电商数据分析的典型场景。
每个示例包含：用户问题、对应 SQL、涉及表名、场景分类。
"""

FEW_SHOT_EXAMPLES = [
    # ===== 简单计数/查询 =====
    {
        "question": "数据库中有多少客户？",
        "sql": "SELECT COUNT(*) AS total_customers FROM customers",
        "tables": ["customers"],
        "category": "simple",
    },
    {
        "question": "有哪些商品分类？",
        "sql": "SELECT category_id, category_name FROM categories",
        "tables": ["categories"],
        "category": "simple",
    },
    {
        "question": "目前在售的商品有多少种？",
        "sql": "SELECT COUNT(*) AS active_products FROM products WHERE status = 'active'",
        "tables": ["products"],
        "category": "simple",
    },
    {
        "question": "有哪些支付方式？",
        "sql": "SELECT DISTINCT payment_method FROM payments",
        "tables": ["payments"],
        "category": "simple",
    },

    # ===== 聚合统计 =====
    {
        "question": "所有订单的总金额是多少？",
        "sql": "SELECT ROUND(SUM(total_amount), 2) AS total_revenue FROM orders WHERE status IN ('paid','shipped','completed')",
        "tables": ["orders"],
        "category": "aggregation",
    },
    {
        "question": "各商品分类的销售额分别是多少？",
        "sql": (
            "SELECT c.category_name, ROUND(SUM(oi.subtotal), 2) AS sales "
            "FROM order_items oi "
            "JOIN products p ON oi.product_id = p.product_id "
            "JOIN categories c ON p.category_id = c.category_id "
            "GROUP BY c.category_name ORDER BY sales DESC"
        ),
        "tables": ["categories", "products", "order_items"],
        "category": "aggregation",
    },
    {
        "question": "每种支付方式的订单数量是多少？",
        "sql": (
            "SELECT payment_method, COUNT(*) AS order_count "
            "FROM payments WHERE status = 'completed' "
            "GROUP BY payment_method ORDER BY order_count DESC"
        ),
        "tables": ["payments"],
        "category": "aggregation",
    },
    {
        "question": "商品的平均评分是多少？",
        "sql": "SELECT ROUND(AVG(rating), 2) AS avg_rating FROM reviews",
        "tables": ["reviews"],
        "category": "aggregation",
    },
    {
        "question": "江浙沪的订单销售额是多少？",
        "sql": (
            "SELECT ROUND(SUM(total_amount), 2) AS revenue "
            "FROM orders "
            "WHERE shipping_province IN ('浙江', '江苏', '上海') "
            "AND status IN ('paid','shipped','completed')"
        ),
        "tables": ["orders"],
        "category": "aggregation",
    },

    # ===== 排名 TOP N =====
    {
        "question": "消费金额最高的前5位客户是谁？",
        "sql": (
            "SELECT c.name, ROUND(SUM(o.total_amount), 2) AS total_spent "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE o.status IN ('paid','shipped','completed') "
            "GROUP BY c.customer_id ORDER BY total_spent DESC LIMIT 5"
        ),
        "tables": ["customers", "orders"],
        "category": "ranking",
    },
    {
        "question": "销量最高的10个商品是哪些？",
        "sql": (
            "SELECT p.product_name, SUM(oi.quantity) AS total_qty "
            "FROM products p JOIN order_items oi ON p.product_id = oi.product_id "
            "GROUP BY p.product_id ORDER BY total_qty DESC LIMIT 10"
        ),
        "tables": ["products", "order_items"],
        "category": "ranking",
    },
    {
        "question": "订单量最多的前5个省份是哪些？",
        "sql": (
            "SELECT shipping_province, COUNT(*) AS order_count "
            "FROM orders GROUP BY shipping_province "
            "ORDER BY order_count DESC LIMIT 5"
        ),
        "tables": ["orders"],
        "category": "ranking",
    },
    {
        "question": "评分最低的前5个商品",
        "sql": (
            "SELECT p.product_name, ROUND(AVG(r.rating), 2) AS avg_rating "
            "FROM products p JOIN reviews r ON p.product_id = r.product_id "
            "GROUP BY p.product_id ORDER BY avg_rating ASC LIMIT 5"
        ),
        "tables": ["products", "reviews"],
        "category": "ranking",
    },

    # ===== 时间维度 =====
    {
        "question": "最近30天的订单总金额是多少？",
        "sql": (
            "SELECT ROUND(SUM(total_amount), 2) AS total "
            "FROM orders "
            "WHERE order_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) "
            "AND status IN ('paid','shipped','completed')"
        ),
        "tables": ["orders"],
        "category": "time",
    },
    {
        "question": "最近3个月每个月的订单量和销售额分别是多少？",
        "sql": (
            "SELECT DATE_FORMAT(order_date, '%Y-%m') AS month, "
            "COUNT(*) AS order_count, "
            "ROUND(SUM(total_amount), 2) AS revenue "
            "FROM orders WHERE status IN ('paid','shipped','completed') "
            "AND order_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH) "
            "GROUP BY month ORDER BY month"
        ),
        "tables": ["orders"],
        "category": "time",
    },
    {
        "question": "最近90天和前90天的销售额对比",
        "sql": (
            "SELECT "
            "CASE WHEN order_date >= DATE_SUB(CURDATE(), INTERVAL 90 DAY) "
            "THEN '最近90天' ELSE '前90天' END AS period, "
            "ROUND(SUM(total_amount), 2) AS revenue "
            "FROM orders WHERE status IN ('paid','shipped','completed') "
            "AND order_date >= DATE_SUB(CURDATE(), INTERVAL 180 DAY) "
            "GROUP BY period ORDER BY period"
        ),
        "tables": ["orders"],
        "category": "time",
    },

    # ===== 多表 JOIN =====
    {
        "question": "电子产品分类下销量最高的品牌是哪个？",
        "sql": (
            "SELECT p.brand, SUM(oi.quantity) AS total_qty "
            "FROM order_items oi "
            "JOIN products p ON oi.product_id = p.product_id "
            "JOIN categories c ON p.category_id = c.category_id "
            "WHERE c.category_name = '电子产品' "
            "GROUP BY p.brand ORDER BY total_qty DESC LIMIT 1"
        ),
        "tables": ["categories", "products", "order_items"],
        "category": "join",
    },
    {
        "question": "钻石会员客户的平均消费金额是多少？",
        "sql": (
            "SELECT ROUND(AVG(o.total_amount), 2) AS avg_spent "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE c.vip_level = 3 AND o.status IN ('paid','shipped','completed')"
        ),
        "tables": ["customers", "orders"],
        "category": "join",
    },
    {
        "question": "广东省客户贡献了多少销售额？",
        "sql": (
            "SELECT ROUND(SUM(o.total_amount), 2) AS revenue "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE c.province = '广东' AND o.status IN ('paid','shipped','completed')"
        ),
        "tables": ["customers", "orders"],
        "category": "join",
    },
    {
        "question": "哪些客户下过超过5个订单？",
        "sql": (
            "SELECT c.name, COUNT(*) AS order_count "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "GROUP BY c.customer_id HAVING order_count > 5 "
            "ORDER BY order_count DESC"
        ),
        "tables": ["customers", "orders"],
        "category": "join",
    },

    # ===== 复杂分析 =====
    {
        "question": "客户的复购率是多少？（下过2次及以上订单的客户占比）",
        "sql": (
            "SELECT ROUND("
            "SUM(CASE WHEN order_count >= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2"
            ") AS repurchase_rate "
            "FROM ("
            "SELECT customer_id, COUNT(*) AS order_count "
            "FROM orders WHERE status IN ('paid','shipped','completed') "
            "GROUP BY customer_id"
            ") t"
        ),
        "tables": ["customers", "orders"],
        "category": "complex",
    },
    {
        "question": "各VIP等级客户的数量和平均消费金额",
        "sql": (
            "SELECT c.vip_level, "
            "COUNT(DISTINCT c.customer_id) AS customer_count, "
            "ROUND(AVG(o.total_amount), 2) AS avg_spent "
            "FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE o.status IN ('paid','shipped','completed') "
            "GROUP BY c.vip_level ORDER BY vip_level"
        ),
        "tables": ["customers", "orders"],
        "category": "complex",
    },
    {
        "question": "哪些商品的退货率最高？",
        "sql": (
            "SELECT p.product_name, "
            "COUNT(CASE WHEN o.status = 'cancelled' THEN 1 END) AS cancelled_count, "
            "COUNT(*) AS total_count, "
            "ROUND(COUNT(CASE WHEN o.status = 'cancelled' THEN 1 END) * 100.0 / COUNT(*), 2) AS cancel_rate "
            "FROM order_items oi "
            "JOIN products p ON oi.product_id = p.product_id "
            "JOIN orders o ON oi.order_id = o.order_id "
            "GROUP BY p.product_id HAVING total_count >= 5 "
            "ORDER BY cancel_rate DESC LIMIT 10"
        ),
        "tables": ["products", "order_items", "orders"],
        "category": "complex",
    },
    {
        "question": "使用支付宝和微信支付的客户在消费金额上有什么差异？",
        "sql": (
            "SELECT p.payment_method, "
            "COUNT(DISTINCT o.customer_id) AS customer_count, "
            "ROUND(AVG(o.total_amount), 2) AS avg_amount, "
            "ROUND(SUM(o.total_amount), 2) AS total_amount "
            "FROM payments p "
            "JOIN orders o ON p.order_id = o.order_id "
            "WHERE p.payment_method IN ('alipay', 'wechat') AND p.status = 'completed' "
            "GROUP BY p.payment_method"
        ),
        "tables": ["payments", "orders"],
        "category": "complex",
    },
]
