"""只读数据库适配：SQLite Demo / MySQL 业务库。写权限不得进入 Agent 配置。"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from chatbi.config import DB_CONFIG


def _unique_names(description) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for col in description or []:
        name = col[0]
        if name in seen:
            seen[name] += 1
            names.append(f"{name}_{seen[name]}")
        else:
            seen[name] = 0
            names.append(name)
    return names


class Database:
    def __init__(self, config: dict | None = None):
        self.config = dict(config or DB_CONFIG)
        self.dialect = self.config.get("dialect", "sqlite")

    @contextmanager
    def connect(self, readonly: bool = True):
        if self.dialect == "sqlite":
            path = self.config["sqlite_path"]
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(path, timeout=self.config.get("timeout", 8))
            if readonly:
                try:
                    conn.execute("PRAGMA query_only = ON")
                except sqlite3.Error:
                    pass
            try:
                yield conn
            finally:
                conn.close()
        else:
            import pymysql

            conn = pymysql.connect(
                host=self.config["host"],
                port=self.config["port"],
                user=self.config["user"],
                password=self.config["password"],
                database=self.config["database"],
                autocommit=True,
                charset="utf8mb4",
                connect_timeout=self.config.get("connect_timeout", 5),
                read_timeout=self.config.get("read_timeout", 10),
                write_timeout=self.config.get("write_timeout", 10),
            )
            if readonly:
                try:
                    with conn.cursor() as cur:
                        cur.execute("SET SESSION TRANSACTION READ ONLY")
                except Exception:
                    pass
            try:
                yield conn
            finally:
                conn.close()

    def query(self, sql: str, max_rows: int | None = None, timeout: float | None = None) -> list[dict[str, Any]]:
        with self.connect(readonly=True) as conn:
            timer = None
            if timeout and timeout > 0:
                if self.dialect == "sqlite":
                    def _interrupt():
                        try:
                            conn.interrupt()
                        except Exception:
                            pass

                    timer = threading.Timer(timeout, _interrupt)
                    timer.daemon = True
                    timer.start()
                else:
                    try:
                        cur_to = conn.cursor()
                        cur_to.execute(f"SET SESSION MAX_EXECUTION_TIME = {int(timeout * 1000)}")
                        cur_to.close()
                    except Exception:
                        pass
            try:
                cur = conn.cursor()
                cur.execute(sql)
                rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
                names = _unique_names(cur.description)
                result = [dict(zip(names, tuple(r))) for r in rows]
                cur.close()
                return result
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if timeout and ("interrupt" in msg or "cancelled" in msg):
                    raise TimeoutError(f"执行超时（>{timeout}s）") from exc
                raise
            except Exception as exc:
                err = str(exc).lower()
                if timeout and self.dialect != "sqlite" and (
                    "max_execution_time" in err or "query execution was interrupted" in err
                ):
                    raise TimeoutError(f"执行超时（>{timeout}s）") from exc
                raise
            finally:
                if timer is not None:
                    timer.cancel()

    def execute_script(self, script: str) -> None:
        with self.connect(readonly=False) as conn:
            if self.dialect == "sqlite":
                conn.executescript(script)
                conn.commit()
            else:
                cur = conn.cursor()
                for stmt in script.split(";"):
                    s = stmt.strip()
                    if s:
                        cur.execute(s)
                cur.close()
