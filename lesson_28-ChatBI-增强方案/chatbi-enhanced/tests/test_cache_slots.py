from chatbi.gateway.gateway import (
    extract_slots,
    skeleton_of,
    merge_slots,
    SemanticCache,
    sql_to_template,
    fill_sql_template,
    rewrite_sql_for_dialect,
)


def test_extract_gmv_slots():
    slots = extract_slots("上周华东手机类 GMV 是多少？")
    assert slots["time"] == "上周"
    assert slots["region"] == "华东"
    assert slots["category"] == "手机"
    assert slots["metric"] == "GMV"
    assert "上海" in slots["region_values"]


def test_skeleton_same_for_region_swap():
    q1 = "上周华东手机类 GMV 是多少？"
    q2 = "上周华南手机类 GMV 是多少？"
    s1 = skeleton_of(q1)
    s2 = skeleton_of(q2)
    assert s1 == s2
    assert "{地区}" in s1
    assert "{指标}" in s1


def test_skeleton_diff_when_metric_changes():
    s1 = skeleton_of("上周华东 GMV")
    s2 = skeleton_of("上周华东退款金额")
    assert s1 != s2


def test_merge_slots_inherit_and_override():
    prev = extract_slots("上周华东手机类 GMV 是多少？")
    cur = extract_slots("那华南呢？")
    merged = merge_slots(prev, cur)
    assert merged["region"] == "华南"
    assert merged["category"] == "手机"
    assert merged["metric"] == "GMV"
    assert merged["time"] == "上周"


def test_sql_template_tolerates_spaced_in_list():
    slots = extract_slots("上周华东手机类 GMV 是多少？")
    sql = (
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "WHERE o.shipping_province IN ('上海', '江苏', '浙江', '安徽', '福建', '江西', '山东') "
        "AND c.category_name = '手机'"
    )
    tpl = sql_to_template(sql, slots)
    assert "{地区省列表}" in tpl
    assert "上海" not in tpl
    filled = fill_sql_template(tpl, extract_slots("上周华南手机类 GMV 是多少？"))
    assert filled and "广东" in filled
    assert "上海" not in filled


def test_semantic_cache_hit_and_miss():
    cache = SemanticCache()
    slots1 = extract_slots("上周华东手机类 GMV 是多少？")
    sql = (
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "JOIN order_items oi ON o.order_id = oi.order_id "
        "WHERE o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东')"
    )
    cache.admit("上周华东手机类 GMV 是多少？", slots1, sql, first_pass=True)

    slots2 = extract_slots("上周华南手机类 GMV 是多少？")
    hit = cache.lookup("上周华南手机类 GMV 是多少？", slots2)
    assert hit and hit["hit"]
    assert "广东" in hit["sql"]
    assert "上海" not in hit["sql"]

    slots3 = extract_slots("上周华东退款金额")
    miss = cache.lookup("上周华东退款金额", slots3)
    assert miss is None


def test_semantic_cache_spaced_in_list():
    cache = SemanticCache()
    slots1 = extract_slots("上周华东手机类 GMV 是多少？")
    sql = (
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "WHERE o.shipping_province IN ('上海', '江苏', '浙江', '安徽', '福建', '江西', '山东')"
    )
    cache.admit("上周华东手机类 GMV 是多少？", slots1, sql, first_pass=True)
    hit = cache.lookup("上周华南手机类 GMV 是多少？", extract_slots("上周华南手机类 GMV 是多少？"))
    assert hit and "广东" in hit["sql"]
    assert "上海" not in hit["sql"]


def test_province_slot_is_tighter_than_region():
    slots = extract_slots("上周上海手机类 GMV 是多少？")
    assert slots["province"] == "上海"
    assert slots["region"] == "华东"
    assert slots["region_values"] == ["上海"]


def test_merge_drops_stale_province_when_region_changes():
    prev = extract_slots("上周上海手机类 GMV 是多少？")
    cur = extract_slots("那华南呢？")
    merged = merge_slots(prev, cur)
    assert merged["region"] == "华南"
    assert "province" not in merged
    assert "广东" in merged["region_values"]


def test_cache_time_slot_must_rewrite_or_miss():
    cache = SemanticCache()
    slots_week = extract_slots("上周华东手机类 GMV 是多少？")
    sql = (
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.order_date >= "
            "DATE('now', 'localtime', '-6 days', 'weekday 1', '-7 day') "
            "AND o.order_date < "
            "DATE('now', 'localtime', '-6 days', 'weekday 1') "
        "AND o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东') "
        "AND c.category_name = '手机'"
    )
    cache.admit("上周华东手机类 GMV 是多少？", slots_week, sql, first_pass=True)
    hit_region = cache.lookup("上周华南手机类 GMV 是多少？", extract_slots("上周华南手机类 GMV 是多少？"))
    assert hit_region and "广东" in hit_region["sql"]
    assert "{时间条件" not in hit_region["sql"]
    yesterday = extract_slots("昨天华东手机类 GMV 是多少？")
    hit_time = cache.lookup("昨天华东手机类 GMV 是多少？", yesterday)
    assert hit_time and hit_time["hit"]
    assert "-7 day" not in hit_time["sql"]
    assert "-1 day" in hit_time["sql"] or "INTERVAL -1" in hit_time["sql"]


def test_rewrite_sql_dates_for_mysql():
    sql = "SELECT 1 WHERE d >= DATE('now', '-7 day') AND d < DATE('now')"
    out = rewrite_sql_for_dialect(sql, "mysql")
    assert "DATE_ADD" in out
    assert "CURDATE()" in out
    assert "DATE('now'" not in out
    assert rewrite_sql_for_dialect(sql, "sqlite") == sql
