"""构建选中表 Schema、按 FK 补全血缘，并提供实验性列裁剪。"""

from __future__ import annotations

from collections import defaultdict, deque

from chatbi.config import SENSITIVE_COLUMNS
from chatbi.knowledge.catalog import TABLE_CATALOG, FOREIGN_KEYS, pk_columns, fk_columns


def _undirected_fk_graph() -> dict[str, list[tuple[str, str, str, str]]]:
    graph: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    for src_t, src_c, dst_t, dst_c in FOREIGN_KEYS:
        graph[src_t].append((src_t, src_c, dst_t, dst_c))
        graph[dst_t].append((dst_t, dst_c, src_t, src_c))
    return graph


def complete_lineage(tables: list[str]) -> list[str]:
    """若两张命中表需要关联但中间桥表不在集合里，按 FK 最短路补齐。"""
    wanted = [t for t in tables if t in TABLE_CATALOG]
    if len(wanted) <= 1:
        return list(dict.fromkeys(wanted))

    graph = _undirected_fk_graph()
    extra: list[str] = []

    def shortest_path(start: str, goal: str) -> list[str] | None:
        if start == goal:
            return [start]
        q = deque([(start, [start])])
        seen = {start}
        while q:
            node, path = q.popleft()
            for _src, _sc, nxt, _dc in graph.get(node, []):
                if nxt in seen:
                    continue
                np = path + [nxt]
                if nxt == goal:
                    return np
                seen.add(nxt)
                q.append((nxt, np))
        return None

    for i, a in enumerate(wanted):
        for b in wanted[i + 1 :]:
            path = shortest_path(a, b)
            if not path:
                continue
            for hop in path:
                if hop not in wanted and hop not in extra:
                    extra.append(hop)
    return list(dict.fromkeys(wanted + extra))


def compress_schema(
    tables: list[str],
    target_columns: dict[str, list[str]] | None = None,
    prune_columns: bool = False,
) -> dict:
    """构建选中表的 Schema，并按 FK 补全血缘。

    默认返回选中表完整列，避免召回漏列。只有显式开启实验性列裁剪时，
    才保留命中业务列、主键和外键。
    """
    target_columns = target_columns or {}
    kept_tables = complete_lineage(tables)
    # 血缘补进来的桥表：至少保留 PK/FK，便于 JOIN
    ddl_parts = []
    allowed_columns: dict[str, list[str]] = {}

    for table in kept_tables:
        info = TABLE_CATALOG[table]
        if prune_columns:
            keep = set(pk_columns(table)) | set(fk_columns(table))
            keep.update(target_columns.get(table, []))
        else:
            keep = set(info["columns"])
        keep.difference_update(SENSITIVE_COLUMNS)
        # 若该表完全没有命中业务列（纯桥表），仍保留 PK/FK
        column_defs = []
        kept_cols = []
        for name, meta in info["columns"].items():
            if name not in keep:
                continue
            kept_cols.append(name)
            comment = meta.get("comment") or ""
            pk = " PRIMARY KEY" if meta.get("pk") else ""
            annotations = []
            if meta.get("fk"):
                fk_t, fk_c = meta["fk"]
                annotations.append(f"FK → {fk_t}.{fk_c}")
            if comment:
                annotations.append(comment)
            column_defs.append(
                (
                    f"{name} {meta['type']}{pk}",
                    " | ".join(annotations),
                )
            )
        allowed_columns[table] = kept_cols
        col_defs = []
        for index, (definition, annotation) in enumerate(column_defs):
            separator = "," if index < len(column_defs) - 1 else ""
            suffix = f"  -- {annotation}" if annotation else ""
            col_defs.append(f"  {definition}{separator}{suffix}")
        body = "\n".join(col_defs)
        ddl_parts.append(
            f"-- {info['comment']}\nCREATE TABLE {table} (\n{body}\n);"
        )

    return {
        "tables": kept_tables,
        "allowed_columns": allowed_columns,
        "ddl": "\n\n".join(ddl_parts),
        "target_columns": target_columns,
        "mode": "pruned_columns" if prune_columns else "full_selected_tables",
    }
