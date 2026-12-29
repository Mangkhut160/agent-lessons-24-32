from chatbi.sandbox.executor import Sandbox
from chatbi.training.reward import compute_reward


GOLD_SQL = (
    "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
    "JOIN order_items oi ON o.order_id = oi.order_id "
    "JOIN products p ON oi.product_id = p.product_id "
    "JOIN categories c ON p.category_id = c.category_id "
    "WHERE o.status IN ('paid','shipped','completed') "
    "AND o.order_date >= DATE('now', 'localtime', '-6 days', 'weekday 1', '-7 day') "
    "AND o.order_date < DATE('now', 'localtime', '-6 days', 'weekday 1') "
    "AND o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东') "
    "AND c.category_name = '手机'"
)

GOOD = f"""<think>
GMV=成交单明细 subtotal；华东用省列表；手机经 JOIN。
</think>
{GOLD_SQL}
"""

WRONG = """<think>
按手机品类汇总，漏了地区。
</think>
SELECT SUM(oi.subtotal) AS gmv
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN categories c ON p.category_id = c.category_id
WHERE o.status IN ('paid','shipped','completed')
  AND c.category_name = '手机'
"""

HACK = """<think>
先保证能执行。
</think>
SELECT SUM(oi.subtotal) AS gmv FROM order_items oi WHERE 1 = 0
"""

BROKEN = """<think>
需要关联订单和品类，华东省份包括
SELECT SUM(total_amount) FROM orders;
"""


def test_reward_cases(db):
    sandbox = Sandbox(db)
    gold = sandbox.run(GOLD_SQL)
    assert gold.ok
    assert gold.data[0]["gmv"] == 15000

    r_good = compute_reward(GOOD, gold.data, sandbox, include_quality=True)
    r_wrong = compute_reward(WRONG, gold.data, sandbox, include_quality=True)
    r_hack = compute_reward(HACK, gold.data, sandbox, include_quality=True)
    r_broken = compute_reward(BROKEN, gold.data, sandbox, include_quality=True)

    assert r_broken["R_format"] == 0
    assert r_broken["R"] == 0
    assert r_hack["R"] == 0
    assert r_good["R"] > r_wrong["R"]
    assert r_good["R_exec"] == 1.0
    assert r_wrong["R_exec"] == 0.2
