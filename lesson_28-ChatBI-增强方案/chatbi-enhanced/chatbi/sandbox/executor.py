"""只读沙盒：validate → 可选 EXPLAIN → run。失败写入完整 error_history。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from chatbi.config import DB_CONFIG, SANDBOX_CONFIG
from chatbi.knowledge.catalog import TABLE_CATALOG
from chatbi.sandbox.database import Database
from chatbi.sandbox.sql_safety import validate_readonly_sql

@dataclass
class SandboxResult:
    ok: bool
    sql: str
    data: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    warnings: list[str] = field(default_factory=list)
    explain: list[dict] | None = None


class SqlValidator:
    def __init__(self, max_rows: int | None = None):
        self.max_rows = max_rows or SANDBOX_CONFIG["max_rows"]

    def validate(
        self,
        sql: str,
        allowed_tables: set[str] | None = None,
    ) -> tuple[bool, str, str, list[str]]:
        """返回 (ok, message, normalized_sql, warnings)。"""
        validation = validate_readonly_sql(
            sql,
            dialect=DB_CONFIG.get("dialect", "sqlite"),
            allowed_tables=allowed_tables or set(TABLE_CATALOG),
            max_rows=self.max_rows,
        )
        if not validation.ok:
            message = f"安全拦截：{validation.message}"
            if validation.sql:
                message += f"：{validation.sql}"
            return False, message, validation.sql, validation.warnings
        return True, "ok", validation.sql, validation.warnings


class Sandbox:
    def __init__(self, db: Database | None = None, config: dict | None = None):
        self.db = db or Database()
        self.config = config or SANDBOX_CONFIG
        self.validator = SqlValidator(self.config["max_rows"])

    def run(
        self,
        sql: str,
        enable_explain: bool | None = None,
        allowed_tables: set[str] | None = None,
    ) -> SandboxResult:
        ok, msg, normalized, warnings = self.validator.validate(
            sql,
            allowed_tables=allowed_tables,
        )
        if not ok:
            return SandboxResult(ok=False, sql=sql, error=msg, warnings=warnings)

        explain_rows = None
        use_explain = self.config["explain_enabled"] if enable_explain is None else enable_explain
        if use_explain:
            try:
                explain_rows = self.db.query(f"EXPLAIN {normalized}")
                if any(str(r.get("type", "")).upper() == "ALL" for r in explain_rows):
                    warnings.append("EXPLAIN 显示存在全表扫描")
            except Exception as exc:
                warnings.append(f"EXPLAIN 失败（已忽略）: {exc}")

        timeout = self.config["timeout_seconds"]
        try:
            data = self.db.query(
                normalized,
                max_rows=self.config["max_rows"],
                timeout=timeout,
            )
        except TimeoutError as exc:
            return SandboxResult(
                ok=False,
                sql=normalized,
                error=str(exc),
                warnings=warnings,
                explain=explain_rows,
            )
        except Exception as exc:
            return SandboxResult(
                ok=False,
                sql=normalized,
                error=str(exc),
                warnings=warnings,
                explain=explain_rows,
            )
        if len(data) >= self.config["max_rows"]:
            warnings.append(f"结果已截断为 {self.config['max_rows']} 行")
        return SandboxResult(
            ok=True,
            sql=normalized,
            data=data,
            warnings=warnings,
            explain=explain_rows,
        )
