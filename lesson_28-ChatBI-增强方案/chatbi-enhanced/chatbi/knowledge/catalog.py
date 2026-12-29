"""电商七表目录：表/列注释、主键外键。压缩与血缘只认这份清单。"""

TABLE_CATALOG = {
    "customers": {
        "comment": "客户信息表，存储客户基本资料、注册信息和会员等级",
        "columns": {
            "customer_id": {"type": "INT", "pk": True, "comment": "客户ID"},
            "name": {"type": "VARCHAR(50)", "comment": "客户姓名"},
            "gender": {"type": "VARCHAR(10)", "comment": "性别"},
            "age": {"type": "INT", "comment": "年龄"},
            "city": {"type": "VARCHAR(50)", "comment": "所在城市"},
            "province": {"type": "VARCHAR(50)", "comment": "所在省份"},
            "phone": {"type": "VARCHAR(20)", "comment": "手机号"},
            "email": {"type": "VARCHAR(100)", "comment": "邮箱"},
            "register_date": {"type": "DATE", "comment": "注册日期"},
            "vip_level": {
                "type": "INT",
                "comment": "会员等级(0-普通,1-银卡,2-金卡,3-钻石)",
            },
        },
    },
    "categories": {
        "comment": "商品分类表，存储商品的分类层级结构",
        "columns": {
            "category_id": {"type": "INT", "pk": True, "comment": "分类ID"},
            "category_name": {"type": "VARCHAR(50)", "comment": "分类名称"},
            "parent_id": {"type": "INT", "comment": "父分类ID"},
            "description": {"type": "VARCHAR(200)", "comment": "分类描述"},
        },
    },
    "products": {
        "comment": "商品信息表，存储商品名称、价格、品牌、库存等",
        "columns": {
            "product_id": {"type": "INT", "pk": True, "comment": "商品ID"},
            "product_name": {"type": "VARCHAR(200)", "comment": "商品名称"},
            "category_id": {
                "type": "INT",
                "fk": ("categories", "category_id"),
                "comment": "所属分类ID",
            },
            "brand": {"type": "VARCHAR(50)", "comment": "品牌"},
            "price": {"type": "DECIMAL(10,2)", "comment": "单价"},
            "cost_price": {"type": "DECIMAL(10,2)", "comment": "成本价"},
            "stock": {"type": "INT", "comment": "库存数量"},
            "create_date": {"type": "DATE", "comment": "上架日期"},
            "status": {
                "type": "VARCHAR(20)",
                "comment": "状态(active-在售, inactive-下架)",
            },
        },
    },
    "orders": {
        "comment": "订单主表，存储下单时间、订单金额、订单状态、收货省市",
        "columns": {
            "order_id": {"type": "INT", "pk": True, "comment": "订单ID"},
            "customer_id": {
                "type": "INT",
                "fk": ("customers", "customer_id"),
                "comment": "客户ID",
            },
            "order_date": {"type": "DATETIME", "comment": "下单时间"},
            "total_amount": {"type": "DECIMAL(12,2)", "comment": "订单总金额"},
            "status": {
                "type": "VARCHAR(20)",
                "comment": "订单状态 pending/paid/shipped/completed/cancelled",
            },
            "shipping_address": {"type": "VARCHAR(200)", "comment": "收货地址"},
            "shipping_city": {"type": "VARCHAR(50)", "comment": "收货城市"},
            "shipping_province": {"type": "VARCHAR(50)", "comment": "收货省份"},
        },
    },
    "order_items": {
        "comment": "订单明细表，存储购买数量、小计金额、关联商品",
        "columns": {
            "item_id": {"type": "INT", "pk": True, "comment": "明细ID"},
            "order_id": {
                "type": "INT",
                "fk": ("orders", "order_id"),
                "comment": "订单ID",
            },
            "product_id": {
                "type": "INT",
                "fk": ("products", "product_id"),
                "comment": "商品ID",
            },
            "quantity": {"type": "INT", "comment": "购买数量"},
            "unit_price": {"type": "DECIMAL(10,2)", "comment": "购买时单价"},
            "discount": {"type": "DECIMAL(5,2)", "comment": "折扣金额"},
            "subtotal": {"type": "DECIMAL(12,2)", "comment": "明细小计金额"},
        },
    },
    "payments": {
        "comment": "支付记录表，存储订单的支付方式和状态",
        "columns": {
            "payment_id": {"type": "INT", "pk": True, "comment": "支付ID"},
            "order_id": {
                "type": "INT",
                "fk": ("orders", "order_id"),
                "comment": "订单ID",
            },
            "payment_date": {"type": "DATETIME", "comment": "支付时间"},
            "payment_method": {
                "type": "VARCHAR(20)",
                "comment": "支付方式 alipay/wechat/credit_card/bank_transfer",
            },
            "amount": {"type": "DECIMAL(12,2)", "comment": "支付金额"},
            "status": {
                "type": "VARCHAR(20)",
                "comment": "支付状态 pending/completed/refunded",
            },
        },
    },
    "reviews": {
        "comment": "商品评价表，存储客户对商品的评分和评论",
        "columns": {
            "review_id": {"type": "INT", "pk": True, "comment": "评价ID"},
            "product_id": {
                "type": "INT",
                "fk": ("products", "product_id"),
                "comment": "商品ID",
            },
            "customer_id": {
                "type": "INT",
                "fk": ("customers", "customer_id"),
                "comment": "客户ID",
            },
            "order_id": {
                "type": "INT",
                "fk": ("orders", "order_id"),
                "comment": "订单ID",
            },
            "rating": {"type": "INT", "comment": "评分(1-5)"},
            "review_text": {"type": "TEXT", "comment": "评价内容"},
            "review_date": {"type": "DATETIME", "comment": "评价时间"},
        },
    },
}

FOREIGN_KEYS = [
    ("products", "category_id", "categories", "category_id"),
    ("orders", "customer_id", "customers", "customer_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "product_id", "products", "product_id"),
    ("payments", "order_id", "orders", "order_id"),
    ("reviews", "product_id", "products", "product_id"),
    ("reviews", "customer_id", "customers", "customer_id"),
    ("reviews", "order_id", "orders", "order_id"),
]


def pk_columns(table: str) -> list[str]:
    cols = TABLE_CATALOG[table]["columns"]
    return [name for name, meta in cols.items() if meta.get("pk")]


def fk_columns(table: str) -> list[str]:
    cols = TABLE_CATALOG[table]["columns"]
    return [name for name, meta in cols.items() if meta.get("fk")]


def column_comment(table: str, column: str) -> str:
    return TABLE_CATALOG[table]["columns"][column].get("comment", "")
