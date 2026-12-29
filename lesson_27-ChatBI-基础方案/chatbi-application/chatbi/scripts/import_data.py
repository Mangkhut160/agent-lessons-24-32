"""
电商数据库数据导入脚本
从 data/ 目录下的源数据文件加载电商业务数据，导入到 MySQL 数据库。

数据文件:
    data/names.json             - 客户姓名（姓氏、名字、拼音映射）
    data/provinces_cities.json  - 省份-城市映射
    data/products_catalog.json  - 商品分类、品牌、商品目录
    data/review_templates.json  - 评价文本模板
    data/order_config.json      - 订单/支付/评分等配置参数

用法:
    python -m chatbi.scripts.import_data              # 默认生成完整数据
    python -m chatbi.scripts.import_data --small      # 生成小规模数据（用于快速测试）
"""

import os
import json
import random
import re
import string
import argparse
from datetime import datetime, timedelta
from decimal import Decimal

import pymysql

from chatbi.config import DB_CONFIG

random.seed(42)

# ==================== 数据文件路径 ====================

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'data',
)


def load_json(filename):
    """从 data/ 目录加载 JSON 文件"""
    filepath = os.path.join(DATA_DIR, filename)
    with open(filepath, 'r', encoding='utf-8') as f:
        return json.load(f)


# ==================== 加载源数据 ====================

_names_data = load_json('names.json')
SURNAMES = _names_data['surnames']
GIVEN_NAMES = _names_data['given_names']
SURNAME_PINYIN = _names_data['surname_pinyin']

PROVINCES_CITIES = load_json('provinces_cities.json')

CATEGORIES = load_json('products_catalog.json')

REVIEW_TEMPLATES = {int(k): v for k, v in load_json('review_templates.json').items()}

_order_config = load_json('order_config.json')
ORDER_STATUSES = _order_config['order_statuses']['values']
ORDER_STATUS_WEIGHTS = _order_config['order_statuses']['weights']
PAYMENT_METHODS = _order_config['payment_methods']['values']
PAYMENT_METHOD_WEIGHTS = _order_config['payment_methods']['weights']
ORDER_ITEM_COUNTS = _order_config['order_item_counts']['values']
ORDER_ITEM_WEIGHTS = _order_config['order_item_counts']['weights']
QUANTITY_CHOICES = _order_config['quantity_choices']['values']
QUANTITY_WEIGHTS = _order_config['quantity_choices']['weights']
DISCOUNT_CHOICES = _order_config['discount_choices']
VIP_LEVELS = _order_config['vip_levels']['values']
VIP_WEIGHTS = _order_config['vip_levels']['weights']
RATING_CHOICES = _order_config['rating_choices']['values']
RATING_WEIGHTS = _order_config['rating_choices']['weights']
PRODUCT_STATUS_VALUES = _order_config['product_status']['values']
PRODUCT_STATUS_WEIGHTS = _order_config['product_status']['weights']
PHONE_PREFIXES = _order_config['phone_prefixes']
EMAIL_DOMAINS = _order_config['email_domains']


# ==================== 工具函数 ====================

def random_date(start, end):
    """生成随机日期"""
    delta = end - start
    random_days = random.randint(0, delta.days)
    return start + timedelta(days=random_days)


def random_datetime(start, end):
    """生成随机日期时间"""
    delta = end - start
    random_seconds = random.randint(0, int(delta.total_seconds()))
    return start + timedelta(seconds=random_seconds)


def random_phone():
    """生成随机手机号"""
    return random.choice(PHONE_PREFIXES) + ''.join(random.choices(string.digits, k=8))


def random_email(name_pinyin):
    """生成随机邮箱"""
    suffix = ''.join(random.choices(string.digits, k=random.randint(3, 6)))
    return f"{name_pinyin}{suffix}@{random.choice(EMAIL_DOMAINS)}"


def pinyin_approx(char):
    """简易拼音映射（用于生成邮箱）"""
    return SURNAME_PINYIN.get(char, 'user')


