import sqlite3

from chatbi.schema.compress import compress_schema, complete_lineage


def test_lineage_adds_products_bridge():
    tables = complete_lineage(["order_items", "categories"])
    assert "products" in tables
    assert "order_items" in tables
    assert "categories" in tables


def test_compress_keeps_target_columns():
    result = compress_schema(
        ["orders", "order_items"],
        {"orders": ["order_date", "shipping_province"], "order_items": ["subtotal"]},
        prune_columns=True,
    )
    ddl = result["ddl"]
    assert "order_date" in ddl
    assert "subtotal" in ddl
    assert "shipping_province" in ddl
    # 业务列必须留下；无关列应裁掉
    assert "shipping_address" not in ddl
    assert "phone" not in ddl
    # PK/FK 必须在
    assert "order_id" in result["allowed_columns"]["orders"]
    assert "order_id" in result["allowed_columns"]["order_items"]


def test_compress_without_targets_still_keeps_keys():
    result = compress_schema(["products"], {}, prune_columns=True)
    assert "product_id" in result["allowed_columns"]["products"]
    assert "category_id" in result["allowed_columns"]["products"]
    assert "cost_price" not in result["allowed_columns"]["products"]


def test_default_mode_keeps_all_columns_for_selected_tables():
    result = compress_schema(["products"], {})
    assert result["mode"] == "full_selected_tables"
    assert "cost_price" in result["allowed_columns"]["products"]
    assert "brand" in result["allowed_columns"]["products"]


def test_sensitive_columns_are_excluded_from_schema():
    result = compress_schema(["customers", "orders"], {})
    assert "phone" not in result["allowed_columns"]["customers"]
    assert "email" not in result["allowed_columns"]["customers"]
    assert "shipping_address" not in result["allowed_columns"]["orders"]


def test_compressed_ddl_is_executable():
    result = compress_schema(
        ["orders", "order_items", "products", "categories"],
        {
            "orders": ["order_date", "status", "shipping_province"],
            "order_items": ["subtotal"],
            "categories": ["category_name"],
        },
    )
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(result["ddl"])
    finally:
        conn.close()
