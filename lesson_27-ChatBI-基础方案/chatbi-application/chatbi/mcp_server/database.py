"""数据库连接与只读查询工具"""

import pymysql

from chatbi.config import DB_CONFIG, SANDBOX_CONFIG


def get_conn(readonly: bool | None = None):
    readonly = DB_CONFIG.get("readonly", True) if readonly is None else readonly
    conn = pymysql.connect(
        host=DB_CONFIG["host"],
        port=DB_CONFIG["port"],
        user=DB_CONFIG["user"],
        password=DB_CONFIG["password"],
        database=DB_CONFIG["database"],
        charset=DB_CONFIG["charset"],
        autocommit=True,
        connect_timeout=DB_CONFIG["connect_timeout"],
        read_timeout=DB_CONFIG["read_timeout"],
        write_timeout=DB_CONFIG["write_timeout"],
    )
    if readonly:
        with conn.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute(
                f"SET SESSION MAX_EXECUTION_TIME="
                f"{int(SANDBOX_CONFIG['timeout_seconds'] * 1000)}"
            )
    return conn


def query(sql: str, max_rows: int | None = None) -> list[dict]:
    max_rows = max_rows or SANDBOX_CONFIG["max_rows"]
    conn = get_conn(readonly=True)
    cursor = conn.cursor()
    try:
        cursor.execute(sql)
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchmany(max_rows + 1)
        return [dict(zip(columns, row)) for row in rows[:max_rows]]
    finally:
        cursor.close()
        conn.close()


def query_explain(sql):
    """执行 EXPLAIN 分析 SQL 执行计划"""
    try:
        return query(f"EXPLAIN {sql}", max_rows=100)
    except Exception as e:
        return [{"error": str(e)}]
