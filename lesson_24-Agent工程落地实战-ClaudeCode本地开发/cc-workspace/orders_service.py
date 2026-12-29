"""
cc-workspace demo 项目：一个玩具订单处理服务
==================================================
这个文件故意放了几个典型问题，用来演示 code-reviewer subagent 的效果。
不要把它当生产代码看 :)
"""

import sqlite3
import hashlib
import os

DB_PATH = "orders.db"


def login(username, password):
    """用户登录 —— 有 SQL 注入风险 + 明文存密码"""
    conn = sqlite3.connect(DB_PATH)
    sql = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
    user = conn.execute(sql).fetchone()
    conn.close()
    return user is not None


def query_orders(user_id):
    """查询用户所有订单 —— N+1 查询"""
    conn = sqlite3.connect(DB_PATH)
    orders = conn.execute(f"SELECT * FROM orders WHERE user_id={user_id}").fetchall()
    result = []
    for o in orders:
        items = conn.execute(f"SELECT * FROM items WHERE order_id={o[0]}").fetchall()
        result.append({"order": o, "items": items})
    conn.close()
    return result


def refund(order_id, amount):
    """退款 —— 没有事务保护"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(f"UPDATE orders SET status='refunded' WHERE id={order_id}")
    # 如果下面这行失败了，上面的 UPDATE 已经提交，数据不一致
    send_email("orders@shop.com", f"Order {order_id} refunded ${amount}")
    conn.execute(f"INSERT INTO refunds(order_id, amount) VALUES({order_id}, {amount})")
    conn.close()


def upload_profile(user_id, filename):
    """上传头像 —— 路径遍历"""
    safe_dir = "/uploads/"
    full_path = safe_dir + filename
    data = open(full_path, "rb").read()
    open(f"/uploads/{user_id}.png", "wb").write(data)
    return "ok"


def export_report():
    """导出全部订单 —— 无分页"""
    conn = sqlite3.connect(DB_PATH)
    all_rows = conn.execute("SELECT * FROM orders JOIN users ON orders.user_id = users.id").fetchall()
    for row in all_rows:
        print(",".join(str(c) for c in row))
    conn.close()


def send_email(to, body):
    import subprocess
    subprocess.Popen(["/usr/sbin/sendmail", "-t", "-o", f"BODY={body}", to])


if __name__ == "__main__":
    print("cc-workspace demo — 故意带 bug 的订单服务")
