"""网关：规则抽槽 + 会话槽位继承 + 语义缓存（骨架命中后再填槽）。"""

from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass, field

from chatbi.config import CACHE_CONFIG
from chatbi.knowledge.metrics import METRICS, find_metric_by_name
from chatbi.knowledge.dimensions import (
    REGION_PROVINCES,
    PROVINCE_TO_REGION,
    CATEGORY_ALIASES,
    BRAND_ALIASES,
    PAYMENT_ALIASES,
    TIME_PATTERNS,
)
from chatbi.retrieval.embedder import get_embedder


SLOT_KEYS = ("time", "region", "category", "brand", "metric", "payment")


def extract_slots(question: str) -> dict:
    q = question or ""
    slots: dict = {}
    dimensions: list[str] = []

    for word, spec in sorted(TIME_PATTERNS.items(), key=lambda kv: -len(kv[0])):
        if word in q:
            slots["time"] = spec["label"]
            slots["time_spec"] = spec
            break

    for region in sorted(REGION_PROVINCES, key=len, reverse=True):
        if region in q:
            slots["region"] = region
            slots["region_values"] = REGION_PROVINCES[region]
            break
    if "region" not in slots:
        for province in sorted(PROVINCE_TO_REGION, key=len, reverse=True):
            if province in q:
                slots["province"] = province
                slots["region"] = PROVINCE_TO_REGION[province]
                slots["region_values"] = [province]
                break

    for alias, canon in sorted(CATEGORY_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias in q:
            slots["category"] = canon
            break
    if any(word in q for word in ("各商品分类", "各分类", "按分类", "各品类")):
        dimensions.append("category")

    for alias, canon in sorted(BRAND_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias.lower() in q.lower():
            slots["brand"] = canon
            break
    if "brand" not in slots and any(
        word in q for word in ("各品牌", "按品牌", "品牌排名", "哪个品牌")
    ):
        dimensions.append("brand")

    for alias, canon in sorted(PAYMENT_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias.lower() in q.lower():
            slots["payment"] = canon
            break
    if any(word in q for word in ("各支付方式", "按支付方式", "支付方式占比")):
        dimensions.append("payment")
    if any(word in q for word in ("各省份", "按省份", "省份分布")):
        dimensions.append("province")

    for metric in METRICS:
        names = [metric["name"], *metric.get("aliases", [])]
        if any(n.lower() in q.lower() for n in names):
            slots["metric"] = metric["name"]
            break

    if dimensions:
        slots["dimensions"] = dimensions
    return slots


def skeleton_of(question: str, slots: dict | None = None) -> str:
    """把可变槽位从问句里抠掉，得到题型骨架。"""
    slots = slots or extract_slots(question)
    text = question
    replacements = []
    if slots.get("time"):
        replacements.append((slots["time"], "{时间}"))
        for word in TIME_PATTERNS:
            if word in text:
                replacements.append((word, "{时间}"))
    if slots.get("region"):
        replacements.append((slots["region"], "{地区}"))
    if slots.get("category"):
        replacements.append((slots["category"], "{品类}"))
        for alias, canon in CATEGORY_ALIASES.items():
            if canon == slots["category"]:
                replacements.append((alias, "{品类}"))
    if slots.get("brand"):
        replacements.append((slots["brand"], "{品牌}"))
    if slots.get("metric"):
        m = find_metric_by_name(slots["metric"])
        names = [slots["metric"]]
        if m:
            names.extend(m.get("aliases", []))
        for n in sorted(names, key=len, reverse=True):
            replacements.append((n, "{指标}"))
    # 长词优先
    replacements.sort(key=lambda x: len(x[0]), reverse=True)
    used = set()
    for src, dst in replacements:
        if not src or src in used:
            continue
        if src.lower() in text.lower() or src in text:
            text = re.sub(re.escape(src), dst, text, count=1, flags=re.I)
            used.add(src)
    text = re.sub(r"\s+", " ", text).strip()
    return text or "{指标}"


def merge_slots(previous: dict, current: dict) -> dict:
    """只继承已确认槽位；本轮出现的覆盖上轮。"""
    merged = dict(previous or {})
    current = current or {}
    for key, value in current.items():
        if value not in (None, "", [], {}):
            merged[key] = value
    if current.get("region") and not current.get("province"):
        merged.pop("province", None)
    return merged


def apply_slots_to_question(question: str, slots: dict) -> str:
    """把继承槽位补回问句，便于重新检索。"""
    extras = []
    if slots.get("time") and slots["time"] not in question:
        extras.append(slots["time"])
    if slots.get("province") and slots["province"] not in question:
        extras.append(slots["province"])
    elif (not slots.get("province")) and slots.get("region") and slots["region"] not in question:
        extras.append(slots["region"])
    if slots.get("category") and slots["category"] not in question:
        extras.append(slots["category"])
    if slots.get("brand") and slots["brand"] not in question:
        extras.append(slots["brand"])
    if slots.get("payment") and slots["payment"] not in question:
        extras.append(slots["payment"])
    if slots.get("metric") and slots["metric"] not in question:
        extras.append(slots["metric"])
    if not extras:
        return question
    return question + "（继承条件：" + "、".join(extras) + "）"


@dataclass
class Session:
    session_id: str
    slots: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    traces: list = field(default_factory=list)


class SessionStore:
    def __init__(self, max_sessions: int = 512):
        self._data: dict[str, Session] = {}
        self._order: list[str] = []
        self.max_sessions = max_sessions
        self._lock = threading.RLock()

    def get(self, session_id: str | None) -> Session:
        with self._lock:
            sid = session_id or str(uuid.uuid4())
            if sid in self._data:
                try:
                    self._order.remove(sid)
                except ValueError:
                    pass
                self._order.append(sid)
                return self._data[sid]
            self._data[sid] = Session(session_id=sid)
            self._order.append(sid)
            while len(self._order) > self.max_sessions:
                old = self._order.pop(0)
                self._data.pop(old, None)
            return self._data[sid]


@dataclass
class CacheEntry:
    skeleton: str
    metric: str
    sql_template: str
    slot_keys: list[str]
    vector: list[float]
    admitted: bool = True
    time_label: str = ""


class SemanticCache:
    """骨架向量相似 + 指标一致才命中；用当前槽位填模板。"""

    def __init__(self, embedder=None):
        self.embedder = embedder or get_embedder()
        self.entries: list[CacheEntry] = []
        self.enabled = CACHE_CONFIG["enabled"]
        self.threshold = CACHE_CONFIG["skeleton_sim_threshold"]
        self._lock = threading.RLock()

    def lookup(self, question: str, slots: dict) -> dict | None:
        with self._lock:
            entries = list(self.entries)
        if not self.enabled or not entries:
            return None
        skeleton = skeleton_of(question, slots)
        metric = slots.get("metric")
        if not metric:
            return None
        qv = self.embedder.embed_one(skeleton)
        best = None
        best_score = -1.0
        for ent in entries:
            if not ent.admitted:
                continue
            if ent.metric != metric:
                continue
            import numpy as np

            score = float(qv @ np.array(ent.vector, dtype="float32"))
            if score > best_score:
                best_score = score
                best = ent
        if best is None or best_score < self.threshold:
            return None
        current_keys = {k for k in SLOT_KEYS if slots.get(k)}
        extra = current_keys - set(best.slot_keys) - {"metric"}
        if extra:
            return None
        if (best.time_label or slots.get("time")) and best.time_label != (slots.get("time") or ""):
            if "{时间条件" not in best.sql_template:
                return None
        filled = fill_sql_template(best.sql_template, slots)
        if filled is None:
            return None
        return {
            "hit": True,
            "skeleton": skeleton,
            "score": best_score,
            "sql": filled,
            "template": best.sql_template,
        }

    def clear(self) -> None:
        with self._lock:
            self.entries.clear()

    def admit(self, question: str, slots: dict, sql: str, first_pass: bool) -> None:
        if not self.enabled:
            return
        if CACHE_CONFIG["admit_first_pass_only"] and not first_pass:
            return
        metric = slots.get("metric")
        if not metric:
            return
        skeleton = skeleton_of(question, slots)
        vec = self.embedder.embed_one(skeleton).tolist()
        keys = [k for k in SLOT_KEYS if slots.get(k)]
        template = sql_to_template(sql, slots)
        with self._lock:
            self.entries.append(
                CacheEntry(
                    skeleton=skeleton,
                    metric=metric,
                    sql_template=template,
                    slot_keys=keys,
                    vector=vec,
                    time_label=slots.get("time") or "",
                )
            )


def sql_string_literal(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _quoted_literal_pattern(value: str) -> re.Pattern:
    return re.compile(r"(['\"])\s*" + re.escape(str(value)) + r"\s*\1")


def _replace_in_list(sql: str, values: list, placeholder: str) -> str:
    wanted = {str(v) for v in values}

    def repl(match: re.Match) -> str:
        found = re.findall(r"['\"]([^'\"]*)['\"]", match.group(0))
        if found and set(found) == wanted:
            return placeholder
        return match.group(0)

    return re.sub(
        r"\(\s*(?:['\"][^'\"]*['\"]\s*,\s*)*['\"][^'\"]*['\"]\s*\)",
        repl,
        sql,
    )


_TIME_COLUMNS = (
    "o.order_date",
    "orders.order_date",
    "order_date",
    "pay.payment_date",
    "payment_date",
)


def sql_to_template(sql: str, slots: dict) -> str:
    tpl = sql
    if slots.get("region_values"):
        tpl = _replace_in_list(tpl, slots["region_values"], "{地区省列表}")
    if slots.get("category"):
        tpl = _quoted_literal_pattern(slots["category"]).sub("{品类}", tpl, count=1)
    if slots.get("brand"):
        tpl = _quoted_literal_pattern(slots["brand"]).sub("{品牌}", tpl, count=1)
    if slots.get("payment"):
        tpl = _quoted_literal_pattern(slots["payment"]).sub("{支付方式}", tpl, count=1)
    spec = slots.get("time_spec")
    if spec:
        from chatbi.config import DB_CONFIG

        dialect = DB_CONFIG.get("dialect", "sqlite")
        for col in _TIME_COLUMNS:
            frag = dialect_time_predicate(col, spec, dialect)
            if frag and frag in tpl:
                tpl = tpl.replace(frag, "{时间条件:" + col + "}", 1)
                break
    return tpl


def fill_sql_template(template: str, slots: dict) -> str | None:
    sql = template
    if "{地区省列表}" in sql:
        if not slots.get("region_values"):
            return None
        vals = "(" + ",".join(sql_string_literal(v) for v in slots["region_values"]) + ")"
        sql = sql.replace("{地区省列表}", vals)
    if "{品类}" in sql:
        if not slots.get("category"):
            return None
        sql = sql.replace("{品类}", sql_string_literal(slots["category"]))
    if "{品牌}" in sql:
        if not slots.get("brand"):
            return None
        sql = sql.replace("{品牌}", sql_string_literal(slots["brand"]))
    if "{支付方式}" in sql:
        if not slots.get("payment"):
            return None
        sql = sql.replace("{支付方式}", sql_string_literal(slots["payment"]))
    time_ph = re.search(r"\{时间条件:([^}]+)\}", sql)
    if time_ph:
        if not slots.get("time_spec"):
            return None
        from chatbi.config import DB_CONFIG

        dialect = DB_CONFIG.get("dialect", "sqlite")
        pred = dialect_time_predicate(time_ph.group(1), slots["time_spec"], dialect)
        sql = sql.replace(time_ph.group(0), pred, 1)
    return sql


def rewrite_sql_for_dialect(sql: str, dialect: str | None = None) -> str:
    """Few-shot / Gold 里的 SQLite 日期函数，接到 MySQL 时改写。"""
    from chatbi.config import DB_CONFIG

    dialect = dialect or DB_CONFIG.get("dialect", "sqlite")
    if (dialect or "").lower() != "mysql" or not sql:
        return sql
    sql = re.sub(
        r"DATE\(\s*'now'\s*(?:,\s*'localtime'\s*)?,\s*'(-?\d+)\s+day'\s*\)",
        lambda m: f"DATE_ADD(CURDATE(), INTERVAL {m.group(1)} DAY)",
        sql,
        flags=re.I,
    )
    sql = re.sub(
        r"DATE\(\s*'now'\s*(?:,\s*'localtime'\s*)?,\s*'start of month'\s*,\s*'-1 month'\s*\)",
        "DATE_FORMAT(DATE_SUB(CURDATE(), INTERVAL 1 MONTH), '%Y-%m-01')",
        sql,
        flags=re.I,
    )
    sql = re.sub(
        r"DATE\(\s*'now'\s*(?:,\s*'localtime'\s*)?,\s*'start of month'\s*\)",
        "DATE_FORMAT(CURDATE(), '%Y-%m-01')",
        sql,
        flags=re.I,
    )
    sql = re.sub(r"DATE\(\s*'now'\s*\)", "CURDATE()", sql, flags=re.I)
    return sql


def dialect_time_predicate(column: str, spec: dict, dialect: str) -> str:
    kind = spec.get("kind")
    if dialect == "mysql":
        if kind == "relative_days":
            start = spec["start_offset"]
            end = spec["end_offset"]
            return (
                f"{column} >= DATE_ADD(CURDATE(), INTERVAL {start} DAY) "
                f"AND {column} < DATE_ADD(CURDATE(), INTERVAL {end} DAY)"
                if end != 0
                else f"{column} >= DATE_ADD(CURDATE(), INTERVAL {start} DAY)"
            )
        if kind == "month_to_date":
            return f"{column} >= DATE_FORMAT(CURDATE(), '%Y-%m-01')"
        if kind == "last_month":
            return (
                f"{column} >= DATE_FORMAT(DATE_SUB(CURDATE(), INTERVAL 1 MONTH), '%Y-%m-01') "
                f"AND {column} < DATE_FORMAT(CURDATE(), '%Y-%m-01')"
            )
        if kind == "week_to_date":
            return f"{column} >= DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)"
        if kind == "previous_week":
            current_monday = (
                "DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY)"
            )
            previous_monday = (
                f"DATE_SUB({current_monday}, INTERVAL 7 DAY)"
            )
            return (
                f"{column} >= {previous_monday} "
                f"AND {column} < {current_monday}"
            )
    # sqlite：用 localtime，避免 DATE('now') 默认 UTC 和种子 datetime.now() 跨日对不齐
    if kind == "relative_days":
        start = spec["start_offset"]
        end = spec["end_offset"]
        if end == 0:
            return f"{column} >= DATE('now', 'localtime', '{start} day')"
        return (
            f"{column} >= DATE('now', 'localtime', '{start} day') "
            f"AND {column} < DATE('now', 'localtime', '{end} day')"
        )
    if kind == "month_to_date":
        return f"{column} >= DATE('now', 'localtime', 'start of month')"
    if kind == "last_month":
        return (
            f"{column} >= DATE('now', 'localtime', 'start of month', '-1 month') "
            f"AND {column} < DATE('now', 'localtime', 'start of month')"
        )
    if kind == "week_to_date":
        return f"{column} >= DATE('now', 'localtime', 'weekday 0', '-6 day')"
    if kind == "previous_week":
        return (
            f"{column} >= DATE('now', 'localtime', '-6 days', 'weekday 1', '-7 day') "
            f"AND {column} < DATE('now', 'localtime', '-6 days', 'weekday 1')"
        )
    return "1=1"
