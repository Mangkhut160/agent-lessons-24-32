"""评估测试用例定义

包含 27 个标准 QA 测试用例，覆盖：简单查询、聚合统计、多表JOIN、
时间过滤、排序、子查询、复杂分析等场景。
"""

TEST_CASES = [
    # ===== 简单查询 (Simple) =====
    {
        "id": "S01",
        "category": "simple",
        "question": "数据库中有多少客户？",
        "expected_tables": ["customers"],
        "validation_sql": "SELECT COUNT(*) as cnt FROM customers",
        "check_type": "count_match",
    },
    {
        "id": "S02",
        "category": "simple",
        "question": "有多少个商品分类？",
        "expected_tables": ["categories"],
        "validation_sql": "SELECT COUNT(*) as cnt FROM categories",
        "check_type": "count_match",
    },
    {
        "id": "S03",
        "category": "simple",
        "question": "目前在售的商品有多少种？",
        "expected_tables": ["products"],
        "validation_sql": "SELECT COUNT(*) as cnt FROM products WHERE status = 'active'",
        "check_type": "count_match",
    },
    {
        "id": "S04",
        "category": "simple",
        "question": "列出所有商品分类的名称",
        "expected_tables": ["categories"],
        "validation_sql": "SELECT category_name FROM categories",
        "check_type": "contains_keywords",
    },
    {
        "id": "S05",
        "category": "simple",
        "question": "有哪些支付方式？",
        "expected_tables": ["payments"],
        "validation_sql": "SELECT DISTINCT payment_method FROM payments",
        "check_type": "contains_keywords",
    },

    # ===== 聚合统计 (Aggregation) =====
    {
        "id": "A01",
        "category": "aggregation",
        "question": "所有订单的总金额是多少？",
        "expected_tables": ["orders"],
        "validation_sql": "SELECT ROUND(SUM(total_amount), 2) as total FROM orders WHERE status IN ('paid','shipped','completed')",
        "check_type": "numeric_approx",
    },
    {
        "id": "A02",
        "category": "aggregation",
        "question": "平均每个订单的金额是多少？",
        "expected_tables": ["orders"],
        "validation_sql": "SELECT ROUND(AVG(total_amount), 2) as avg_amount FROM orders WHERE status IN ('paid','shipped','completed')",
        "check_type": "numeric_approx",
    },
    {
        "id": "A03",
        "category": "aggregation",
        "question": "各商品分类的销售额分别是多少？",
        "expected_tables": ["categories", "products", "order_items"],
        "validation_sql": """
            SELECT c.category_name, ROUND(SUM(oi.subtotal), 2) as sales
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            WHERE o.status IN ('paid','shipped','completed')
            GROUP BY c.category_name ORDER BY sales DESC
        """,
        "check_type": "multi_row",
    },
    {
        "id": "A04",
        "category": "aggregation",
        "question": "每种支付方式的订单数量是多少？",
        "expected_tables": ["payments"],
        "validation_sql": "SELECT payment_method, COUNT(*) as cnt FROM payments WHERE status='completed' GROUP BY payment_method",
        "check_type": "multi_row",
    },
    {
        "id": "A05",
        "category": "aggregation",
        "question": "商品的平均评分是多少？",
        "expected_tables": ["reviews"],
        "validation_sql": "SELECT ROUND(AVG(rating), 2) as avg_rating FROM reviews",
        "check_type": "numeric_approx",
    },

    # ===== 排序与TOP N (Ranking) =====
    {
        "id": "R01",
        "category": "ranking",
        "question": "消费金额最高的前5位客户是谁？",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT c.name, ROUND(SUM(o.total_amount), 2) as total_spent
            FROM customers c JOIN orders o ON c.customer_id = o.customer_id
            WHERE o.status IN ('paid','shipped','completed')
            GROUP BY c.customer_id ORDER BY total_spent DESC LIMIT 5
        """,
        "check_type": "top_n",
    },
    {
        "id": "R02",
        "category": "ranking",
        "question": "销量最高的10个商品是哪些？按销量降序、商品名升序排列",
        "expected_tables": ["products", "order_items"],
        "validation_sql": """
            SELECT p.product_name, SUM(oi.quantity) as total_qty
            FROM products p
            JOIN order_items oi ON p.product_id = oi.product_id
            JOIN orders o ON oi.order_id = o.order_id
            WHERE o.status IN ('paid','shipped','completed')
            GROUP BY p.product_id, p.product_name
            ORDER BY total_qty DESC, p.product_name ASC
            LIMIT 10
        """,
        "check_type": "top_n",
    },
    {
        "id": "R03",
        "category": "ranking",
        "question": "订单量最多的前5个省份是哪些？",
        "expected_tables": ["orders"],
        "validation_sql": """
            SELECT shipping_province, COUNT(*) as order_count
            FROM orders
            WHERE status IN ('paid','shipped','completed')
            GROUP BY shipping_province
            ORDER BY order_count DESC LIMIT 5
        """,
        "check_type": "top_n",
    },
    {
        "id": "R04",
        "category": "ranking",
        "question": "评分最低的前5个商品",
        "expected_tables": ["products", "reviews"],
        "validation_sql": """
            SELECT p.product_name, ROUND(AVG(r.rating), 2) as avg_rating
            FROM products p JOIN reviews r ON p.product_id = r.product_id
            GROUP BY p.product_id ORDER BY avg_rating ASC LIMIT 5
        """,
        "check_type": "top_n",
    },

    # ===== 时间过滤 (Time-based) =====
    {
        "id": "T01",
        "category": "time",
        "question": "最近30天的订单总金额是多少？",
        "expected_tables": ["orders"],
        "validation_sql": """
            SELECT ROUND(SUM(total_amount), 2) as total
            FROM orders
            WHERE order_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
            AND status IN ('paid','shipped','completed')
        """,
        "check_type": "numeric_approx",
    },
    {
        "id": "T02",
        "category": "time",
        "question": "最近3个月每个月的订单量和销售额分别是多少？",
        "expected_tables": ["orders"],
        "validation_sql": """
            SELECT DATE_FORMAT(order_date, '%Y-%m') as month,
                   COUNT(*) as order_count,
                   ROUND(SUM(total_amount), 2) as revenue
            FROM orders
            WHERE status IN ('paid','shipped','completed')
              AND order_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
            GROUP BY month ORDER BY month
        """,
        "check_type": "multi_row",
    },
    {
        "id": "T03",
        "category": "time",
        "question": "最近90天和前90天的销售额对比",
        "expected_tables": ["orders"],
        "validation_sql": """
            SELECT
                CASE
                  WHEN order_date >= DATE_SUB(CURDATE(), INTERVAL 90 DAY)
                  THEN '最近90天'
                  ELSE '前90天'
                END as period,
                ROUND(SUM(total_amount), 2) as revenue
            FROM orders
            WHERE status IN ('paid','shipped','completed')
              AND order_date >= DATE_SUB(CURDATE(), INTERVAL 180 DAY)
            GROUP BY period ORDER BY period
        """,
        "check_type": "multi_row",
    },

    # ===== 多表关联 (Multi-table JOIN) =====
    {
        "id": "J01",
        "category": "join",
        "question": "电子产品分类下销量最高的品牌是哪个？",
        "expected_tables": ["categories", "products", "order_items"],
        "validation_sql": """
            SELECT p.brand, SUM(oi.quantity) as total_qty
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories c ON p.category_id = c.category_id
            WHERE c.category_name = '电子产品'
              AND o.status IN ('paid','shipped','completed')
            GROUP BY p.brand ORDER BY total_qty DESC LIMIT 1
        """,
        "check_type": "top_n",
    },
    {
        "id": "J02",
        "category": "join",
        "question": "钻石会员客户的客单价是多少？（GMV / 成交订单数）",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT ROUND(
                SUM(oi.subtotal) / COUNT(DISTINCT o.order_id),
                2
            ) as avg_spent
            FROM customers c
            JOIN orders o ON c.customer_id = o.customer_id
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE c.vip_level = 3
              AND o.status IN ('paid','shipped','completed')
        """,
        "check_type": "numeric_approx",
    },
    {
        "id": "J03",
        "category": "join",
        "question": "哪些客户下过超过5个订单？",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT c.name, COUNT(*) as order_count
            FROM customers c JOIN orders o ON c.customer_id = o.customer_id
            GROUP BY c.customer_id HAVING order_count > 5
            ORDER BY order_count DESC LIMIT 20
        """,
        "check_type": "multi_row",
    },
    {
        "id": "J04",
        "category": "join",
        "question": "广东省客户贡献了多少销售额？",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT ROUND(SUM(o.total_amount), 2) as revenue
            FROM customers c JOIN orders o ON c.customer_id = o.customer_id
            WHERE c.province = '广东' AND o.status IN ('paid','shipped','completed')
        """,
        "check_type": "numeric_approx",
    },
    {
        "id": "J05",
        "category": "join",
        "question": "按省份和商品分类两个维度统计销售额，输出省份、分类、销售额三列，按销售额降序取前20",
        "expected_tables": ["customers", "orders", "order_items", "products", "categories"],
        "validation_sql": """
            SELECT o.shipping_province AS province,
                   cat.category_name,
                   ROUND(SUM(oi.subtotal), 2) AS sales
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            JOIN products p ON oi.product_id = p.product_id
            JOIN categories cat ON p.category_id = cat.category_id
            WHERE o.status IN ('paid','shipped','completed')
            GROUP BY o.shipping_province, cat.category_name
            ORDER BY sales DESC
            LIMIT 20
        """,
        "check_type": "multi_row",
    },

    # ===== 复杂分析 (Complex) =====
    {
        "id": "C01",
        "category": "complex",
        "question": "客户的复购率是多少？（下过2次及以上订单的客户占比）",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT
                ROUND(
                    SUM(CASE WHEN order_count >= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2
                ) as repurchase_rate
            FROM (
                SELECT customer_id, COUNT(*) as order_count
                FROM orders WHERE status IN ('paid','shipped','completed')
                GROUP BY customer_id
            ) t
        """,
        "check_type": "numeric_approx",
    },
    {
        "id": "C02",
        "category": "complex",
        "question": "各VIP等级客户的数量和平均消费金额",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            SELECT c.vip_level,
                   COUNT(DISTINCT c.customer_id) as customer_count,
                   ROUND(
                       SUM(COALESCE(t.customer_spent, 0)) /
                       COUNT(DISTINCT c.customer_id),
                       2
                   ) as avg_spent
            FROM customers c
            LEFT JOIN (
                SELECT o.customer_id, SUM(oi.subtotal) as customer_spent
                FROM orders o
                JOIN order_items oi ON o.order_id = oi.order_id
                WHERE o.status IN ('paid','shipped','completed')
                GROUP BY o.customer_id
            ) t ON c.customer_id = t.customer_id
            GROUP BY c.vip_level ORDER BY vip_level
        """,
        "check_type": "multi_row",
    },
    {
        "id": "C03",
        "category": "complex",
        "question": "按“已取消订单商品数量 / 全部订单商品数量”计算商品退货率，筛选总数量不少于5的商品，按退货率降序取前10",
        "expected_tables": ["products", "order_items", "orders"],
        "validation_sql": """
            SELECT p.product_name,
                   SUM(CASE WHEN o.status = 'cancelled' THEN oi.quantity ELSE 0 END) as cancelled_count,
                   SUM(oi.quantity) as total_count,
                   ROUND(
                       SUM(CASE WHEN o.status = 'cancelled' THEN oi.quantity ELSE 0 END)
                       * 100.0 / SUM(oi.quantity),
                       2
                   ) as cancel_rate
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN orders o ON oi.order_id = o.order_id
            GROUP BY p.product_id
            HAVING SUM(oi.quantity) >= 5
            ORDER BY cancel_rate DESC LIMIT 10
        """,
        "check_type": "multi_row",
    },
    {
        "id": "C04",
        "category": "complex",
        "question": "分析每个月的客户新增数量和老客户回购数量",
        "expected_tables": ["customers", "orders"],
        "validation_sql": """
            WITH valid_orders AS (
                SELECT o.customer_id,
                       DATE_FORMAT(o.order_date, '%Y-%m') as ym,
                       o.order_date
                FROM orders o
                WHERE o.status IN ('paid','shipped','completed')
            ),
            first_order AS (
                SELECT customer_id, MIN(order_date) as first_date
                FROM valid_orders
                GROUP BY customer_id
            )
            SELECT v.ym as month,
                   COUNT(DISTINCT CASE
                       WHEN DATE_FORMAT(f.first_date, '%Y-%m') = v.ym
                       THEN v.customer_id END) as new_customers,
                   COUNT(DISTINCT CASE
                       WHEN DATE_FORMAT(f.first_date, '%Y-%m') < v.ym
                       THEN v.customer_id END) as returning_customers
            FROM valid_orders v
            JOIN first_order f ON v.customer_id = f.customer_id
            GROUP BY v.ym
            ORDER BY v.ym
        """,
        "check_type": "multi_row",
    },
    {
        "id": "C05",
        "category": "complex",
        "question": "使用支付宝支付和使用微信支付的客户，在消费金额上有什么差异？",
        "expected_tables": ["payments", "orders", "customers"],
        "validation_sql": """
            SELECT p.payment_method,
                   COUNT(DISTINCT o.customer_id) as customer_count,
                   ROUND(AVG(o.total_amount), 2) as avg_amount,
                   ROUND(SUM(o.total_amount), 2) as total_amount
            FROM payments p
            JOIN orders o ON p.order_id = o.order_id
            WHERE p.payment_method IN ('alipay', 'wechat') AND p.status = 'completed'
            GROUP BY p.payment_method
        """,
        "check_type": "multi_row",
    },
]
