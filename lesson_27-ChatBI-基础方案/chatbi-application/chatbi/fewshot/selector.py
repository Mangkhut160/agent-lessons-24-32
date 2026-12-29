"""基于 Milvus 的语义相似度 Few-shot 选择器

使用本地 Milvus Docker 容器 + 本地 HuggingFace Embedding 模型，
根据用户输入的问题检索最相似的 query-SQL 示例。
"""

from langchain_huggingface import HuggingFaceEmbeddings
from langchain_milvus import Milvus
from pymilvus import MilvusClient

from chatbi.config import EMBEDDING_CONFIG, FEW_SHOT_CONFIG, MILVUS_CONFIG
from chatbi.fewshot.examples import FEW_SHOT_EXAMPLES


class FewShotSelector:
    """基于 Milvus 的动态 Few-shot 选择器

    将 query-SQL 示例存入 Milvus，查询时根据语义相似度检索 top-k 个示例。
    支持动态添加新示例（如用户确认过的正确 query-SQL 对）。
    """

    def __init__(self):
        self._embeddings = HuggingFaceEmbeddings(
            model_name=EMBEDDING_CONFIG["model_path"],
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        self._top_k = FEW_SHOT_CONFIG["top_k"]
        self._vectorstore = self._init_vectorstore()

    def _connection_args(self) -> dict:
        """构建 Milvus 连接参数"""
        uri = f"http://{MILVUS_CONFIG['host']}:{MILVUS_CONFIG['port']}"
        args = {"uri": uri}
        if MILVUS_CONFIG.get("token"):
            args["token"] = MILVUS_CONFIG["token"]
        return args

    def _init_vectorstore(self) -> Milvus:
        """初始化 Milvus 向量存储，加载内置示例"""
        connection_args = self._connection_args()
        collection_name = MILVUS_CONFIG["collection_name"]
        client = MilvusClient(**connection_args)
        exists = client.has_collection(collection_name)
        if exists and not FEW_SHOT_CONFIG.get("rebuild", False):
            return Milvus(
                embedding_function=self._embeddings,
                collection_name=collection_name,
                connection_args=connection_args,
            )

        texts = [ex["question"] for ex in FEW_SHOT_EXAMPLES]
        metadatas = [
            {
                "sql": ex["sql"],
                "tables": ", ".join(ex["tables"]),
                "category": ex["category"],
            }
            for ex in FEW_SHOT_EXAMPLES
        ]

        vectorstore = Milvus.from_texts(
            texts=texts,
            metadatas=metadatas,
            embedding=self._embeddings,
            collection_name=collection_name,
            connection_args=connection_args,
            drop_old=True,
        )
        return vectorstore

    def select(self, query: dict) -> list[dict]:
        """根据用户问题检索最相似的示例

        Args:
            query: {"question": "用户问题"}

        Returns:
            最相似的 top-k 个示例列表
        """
        question = query["question"]
        docs = self._vectorstore.similarity_search(question, k=self._top_k)

        results = []
        for doc in docs:
            results.append({
                "question": doc.page_content,
                "sql": doc.metadata.get("sql", ""),
                "tables": doc.metadata.get("tables", ""),
                "category": doc.metadata.get("category", ""),
            })
        return results

    def add_examples(self, new_examples: list[dict]):
        """动态添加新示例到 Milvus（支持在线学习）

        Args:
            new_examples: [{"question": "...", "sql": "...", "tables": [...], "category": "..."}]
        """
        texts = [ex["question"] for ex in new_examples]
        metadatas = [
            {
                "sql": ex["sql"],
                "tables": ", ".join(ex["tables"]) if isinstance(ex["tables"], list) else ex["tables"],
                "category": ex["category"],
            }
            for ex in new_examples
        ]
        self._vectorstore.add_texts(texts=texts, metadatas=metadatas)


def build_few_shot_selector() -> FewShotSelector:
    """构建 Few-shot 选择器（工厂函数）"""
    return FewShotSelector()


def format_few_shot_examples(selected_examples: list[dict]) -> str:
    """将检索到的示例格式化为 Prompt 片段

    Args:
        selected_examples: selector.select() 返回的示例列表

    Returns:
        格式化后的 few-shot 文本块
    """
    if not selected_examples:
        return ""

    lines = []
    for i, ex in enumerate(selected_examples, 1):
        lines.append(f"示例 {i}:")
        lines.append(f"  问题: {ex['question']}")
        lines.append(f"  SQL: {ex['sql']}")
        lines.append("")

    return "\n".join(lines)
