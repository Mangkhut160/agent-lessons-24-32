"""离线建索引：表/列、口径、维度值、Few-shot 写入当前向量后端。"""

from __future__ import annotations

from chatbi.pipeline import ChatBIEngine, reset_engine
from chatbi.config import VECTOR_BACKEND, EMBEDDING_BACKEND, DB_CONFIG


def main():
    reset_engine()
    engine = ChatBIEngine()
    stats = {}
    if hasattr(engine.index.store, "stats"):
        stats = engine.index.store.stats()
    print("向量后端:", VECTOR_BACKEND)
    print("Embedding:", EMBEDDING_BACKEND)
    print("业务库:", DB_CONFIG.get("dialect"), DB_CONFIG.get("database") or DB_CONFIG.get("sqlite_path"))
    print("collection 条数:", stats or "(已写入)")
    if VECTOR_BACKEND == "memory":
        print("注意：memory 后端的索引只活在当前进程，api/web/cli 启动时会再构建一遍。")
        print("      预建索引请用 CHATBI_VECTOR_BACKEND=milvus。")
    print("✅ 索引构建完成。后续请求走检索，不再让模型编表名。")


if __name__ == "__main__":
    main()
