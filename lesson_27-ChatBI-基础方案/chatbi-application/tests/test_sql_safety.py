from chatbi.sql_safety import validate_readonly_sql


ALLOWED = {"orders", "order_items", "customers"}


def validate(sql: str):
    return validate_readonly_sql(
        sql,
        allowed_tables=ALLOWED,
        max_rows=20,
    )


def test_select_is_allowed_and_limited():
    result = validate("SELECT * FROM orders")
    assert result.ok
    assert result.sql.upper().endswith("LIMIT 20")


def test_write_statement_is_blocked():
    assert not validate("DELETE FROM orders").ok


def test_multiple_statements_are_blocked():
    assert not validate("SELECT 1; SELECT 2").ok


def test_unlisted_table_is_blocked():
    assert not validate("SELECT * FROM mysql.user").ok


def test_dangerous_function_is_blocked():
    assert not validate("SELECT LOAD_FILE('/etc/passwd')").ok


def test_for_update_is_blocked():
    assert not validate("SELECT * FROM orders FOR UPDATE").ok


def test_existing_limit_is_preserved():
    result = validate("SELECT * FROM orders LIMIT 5")
    assert result.ok
    assert "LIMIT 5" in result.sql.upper()
