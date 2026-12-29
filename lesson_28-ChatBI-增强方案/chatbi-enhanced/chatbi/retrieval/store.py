"""内存向量库：一套 store，按 collection 拆开（方案 4.3）。"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from chatbi.retrieval.embedder import tokenize, get_embedder


def _bm25_scores(query_tokens: list[str], docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75) -> np.ndarray:
    n = len(docs_tokens)
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    df: dict[str, int] = {}
    for toks in docs_tokens:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    avgdl = sum(len(t) for t in docs_tokens) / n
    scores = np.zeros(n, dtype=np.float32)
    for i, toks in enumerate(docs_tokens):
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        dl = len(toks) or 1
        s = 0.0
        for t in query_tokens:
            if t not in tf:
                continue
            n_t = df.get(t, 0)
            idf = np.log(1 + (n - n_t + 0.5) / (n_t + 0.5))
            freq = tf[t]
            s += idf * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / avgdl))
        scores[i] = s
    return scores


@dataclass
class SearchHit:
    text: str
    score: float
    metadata: dict
    collection: str


@dataclass
class MemoryStore:
    embedder: object = field(default_factory=get_embedder)
    collections: dict = field(default_factory=dict)

    def upsert(self, collection: str, texts: list[str], metadatas: list[dict] | None = None) -> None:
        metadatas = metadatas or [{} for _ in texts]
        vectors = self.embedder.embed(texts)
        tokens = [tokenize(t) for t in texts]
        self.collections[collection] = {
            "texts": texts,
            "metadatas": metadatas,
            "vectors": vectors,
            "tokens": tokens,
        }

    def search(
        self,
        collection: str,
        query: str,
        top_k: int = 5,
        bm25_weight: float = 0.45,
        vector_weight: float = 0.55,
    ) -> list[SearchHit]:
        col = self.collections.get(collection)
        if not col or not col["texts"]:
            return []
        q_vec = self.embedder.embed_one(query)
        vecs = col["vectors"]
        vec_scores = vecs @ q_vec
        q_toks = tokenize(query)
        bm25 = _bm25_scores(q_toks, col["tokens"])
        if bm25.max() > 0:
            bm25 = bm25 / (bm25.max() + 1e-9)
        if vec_scores.max() > 0:
            vec_norm = (vec_scores + 1) / 2
        else:
            vec_norm = vec_scores
        fused = bm25_weight * bm25 + vector_weight * vec_norm
        idxs = np.argsort(-fused)[:top_k]
        hits = []
        for i in idxs:
            hits.append(
                SearchHit(
                    text=col["texts"][int(i)],
                    score=float(fused[int(i)]),
                    metadata=col["metadatas"][int(i)],
                    collection=collection,
                )
            )
        return hits

    def stats(self) -> dict:
        return {name: len(col.get("texts") or []) for name, col in self.collections.items()}


def build_store():
    """按配置选择内存向量或 Milvus。检索接口相同。"""
    from chatbi.config import VECTOR_BACKEND

    backend = (VECTOR_BACKEND or "memory").lower()
    if backend == "milvus":
        from chatbi.retrieval.milvus_store import MilvusStore

        return MilvusStore()
    return MemoryStore()

