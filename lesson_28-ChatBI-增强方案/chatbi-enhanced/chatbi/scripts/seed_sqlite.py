"""SQLite Demo 种子：七表 + 可复现的华东/华南手机 GMV 样例。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
  customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  gender TEXT,
  age INTEGER,
  city TEXT,
  province TEXT,
  phone TEXT,
  email TEXT,
  register_date TEXT,
  vip_level INTEGER DEFAULT 0
);

CREATE TABLE categories (
  category_id INTEGER PRIMARY KEY AUTOINCREMENT,
  category_name TEXT NOT NULL,
  parent_id INTEGER,
  description TEXT
);

CREATE TABLE products (
  product_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_name TEXT NOT NULL,
  category_id INTEGER,
  brand TEXT,
  price REAL NOT NULL,
  cost_price REAL,
  stock INTEGER DEFAULT 0,
  create_date TEXT,
  status TEXT DEFAULT 'active',
  FOREIGN KEY (category_id) REFERENCES categories(category_id)
);

CREATE TABLE orders (
  order_id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER,
  order_date TEXT NOT NULL,
  total_amount REAL NOT NULL,
  status TEXT DEFAULT 'pending',
  shipping_address TEXT,
  shipping_city TEXT,
  shipping_province TEXT,
  FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
  item_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER,
  product_id INTEGER,
  quantity INTEGER NOT NULL,
  unit_price REAL NOT NULL,
  discount REAL DEFAULT 0,
  subtotal REAL NOT NULL,
  FOREIGN KEY (order_id) REFERENCES orders(order_id),
  FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE payments (
  payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER,
  payment_date TEXT,
  payment_method TEXT,
  amount REAL NOT NULL,
  status TEXT DEFAULT 'pending',
  FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE reviews (
  review_id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER,
  customer_id INTEGER,
  order_id INTEGER,
  rating INTEGER,
  review_text TEXT,
  review_date TEXT,
  FOREIGN KEY (product_id) REFERENCES products(product_id),
  FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
  FOREIGN KEY (order_id) REFERENCES orders(order_id)
);
"""


def seed_sqlite(db_path: str, now: datetime | None = None) -> dict:
    """写入确定性样例。上周华东手机 GMV = 15000；华南 = 8000。"""
    now = now or datetime.now()
    current_monday = now - timedelta(days=now.weekday())
    previous_week_start = current_monday - timedelta(days=7)
    last_week = (
        previous_week_start + timedelta(days=2)
    ).replace(hour=10, minute=0, second=0).strftime("%Y-%m-%d %H:%M:%S")
    old = (now - timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)

    conn.executemany(
        "INSERT INTO customers (name, gender, age, city, province, vip_level) VALUES (?,?,?,?,?,?)",
        [
            ("张三", "男", 30, "上海", "上海", 2),
            ("李四", "女", 28, "杭州", "浙江", 1),
            ("王五", "男", 35, "广州", "广东", 3),
            ("赵六", "女", 26, "南京", "江苏", 0),
        ],
    )
    conn.executemany(
        "INSERT INTO categories (category_name, parent_id, description) VALUES (?,?,?)",
        [
            ("手机", None, "智能手机"),
            ("平板", None, "平板电脑"),
            ("电子产品", None, "数码配件"),
            ("服装", None, "服饰鞋帽"),
        ],
    )
    conn.executemany(
        "INSERT INTO products (product_name, category_id, brand, price, cost_price, stock, status) "
        "VALUES (?,?,?,?,?,?,?)",
        [
            ("Mate 手机", 1, "华为", 4999, 3000, 100, "active"),
            ("数字手机", 1, "小米", 2999, 1800, 80, "active"),
            ("平板 Air", 2, "苹果", 3999, 2500, 50, "active"),
            ("蓝牙耳机", 3, "华为", 399, 150, 200, "active"),
        ],
    )

    # 1 华东上海 手机 上周 paid 10000
    # 2 华东江苏 手机 上周 paid 5000  → 华东手机 GMV=15000
    # 3 华南广东 手机 上周 paid 8000  → 华南手机 GMV=8000
    # 4 华东上海 平板 上周 paid 3000  （品类不同）
    # 5 华东上海 手机 上周 cancelled 9999（口径排除）
    # 6 华东上海 手机 上月 paid 20000（时间不同）
    orders = [
        (1, last_week, 10000, "paid", "上海路1号", "上海", "上海"),
        (4, last_week, 5000, "paid", "南京路2号", "南京", "江苏"),
        (3, last_week, 8000, "paid", "广州路3号", "广州", "广东"),
        (1, last_week, 3000, "paid", "上海路1号", "上海", "上海"),
        (2, last_week, 9999, "cancelled", "杭州路4号", "杭州", "浙江"),
        (1, old, 20000, "completed", "上海路1号", "上海", "上海"),
    ]
    conn.executemany(
        "INSERT INTO orders (customer_id, order_date, total_amount, status, "
        "shipping_address, shipping_city, shipping_province) VALUES (?,?,?,?,?,?,?)",
        orders,
    )
    items = [
        (1, 1, 2, 5000, 0, 10000),   # 华为手机
        (2, 2, 1, 5000, 0, 5000),    # 小米手机
        (3, 1, 1, 8000, 0, 8000),    # 华南华为手机
        (4, 3, 1, 3000, 0, 3000),    # 平板
        (5, 1, 2, 5000, 0, 9999),    # 取消
        (6, 1, 4, 5000, 0, 20000),   # 旧单
    ]
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, quantity, unit_price, discount, subtotal) "
        "VALUES (?,?,?,?,?,?)",
        items,
    )
    conn.executemany(
        "INSERT INTO payments (order_id, payment_date, payment_method, amount, status) VALUES (?,?,?,?,?)",
        [
            (1, last_week, "alipay", 10000, "completed"),
            (2, last_week, "wechat", 5000, "completed"),
            (3, last_week, "alipay", 8000, "completed"),
            (4, last_week, "alipay", 3000, "completed"),
            (5, last_week, "alipay", 9999, "refunded"),
            (6, old, "wechat", 20000, "completed"),
        ],
    )
    conn.execute(
        "INSERT INTO reviews (product_id, customer_id, order_id, rating, review_text, review_date) "
        "VALUES (1,1,1,5,'很好',?)",
        (last_week,),
    )
    conn.commit()
    conn.close()
    return {
        "east_china_phone_gmv": 15000.0,
        "south_china_phone_gmv": 8000.0,
        "huawei_active": 2,
    }


def main():
    import argparse
    from chatbi.config import DB_CONFIG

    parser = argparse.ArgumentParser()
    parser.add_argument("--path", default=DB_CONFIG["sqlite_path"])
    args = parser.parse_args()
    stats = seed_sqlite(args.path)
    print(f"✅ SQLite Demo 已写入: {args.path}")
    print(f"   上周华东手机 GMV Gold = {stats['east_china_phone_gmv']}")
    print(f"   上周华南手机 GMV Gold = {stats['south_china_phone_gmv']}")


if __name__ == "__main__":
    main()
