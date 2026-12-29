"""Milvus 向量库：一套实例、按 collection 拆开（方案 4.3）。

表/列检索仍做 BM25 + 向量融合：向量分由 Milvus 近邻给出，BM25 用本地倒排。
"""

from __future__ import annotations

import json

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    connections,
    utility,
)

from chatbi.config import MILVUS_CONFIG
from chatbi.retrieval.embedder import get_embedder, tokenize
from chatbi.retrieval.store import SearchHit, _bm25_scores


class MilvusStore:
    def __init__(self, embedder=None, host: str | None = None, port: int | None = None):
        self.embedder = embedder or get_embedder()
        self.host = host or MILVUS_CONFIG["host"]
        self.port = int(port or MILVUS_CONFIG["port"])
        uri = f"http://{self.host}:{self.port}"
        kwargs = {"alias": "default", "uri": uri}
        if MILVUS_CONFIG.get("token"):
            kwargs["token"] = MILVUS_CONFIG["token"]
        try:
            connections.connect(**kwargs)
        except Exception:
            connections.connect(alias="default", host=self.host, port=str(self.port))
        self._docs: dict[str, dict] = {}

    def upsert(self, collection: str, texts: list[str], metadatas: list[dict] | None = None) -> None:
        metadatas = metadatas or [{} for _ in texts]
        dim = int(self.embedder.dim)
        if utility.has_collection(collection):
            utility.drop_collection(collection)
        fields = [
            FieldSchema(name="pk", dtype=DataType.INT64, is_primary=True, auto_id=True),
            FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=2048),
            FieldSchema(name="metadata", dtype=DataType.VARCHAR, max_length=4096),
            FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=dim),
        ]
        schema = CollectionSchema(fields, description=collection)
        col = Collection(name=collection, schema=schema)
        vectors = self.embedder.embed(texts).tolist()
        meta_strs = []
        clipped_texts = []
        for text, meta in zip(texts, metadatas):
            clipped_texts.append((text or "")[:2000])
            packed = json.dumps(meta, ensure_ascii=False, default=str)
            if len(packed) > 4000:
                keep_keys = (
                    "kind", "table", "column", "canonical", "name", "text",
                    "sql", "question", "definition", "expand",
                )
                slim = {k: meta[k] for k in keep_keys if k in meta}
                packed = json.dumps(slim, ensure_ascii=False, default=str)[:4000]
            meta_strs.append(packed)
        col.insert([clipped_texts, meta_strs, vectors])
        n = len(clipped_texts)
        if n < 64:
            index_params = {"index_type": "FLAT", "metric_type": "IP", "params": {}}
            nlist = 0
        else:
            nlist = min(128, max(8, n // 4))
            index_params = {
                "index_type": "IVF_FLAT",
                "metric_type": "IP",
                "params": {"nlist": nlist},
            }
        col.create_index("vector", index_params)
        col.load()
        self._docs[collection] = {
            "texts": clipped_texts,
            "metadatas": metadatas,
            "tokens": [tokenize(t) for t in clipped_texts],
            "index_type": index_params["index_type"],
            "nlist": nlist,
        }

    @staticmethod
    def _search_params(col) -> dict:
        """FLAT 不要带 nprobe；IVF 的 nprobe 不得超过 nlist。"""
        try:
            indexes = getattr(col, "indexes", None) or []
            idx = indexes[0] if indexes else None
            raw = (getattr(idx, "params", None) or {}) if idx else {}
            index_type = str(
                raw.get("index_type")
                or getattr(idx, "index_type", "")
                or ""
            ).upper()
            nested = raw.get("params") if isinstance(raw.get("params"), dict) else raw
            nlist = int(nested.get("nlist") or 0)
            if "IVF" in index_type and nlist:
                return {
                    "metric_type": "IP",
                    "params": {"nprobe": max(1, min(16, nlist))},
                }
        except Exception:
            pass
        return {"metric_type": "IP", "params": {}}

    def search(
        self,
        collection: str,
        query: str,
        top_k: int = 5,
        bm25_weight: float = 0.45,
        vector_weight: float = 0.55,
    ) -> list[SearchHit]:
        if not utility.has_collection(collection):
            return []
        col = Collection(collection)
        col.load()
        q_vec = self.embedder.embed_one(query).tolist()
        raw = col.search(
            data=[q_vec],
            anns_field="vector",
            param=self._search_params(col),
            limit=max(top_k, 8),
            output_fields=["text", "metadata"],
        )
        vec_hits = list(raw[0]) if raw else []
        docs = self._docs.get(collection)
        if docs is None:
            # 进程重启后从 Milvus 拉回文本，重建 BM25
            rows = col.query(expr="pk >= 0", output_fields=["text", "metadata"], limit=16384)
            texts = [r.get("text", "") for r in rows]
            metas = []
            for r in rows:
                try:
                    metas.append(json.loads(r.get("metadata") or "{}"))
                except json.JSONDecodeError:
                    metas.append({})
            docs = {
                "texts": texts,
                "metadatas": metas,
                "tokens": [tokenize(t) for t in texts],
            }
            self._docs[collection] = docs

        q_toks = tokenize(query)
        bm25 = _bm25_scores(q_toks, docs["tokens"])
        if bm25.size and bm25.max() > 0:
            bm25 = bm25 / (bm25.max() + 1e-9)
        text_to_idx = {t: i for i, t in enumerate(docs["texts"])}

        fused_scores: dict[int, float] = {i: float(bm25_weight * bm25[i]) for i in range(len(docs["texts"]))}
        if vec_hits:
            vmax = max(float(h.score) for h in vec_hits) or 1.0
            for h in vec_hits:
                text = h.entity.get("text")
                idx = text_to_idx.get(text)
                if idx is None:
                    continue
                fused_scores[idx] = fused_scores.get(idx, 0.0) + vector_weight * (float(h.score) / vmax)

        ranked = sorted(fused_scores.items(), key=lambda kv: -kv[1])[:top_k]
        hits = []
        for idx, score in ranked:
            hits.append(
                SearchHit(
                    text=docs["texts"][idx],
                    score=float(score),
                    metadata=docs["metadatas"][idx],
                    collection=collection,
                )
            )
        return hits

    def stats(self) -> dict:
        return {name: len(docs.get("texts") or []) for name, docs in self._docs.items()}
