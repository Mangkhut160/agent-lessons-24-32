from chatbi.sandbox.executor import SqlValidator, Sandbox


def test_blocks_delete():
    ok, msg, _, _ = SqlValidator().validate("DELETE FROM orders")
    assert not ok
    assert "DELETE" in msg or "禁止" in msg


def test_blocks_drop():
    ok, msg, _, _ = SqlValidator().validate("DROP TABLE customers")
    assert not ok


def test_blocks_multi_statement():
    ok, msg, _, _ = SqlValidator().validate("SELECT 1; SELECT 2")
    assert not ok
    assert "多条" in msg


def test_requires_select():
    ok, _, _, _ = SqlValidator().validate("EXPLAIN SELECT 1")
    assert not ok


def test_force_limit():
    ok, _, sql, warnings = SqlValidator().validate("SELECT * FROM orders")
    assert ok
    assert "LIMIT" in sql.upper()
    assert warnings


def test_sandbox_runs_select(db):
    box = Sandbox(db)
    result = box.run("SELECT COUNT(*) AS cnt FROM customers")
    assert result.ok
    assert result.data[0]["cnt"] == 4


def test_sandbox_intercepts_write(db):
    box = Sandbox(db)
    result = box.run("UPDATE orders SET status='paid'")
    assert not result.ok


def test_allows_replace_function():
    ok, msg, _, _ = SqlValidator().validate("SELECT REPLACE(name, 'a', 'b') AS n FROM customers")
    assert ok, msg


def test_blocks_replace_into():
    ok, msg, _, _ = SqlValidator().validate("REPLACE INTO orders (order_id) VALUES (1)")
    assert not ok
    assert "REPLACE" in msg or "禁止" in msg


def test_blocks_sqlite_load_extension():
    ok, msg, _, _ = SqlValidator().validate(
        "SELECT load_extension('/tmp/evil.so')"
    )
    assert not ok
    assert "危险" in msg or "拦截" in msg


def test_compressed_table_scope_is_enforced():
    ok, msg, _, _ = SqlValidator().validate(
        "SELECT * FROM payments",
        allowed_tables={"orders", "order_items"},
    )
    assert not ok
    assert "白名单" in msg
