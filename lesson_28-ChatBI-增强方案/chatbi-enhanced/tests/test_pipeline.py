from chatbi.evaluation.runner import execution_match, run_engine_eval, run_product_eval
from chatbi.sandbox.executor import Sandbox
from chatbi.gateway.gateway import extract_slots


def test_gmv_pipeline(engine):
    result = engine.query("上周华东手机类 GMV 是多少？")
    assert result.success, result.error
    assert result.sql
    assert result.data
    gmv = list(result.data[0].values())[0]
    assert float(gmv) == 15000.0
    assert result.trace["fallback"] is True  # mock 模式走 Fallback
    assert "orders" in result.trace["tables"]
    assert result.trace["candidate_count"] == 1
    assert result.trace["schema_mode"] == "full_selected_tables"


def test_multi_turn_region_slot(engine):
    sid = "sess-1"
    first = engine.query("上周华东手机类 GMV 是多少？", session_id=sid)
    assert first.success
    second = engine.query("那华南呢？", session_id=sid)
    assert second.success, second.error
    assert second.trace["slots"]["region"] == "华南"
    assert second.trace["slots"]["metric"] == "GMV"
    gmv = float(list(second.data[0].values())[0])
    assert gmv == 8000.0


def test_brand_query_does_not_inject_category(engine):
    result = engine.query("华为品牌在售商品有多少个？")
    assert result.success, result.error
    assert "category_name" not in (result.sql or "")


def test_category_sales_groups_by_category(engine):
    result = engine.query("各商品分类的销售额是多少？")
    assert result.success, result.error
    assert "category_name" in (result.sql or "")
    assert "GROUP BY" in (result.sql or "").upper()
    assert len(result.data) > 1


def test_compressed_schema_cache_is_reused(engine):
    engine.query("上周华东手机类 GMV 是多少？")
    size_after_first = len(engine._schema_cache)
    engine.query("上周华东手机类 GMV 是多少？", session_id="schema-cache")
    assert len(engine._schema_cache) == size_after_first


def test_mock_success_populates_semantic_cache(engine):
    first = engine.query("上周华东手机类 GMV 是多少？")
    assert first.success
    second = engine.query("上周华南手机类 GMV 是多少？")
    assert second.success, second.error
    assert float(list(second.data[0].values())[0]) == 8000.0
    assert second.trace["cache_hit"] is True


def test_bad_cache_reruns_retrieve(engine):
    q = "上周华东手机类 GMV 是多少？"
    engine.cache.admit(q, extract_slots(q), "SELECT * FROM not_a_table", first_pass=True)
    result = engine.query("上周华南手机类 GMV 是多少？")
    assert result.success, result.error
    assert float(list(result.data[0].values())[0]) == 8000.0
    assert result.trace["cache_hit"] is False


def test_error_history_accumulates(engine):
    bad1 = engine.sandbox.run("SELECT no_such FROM orders")
    bad2 = engine.sandbox.run("SELECT also_missing FROM orders")
    history = [
        {"sql": bad1.sql, "error": bad1.error},
        {"sql": bad2.sql, "error": bad2.error},
    ]
    assert len(history) == 2
    assert history[0]["error"] != ""
    assert history[1]["error"] != ""


def test_two_eval_books(engine):
    engine_rep = run_engine_eval(engine)
    product_rep = run_product_eval(engine)
    assert engine_rep["book"] == "engine"
    assert product_rep["book"] == "product"
    failed = [d for d in engine_rep["details"] if not d["matched"]]
    assert engine_rep["final_ex"] >= 0.99, failed
    assert product_rep["rate"] >= 0.99, product_rep["details"]
    assert engine_rep["total"] != product_rep["total"] or engine_rep["book"] != product_rep["book"]


def test_refund_uses_payment_date(engine):
    result = engine.query("本月退款金额是多少？")
    assert result.success, result.error
    assert "payment_date" in (result.sql or "")
    assert "payments" in (result.sql or "").lower()
    assert result.trace["slots"].get("metric") == "退款金额"


def test_alipay_east_phone_gmv(engine):
    result = engine.query("上周华东支付宝手机类 GMV 是多少？")
    assert result.success, result.error
    assert "pay.payment_method" in (result.sql or "")
    gmv = float(list(result.data[0].values())[0] or 0)
    assert gmv == 10000.0


def test_empty_question(engine):
    result = engine.query("   ")
    assert not result.success
    assert "空" in result.error


def test_force_limit_on_subquery_without_outer_limit():
    from chatbi.sandbox.executor import SqlValidator

    ok, _, sql, warnings = SqlValidator().validate(
        "SELECT * FROM (SELECT order_id FROM orders LIMIT 10)"
    )
    assert ok
    assert sql.upper().rstrip().endswith("LIMIT 200")
    assert warnings


def test_gold_sql_matches_seed(db):
    box = Sandbox(db)
    east = box.run(
        "SELECT SUM(oi.subtotal) AS gmv FROM orders o "
        "JOIN order_items oi ON o.order_id = oi.order_id "
        "JOIN products p ON oi.product_id = p.product_id "
        "JOIN categories c ON p.category_id = c.category_id "
        "WHERE o.status IN ('paid','shipped','completed') "
        "AND o.order_date >= "
        "DATE('now', 'localtime', '-6 days', 'weekday 1', '-7 day') "
        "AND o.order_date < "
        "DATE('now', 'localtime', '-6 days', 'weekday 1') "
        "AND o.shipping_province IN ('上海','江苏','浙江','安徽','福建','江西','山东') "
        "AND c.category_name = '手机'"
    )
    assert east.ok
    assert execution_match(east.data, [{"gmv": 15000}])