# ==================== 数据生成 ====================

def generate_customers(cursor, count):
    """生成客户数据"""
    print(f"  生成 {count} 条客户数据...")
    customers = []
    for i in range(count):
        surname = random.choice(SURNAMES)
        given = random.choice(GIVEN_NAMES)
        name = surname + given
        gender = random.choice(['男', '女'])
        age = random.randint(18, 65)
        province = random.choice(list(PROVINCES_CITIES.keys()))
        city = random.choice(PROVINCES_CITIES[province])
        phone = random_phone()
        email = random_email(pinyin_approx(surname))
        register_date = random_date(datetime(2022, 1, 1), datetime(2025, 1, 1))
        vip_level = random.choices(VIP_LEVELS, weights=VIP_WEIGHTS)[0]

        customers.append((name, gender, age, city, province, phone, email,
                          register_date.strftime('%Y-%m-%d'), vip_level))

    cursor.executemany(
        """INSERT INTO customers (name, gender, age, city, province, phone, email,
           register_date, vip_level) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        customers,
    )
    return customers


def generate_categories_and_products(cursor):
    """生成分类和商品数据"""
    categories = []
    products = []
    now = datetime.now()
    cat_id = 1
    for cat_name, info in CATEGORIES.items():
        categories.append((cat_name, None, info['desc']))
        for prod in info['products']:
            brand = random.choice(info['brands'])
            price = round(random.uniform(prod['min_price'], prod['max_price']), 2)
            cost_price = round(price * random.uniform(0.3, 0.7), 2)
            stock = random.randint(10, 2000)
            create_date = random_date(
                now - timedelta(days=730),
                now - timedelta(days=1),
            )
            status = random.choices(PRODUCT_STATUS_VALUES, weights=PRODUCT_STATUS_WEIGHTS)[0]
            products.append((prod['name'], cat_id, brand, price, cost_price, stock,
                             create_date.strftime('%Y-%m-%d'), status))
        cat_id += 1

    print(f"  生成 {len(categories)} 条分类数据...")
    cursor.executemany(
        "INSERT INTO categories (category_name, parent_id, description) VALUES (%s,%s,%s)",
        categories,
    )

    print(f"  生成 {len(products)} 条商品数据...")
    cursor.executemany(
        """INSERT INTO products (product_name, category_id, brand, price, cost_price,
           stock, create_date, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        products,
    )
    return products


def generate_orders(cursor, customer_count, product_count, order_count):
    """生成订单和订单明细数据"""
    print(f"  生成 {order_count} 条订单数据...")

    # 预查询商品价格和ID
    cursor.execute("SELECT product_id, price FROM products WHERE status = 'active'")
    active_products = cursor.fetchall()
    if not active_products:
        print("  警告: 没有在售商品，跳过订单生成")
        return [], []

    orders = []
    order_items = []
    order_end = datetime.now()
    order_start = order_end - timedelta(days=365)

    for i in range(order_count):
        customer_id = random.randint(1, customer_count)

        order_date = random_datetime(order_start, order_end)
        month = order_date.month
        if month in [6, 11] and random.random() < 0.3:
            order_date = order_date.replace(
                day=random.randint(1, 28),
                hour=random.randint(0, 23),
            )

        status = random.choices(ORDER_STATUSES, weights=ORDER_STATUS_WEIGHTS)[0]
        shipping_province = random.choice(list(PROVINCES_CITIES.keys()))
        shipping_city = random.choice(PROVINCES_CITIES[shipping_province])
        shipping_address = f"{shipping_province}{shipping_city}某某路{random.randint(1,999)}号"

        num_items = random.choices(ORDER_ITEM_COUNTS, weights=ORDER_ITEM_WEIGHTS)[0]
        selected_products = random.sample(active_products, min(num_items, len(active_products)))

        total = Decimal('0')
        items_for_order = []
        for prod_id, prod_price in selected_products:
            quantity = random.choices(QUANTITY_CHOICES, weights=QUANTITY_WEIGHTS)[0]
            unit_price = Decimal(str(prod_price))
            discount = Decimal(str(round(random.choice(DISCOUNT_CHOICES), 2)))
            subtotal = max(Decimal('0'), unit_price * quantity - discount)
            total += subtotal
            items_for_order.append((prod_id, quantity, float(unit_price), float(discount), float(subtotal)))

        total = round(total, 2)
        orders.append((customer_id, order_date.strftime('%Y-%m-%d %H:%M:%S'),
                        float(total), status, shipping_address, shipping_city, shipping_province))

        order_items.append(items_for_order)

    # 批量插入订单
    cursor.executemany(
        """INSERT INTO orders (customer_id, order_date, total_amount, status,
           shipping_address, shipping_city, shipping_province)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        orders,
    )

    # executemany 后的 lastrowid 在不同 MySQL 驱动版本下可能指向首行或末行。
    # 直接查询本批次最小 order_id，避免批量插入后 order_items 关联到错误 ID。
    cursor.execute("SELECT MIN(order_id) FROM orders")
    first_id = cursor.fetchone()[0]

    # 批量插入订单明细
    all_items = []
    for idx, items in enumerate(order_items):
        oid = first_id + idx
        for prod_id, qty, uprice, disc, sub in items:
            all_items.append((oid, prod_id, qty, uprice, disc, sub))

    print(f"  生成 {len(all_items)} 条订单明细数据...")
    cursor.executemany(
        """INSERT INTO order_items (order_id, product_id, quantity, unit_price,
           discount, subtotal) VALUES (%s,%s,%s,%s,%s,%s)""",
        all_items,
    )

    return orders, all_items


def generate_payments(cursor, order_count):
    """生成支付记录"""
    cursor.execute("""
        SELECT order_id, total_amount, order_date, status FROM orders
        WHERE status IN ('paid', 'shipped', 'completed')
    """)
    payable_orders = cursor.fetchall()
    print(f"  生成 {len(payable_orders)} 条支付记录...")

    payments = []
    for oid, amount, order_date, status in payable_orders:
        if isinstance(order_date, str):
            order_date = datetime.strptime(order_date, '%Y-%m-%d %H:%M:%S')
        payment_date = order_date + timedelta(hours=random.uniform(0.1, 24))
        method = random.choices(PAYMENT_METHODS, weights=PAYMENT_METHOD_WEIGHTS)[0]

        if status == 'cancelled':
            pay_status = random.choices(['completed', 'refunded'], weights=[30, 70])[0]
        else:
            pay_status = 'completed'

        payments.append((oid, payment_date.strftime('%Y-%m-%d %H:%M:%S'),
                          method, float(amount), pay_status))

    cursor.executemany(
        """INSERT INTO payments (order_id, payment_date, payment_method, amount, status)
           VALUES (%s,%s,%s,%s,%s)""",
        payments,
    )
    return payments


def generate_reviews(cursor, order_count):
    """生成商品评价（约60%的已完成订单会产生评价）"""
    cursor.execute("""
        SELECT o.order_id, o.customer_id, oi.product_id, o.order_date
        FROM orders o
        JOIN order_items oi ON o.order_id = oi.order_id
        WHERE o.status = 'completed'
    """)
    reviewable = cursor.fetchall()

    review_count = int(len(reviewable) * 0.6)
    selected = random.sample(reviewable, min(review_count, len(reviewable)))
    print(f"  生成 {len(selected)} 条评价数据...")

    reviews = []
    for oid, cid, pid, order_date in selected:
        if isinstance(order_date, str):
            order_date = datetime.strptime(order_date, '%Y-%m-%d %H:%M:%S')
        review_date = order_date + timedelta(days=random.randint(1, 30))
        rating = random.choices(RATING_CHOICES, weights=RATING_WEIGHTS)[0]
        review_text = random.choice(REVIEW_TEMPLATES[rating])
        reviews.append((pid, cid, oid, rating, review_text,
                         review_date.strftime('%Y-%m-%d %H:%M:%S')))

    cursor.executemany(
        """INSERT INTO reviews (product_id, customer_id, order_id, rating,
           review_text, review_date) VALUES (%s,%s,%s,%s,%s,%s)""",
        reviews,
    )
    return reviews


# ==================== 主流程 ====================

def main():
    parser = argparse.ArgumentParser(description='电商数据库数据导入工具')
    parser.add_argument('--small', action='store_true', help='生成小规模数据（用于快速测试）')
    parser.add_argument('--host', default=DB_CONFIG['host'], help='MySQL 主机地址')
    parser.add_argument('--port', type=int, default=DB_CONFIG['port'], help='MySQL 端口')
    parser.add_argument('--user', default=DB_CONFIG['user'], help='MySQL 用户名')
    parser.add_argument('--password', default=DB_CONFIG['password'], help='MySQL 密码')
    parser.add_argument(
        '--database',
        default=DB_CONFIG['database'],
        help='目标数据库名',
    )
    args = parser.parse_args()

    if not re.fullmatch(r'[A-Za-z0-9_]+', args.database):
        print('数据库名只能包含字母、数字和下划线')
        return

    if args.small:
        customer_count, order_count = 100, 500
        print("=== 小规模数据模式 ===")
    else:
        customer_count, order_count = 500, 3000
        print("=== 完整数据模式 ===")

    print(f"\n连接 MySQL: {args.host}:{args.port}")

    try:
        conn = pymysql.connect(
            host=args.host, port=args.port,
            user=args.user, password=args.password,
            autocommit=False, charset='utf8mb4',
        )
    except pymysql.err.OperationalError as e:
        print(f"\n连接失败: {e}")
        print("请确保 MySQL 服务已启动，并先执行 schema.sql 创建数据库和表结构。")
        return

    cursor = conn.cursor()

    try:
        # 初始化数据库结构
        print("\n[1/7] 初始化数据库...")
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{args.database}` "
            "DEFAULT CHARACTER SET utf8mb4"
        )
        cursor.execute(f"USE `{args.database}`")
        # 禁用外键检查，避免批量导入时因依赖关系失败
        cursor.execute("SET FOREIGN_KEY_CHECKS = 0")

        # 读取并执行 schema.sql
        schema_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'sql', 'schema.sql',
        )
        if os.path.exists(schema_path):
            with open(schema_path, 'r', encoding='utf-8') as f:
                schema_sql = f.read()
            for statement in schema_sql.split(';'):
                # 移除注释行，只保留实际 SQL
                lines = [line for line in statement.split('\n') if not line.strip().startswith('--')]
                statement = '\n'.join(lines).strip()
                if statement and 'CREATE DATABASE' not in statement and 'USE' not in statement:
                    try:
                        cursor.execute(statement)
                    except Exception as e:
                        print(f"  ⚠️ SQL 执行警告: {e}")
        else:
            print(f"  ⚠️ 未找到 schema.sql: {schema_path}")

        # 生成数据
        print("\n[2/7] 导入客户数据...")
        generate_customers(cursor, customer_count)

        print("\n[3/7] 导入分类和商品数据...")
        generate_categories_and_products(cursor)

        print("\n[4/7] 导入订单和明细数据...")
        generate_orders(cursor, customer_count, 0, order_count)

        print("\n[5/7] 导入支付记录...")
        generate_payments(cursor, order_count)

        print("\n[6/7] 导入商品评价...")
        generate_reviews(cursor, order_count)

        # 提交事务
        conn.commit()
        # 恢复外键检查
        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")

        # 统计
        print("\n[7/7] 数据统计:")
        for table in ['customers', 'categories', 'products', 'orders', 'order_items', 'payments', 'reviews']:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"  {table}: {count} 条")

        print("\n✅ 数据导入完成！")

    except Exception as e:
        conn.rollback()
        print(f"\n❌ 数据导入失败: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cursor.close()
        conn.close()


if __name__ == '__main__':
    main()
