"""四类检索：表/列、口径、实体值、可选 Few-shot。同一套 MemoryStore。"""

from __future__ import annotations

from dataclasses import dataclass, field

from chatbi.config import RETRIEVAL_CONFIG, FEATURE_FLAGS, VALUE_INDEX_COLUMNS
from chatbi.knowledge.catalog import TABLE_CATALOG
from chatbi.knowledge.metrics import METRICS, metric_search_text
from chatbi.knowledge.dimensions import DEFAULT_VALUE_ENTRIES
from chatbi.knowledge.fewshot import FEW_SHOT_EXAMPLES
from chatbi.retrieval.store import MemoryStore, SearchHit, build_store


COLLECTIONS = {
    "schema": "ecommerce_schema",
    "metrics": "ecommerce_metrics",
    "values": "ecommerce_values",
    "fewshot": "ecommerce_fewshot",
}


@dataclass
class RetrievalBundle:
    tables: list[SearchHit] = field(default_factory=list)
    columns: list[SearchHit] = field(default_factory=list)
    metrics: list[SearchHit] = field(default_factory=list)
    entities: list[SearchHit] = field(default_factory=list)
    fewshots: list[SearchHit] = field(default_factory=list)

    @property
    def table_names(self) -> list[str]:
        names = []
        for hit in self.tables:
            name = hit.metadata.get("table")
            if name and name not in names:
                names.append(name)
        for hit in self.columns:
            name = hit.metadata.get("table")
            if name and name not in names:
                names.append(name)
        return names

    @property
    def target_columns(self) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {}
        for hit in self.columns:
            table = hit.metadata.get("table")
            column = hit.metadata.get("column")
            if not table or not column:
                continue
            mapping.setdefault(table, [])
            if column not in mapping[table]:
                mapping[table].append(column)
        return mapping


class KnowledgeIndex:
    def __init__(self, store=None):
        self.store = store or build_store()
        self._built = False
        self._value_entries: list[dict] = []

    def build(self, extra_values: list[dict] | None = None) -> None:
        table_texts, table_meta = [], []
        col_texts, col_meta = [], []
        for table, info in TABLE_CATALOG.items():
            table_texts.append(f"{table} | {info['comment']}")
            table_meta.append({"kind": "table", "table": table, "comment": info["comment"]})
            for col, meta in info["columns"].items():
                col_texts.append(f"{table}.{col} | {meta.get('comment', '')}")
                col_meta.append(
                    {
                        "kind": "column",
                        "table": table,
                        "column": col,
                        "comment": meta.get("comment", ""),
                    }
                )
        self.store.upsert(COLLECTIONS["schema"] + "_tables", table_texts, table_meta)
        self.store.upsert(COLLECTIONS["schema"] + "_columns", col_texts, col_meta)

        metric_texts = [metric_search_text(m) for m in METRICS]
        metric_meta = [{"kind": "metric", "name": m["name"], **m} for m in METRICS]
        self.store.upsert(COLLECTIONS["metrics"], metric_texts, metric_meta)

        values = list(DEFAULT_VALUE_ENTRIES)
        if extra_values:
            values.extend(extra_values)
        self._value_entries = values
        value_texts = [
            f"{v['text']} | {v['table']}.{v['column']} | {v.get('canonical', v['text'])}"
            for v in values
        ]
        self.store.upsert(COLLECTIONS["values"], value_texts, values)

        fs_texts = [ex["question"] for ex in FEW_SHOT_EXAMPLES]
        self.store.upsert(COLLECTIONS["fewshot"], fs_texts, FEW_SHOT_EXAMPLES)
        self._built = True

    def ingest_db_values(self, rows: list[dict]) -> None:
        """把高基数列真实取值追加进维度索引。"""
        extra = []
        for row in rows:
            extra.append(
                {
                    "text": row["value"],
                    "table": row["table"],
                    "column": row["column"],
                    "canonical": row["value"],
                    "expand": [row["value"]],
                    "kind": "db_value",
                }
            )
        if not extra:
            return
        self._value_entries.extend(extra)
        texts = [
            f"{v['text']} | {v['table']}.{v['column']} | {v.get('canonical', v['text'])}"
            for v in self._value_entries
        ]
        self.store.upsert(COLLECTIONS["values"], texts, self._value_entries)


def load_db_distinct_values(executor) -> list[dict]:
    rows = []
    for table, columns in VALUE_INDEX_COLUMNS.items():
        for column in columns:
            sql = (
                f"SELECT DISTINCT {column} AS val FROM {table} "
                f"WHERE {column} IS NOT NULL"
            )
            try:
                result = executor.query(sql)
            except Exception:
                continue
            for rec in result:
                val = rec.get("val")
                if val is None or str(val).strip() == "":
                    continue
                rows.append({"table": table, "column": column, "value": str(val).strip()})
    return rows


class Retriever:
    def __init__(self, index: KnowledgeIndex):
        self.index = index
        if not index._built:
            index.build()

    def retrieve(self, question: str, enable_fewshot: bool | None = None) -> RetrievalBundle:
        cfg = RETRIEVAL_CONFIG
        w_b, w_v = cfg["hybrid_bm25_weight"], cfg["hybrid_vector_weight"]
        store = self.index.store

        table_hits = store.search(
            COLLECTIONS["schema"] + "_tables",
            question,
            top_k=cfg["table_top_k"],
            bm25_weight=w_b,
            vector_weight=w_v,
        )
        column_hits = store.search(
            COLLECTIONS["schema"] + "_columns",
            question,
            top_k=cfg["column_top_k"],
            bm25_weight=w_b,
            vector_weight=w_v,
        )
        metric_hits = store.search(
            COLLECTIONS["metrics"],
            question,
            top_k=cfg["metric_top_k"],
            bm25_weight=0.25,
            vector_weight=0.75,
        )
        entity_hits = store.search(
            COLLECTIONS["values"],
            question,
            top_k=cfg["value_top_k"],
            bm25_weight=0.4,
            vector_weight=0.6,
        )
        fewshots: list[SearchHit] = []
        use_fs = FEATURE_FLAGS["fewshot"] if enable_fewshot is None else enable_fewshot
        if use_fs:
            fewshots = store.search(
                COLLECTIONS["fewshot"],
                question,
                top_k=cfg["fewshot_top_k"],
                bm25_weight=0.3,
                vector_weight=0.7,
            )
        bundle = RetrievalBundle(
            tables=table_hits,
            columns=column_hits,
            metrics=metric_hits,
            entities=entity_hits,
            fewshots=fewshots,
        )
        return bundle

    def boost_from_knowledge(self, bundle: RetrievalBundle, slots: dict) -> RetrievalBundle:
        """用口径/槽位把必用表列并进检索结果（仍来自知识资产，不是模型编表）。"""
        extra_cols: dict[str, list[str]] = {}
        extra_tables: list[str] = []
        metric = None
        metric_name = (slots or {}).get("metric")
        if not metric_name and bundle.metrics:
            metric_name = bundle.metrics[0].metadata.get("name")
        from chatbi.knowledge.metrics import find_metric_by_name

        metric = find_metric_by_name(metric_name or "")
        if metric:
            hint = metric.get("sql_hint") or {}
            extra_tables.extend(hint.get("main_tables") or [])
            if slots.get("category"):
                extra_tables.extend(hint.get("join_tables_for_category") or [])
                extra_cols.setdefault("categories", []).append("category_name")
            if slots.get("brand"):
                extra_tables.extend(hint.get("join_tables_for_brand") or [])
                extra_cols.setdefault("products", []).append("brand")
            if slots.get("payment"):
                extra_tables.extend(hint.get("join_tables_for_payment") or ["payments"])
                extra_cols.setdefault("payments", []).extend(["payment_method", "status", "amount"])
            if hint.get("join_tables_for_region") and slots.get("region"):
                extra_tables.extend(hint.get("join_tables_for_region") or [])
            if "order_items" in extra_tables:
                extra_cols.setdefault("order_items", []).append("subtotal")
            if "orders" in extra_tables:
                extra_cols.setdefault("orders", []).extend(
                    ["order_date", "status", "shipping_province"]
                )
            status_filter = hint.get("status_filter") or ""
            aliases = {
                "o": "orders",
                "oi": "order_items",
                "p": "products",
                "c": "categories",
                "pay": "payments",
            }
            for alias in aliases:
                if f"{alias}.status" in status_filter:
                    extra_cols.setdefault(aliases[alias], []).append("status")
        if slots.get("region"):
            extra_tables.append("orders")
            extra_cols.setdefault("orders", []).append("shipping_province")
        dimensions = set((slots or {}).get("dimensions") or [])
        if "category" in dimensions:
            extra_tables.extend(["products", "categories"])
            extra_cols.setdefault("categories", []).append("category_name")
        if "brand" in dimensions:
            extra_tables.append("products")
            extra_cols.setdefault("products", []).append("brand")
        if "payment" in dimensions:
            extra_tables.append("payments")
            extra_cols.setdefault("payments", []).append("payment_method")
        if "province" in dimensions:
            extra_tables.append("orders")
            extra_cols.setdefault("orders", []).append("shipping_province")

        if metric:
            required_tables = set(extra_tables)
            bundle.tables = [
                hit
                for hit in bundle.tables
                if hit.metadata.get("table") in required_tables
            ]
            # 有明确口径时，压缩列以口径和槽位要求为准，避免相似度把无关列带进来。
            bundle.columns = []

        existing_tables = {h.metadata.get("table") for h in bundle.tables}
        for table in extra_tables:
            if table and table not in existing_tables:
                bundle.tables.append(
                    SearchHit(text=table, score=1.0, metadata={"table": table, "kind": "table"}, collection="boost")
                )
                existing_tables.add(table)
        existing_cols = {(h.metadata.get("table"), h.metadata.get("column")) for h in bundle.columns}
        for table, cols in extra_cols.items():
            for col in cols:
                if (table, col) not in existing_cols:
                    bundle.columns.append(
                        SearchHit(
                            text=f"{table}.{col}",
                            score=1.0,
                            metadata={"table": table, "column": col, "kind": "column"},
                            collection="boost",
                        )
                    )
                    existing_cols.add((table, col))
        return bundle
