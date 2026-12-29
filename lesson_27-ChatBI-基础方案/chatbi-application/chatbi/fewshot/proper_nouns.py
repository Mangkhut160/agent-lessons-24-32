"""高维列专有名词检索工具

处理品牌名、商品名、地名等高基数文本列的模糊匹配问题。
从数据库中提取所有不重复的专有名词值，存入 Milvus 向量库，
Agent 在生成 WHERE 条件前可调用此工具查找正确的拼写。

典型场景：
- 用户说"江浙沪" → 展开为 "浙江、江苏、上海" (区域别名)
- 用户说"华威手机销量" → 检索到 "华为" (products.brand)
- 用户说"广州省的订单" → 检索到 "广东" (customers.province)
- 用户说"电子产品" → 检索到 "电子产品" (categories.category_name)
"""

from langchain_core.tools import tool
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_milvus import Milvus
from pymilvus import MilvusClient

from chatbi.config import (
    EMBEDDING_CONFIG,
    MILVUS_CONFIG,
    PROPER_NOUN_CONFIG,
)
from chatbi.mcp_server.database import query as db_query


# Milvus collection 名称（与 few-shot 示例分开存储）
_COLLECTION_NAME = MILVUS_CONFIG["proper_noun_collection_name"]

# 模块级变量，避免重复初始化
_vectorstore: Milvus | None = None


def _get_embeddings() -> HuggingFaceEmbeddings:
    """获取 Embedding 模型（复用 Few-shot 同一个模型）"""
    return HuggingFaceEmbeddings(
        model_name=EMBEDDING_CONFIG["model_path"],
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )


def _milvus_connection_args() -> dict:
    """构建 Milvus 连接参数"""
    uri = f"http://{MILVUS_CONFIG['host']}:{MILVUS_CONFIG['port']}"
    args = {"uri": uri}
    if MILVUS_CONFIG.get("token"):
        args["token"] = MILVUS_CONFIG["token"]
    return args


def _extract_distinct_values() -> tuple[list[str], list[dict]]:
    """从数据库中提取所有配置的高维列的不重复值

    Returns:
        (texts, metadatas): 文本列表和对应的元数据列表
    """
    columns_config = PROPER_NOUN_CONFIG.get("columns", {})
    texts = []
    metadatas = []

    for table_name, columns in columns_config.items():
        for column in columns:
            sql = f"SELECT DISTINCT `{column}` AS val FROM `{table_name}` WHERE `{column}` IS NOT NULL AND `{column}` != ''"
            try:
                rows = db_query(sql)
                for row in rows:
                    val = str(row["val"]).strip()
                    if val:
                        texts.append(val)
                        metadatas.append({
                            "table": table_name,
                            "column": column,
                        })
            except Exception as e:
                print(f"⚠️ 提取 {table_name}.{column} 的专有名词失败: {e}")

    return texts, metadatas


def build_proper_noun_index() -> Milvus | None:
    """构建高维列专有名词向量索引

    从数据库中抽取所有不重复的专有名词值，向量化后存入 Milvus。
    如果配置未启用或数据库无数据，返回 None。

    Returns:
        Milvus 向量存储实例，或 None
    """
    global _vectorstore

    if not PROPER_NOUN_CONFIG.get("enabled", False):
        return None

    if _vectorstore is not None:
        return _vectorstore

    connection_args = _milvus_connection_args()
    client = MilvusClient(**connection_args)
    if client.has_collection(_COLLECTION_NAME) and not PROPER_NOUN_CONFIG.get(
        "rebuild", False
    ):
        _vectorstore = Milvus(
            embedding_function=_get_embeddings(),
            collection_name=_COLLECTION_NAME,
            connection_args=connection_args,
        )
        return _vectorstore

    texts, metadatas = _extract_distinct_values()
    if not texts:
        print("⚠️ 未提取到任何专有名词数据，跳过索引构建")
        return None

    print(f"📦 正在构建专有名词索引: {len(texts)} 个值...")

    embeddings = _get_embeddings()
    _vectorstore = Milvus.from_texts(
        texts=texts,
        metadatas=metadatas,
        embedding=embeddings,
        collection_name=_COLLECTION_NAME,
        connection_args=connection_args,
        drop_old=True,
    )

    print(f"✅ 专有名词索引构建完成: {len(texts)} 个值")
    return _vectorstore


def _format_alias_match(keyword: str) -> str | None:
    """把显式的多值业务别名展开成可直接使用的 SQL 条件。"""
    alias = PROPER_NOUN_CONFIG.get("aliases", {}).get(keyword.strip())
    if not alias:
        return None

    values = alias.get("values", [])
    columns = alias.get("columns", [])
    if not values or not columns:
        return None

    quoted_values = ", ".join(
        "'" + str(value).replace("'", "''") + "'"
        for value in values
    )
    lines = [
        f"业务术语“{keyword}”可展开为：{', '.join(map(str, values))}",
        "",
        "可用的字段条件：",
    ]
    for item in columns:
        table = item.get("table", "")
        column = item.get("column", "")
        if table and column:
            lines.append(f"- `{table}`.`{column}` IN ({quoted_values})")

    lines.extend([
        "",
        "请根据问题选择客户所在省份或订单收货省份，"
        "不要把“江浙沪”直接写进等值条件。",
    ])
    return "\n".join(lines)


def create_proper_noun_tool():
    """创建专有名词检索工具（LangChain Tool）

    Agent 可以在生成 SQL 的 WHERE 条件前调用此工具，
    输入用户提到的品牌名/商品名/地名等，获取数据库中的正确拼写。

    Returns:
        LangChain Tool 实例，或 None（如果未启用）
    """
    if not PROPER_NOUN_CONFIG.get("enabled", False):
        return None

    # 确保索引已构建
    vectorstore = build_proper_noun_index()
    if vectorstore is None:
        return None

    top_k = PROPER_NOUN_CONFIG.get("top_k", 5)

    @tool
    def lookup_proper_noun(keyword: str) -> str:
        """在数据库中查找与输入关键词最匹配的专有名词（品牌名、商品名、地名、分类名等）。
        当用户的查询中包含品牌、商品名称、省份、城市等专有名词，且你不确定其在数据库中的准确写法时，
        必须先调用此工具查找正确的值，再将其用于 SQL 的 WHERE 条件中。

        参数 keyword: 用户提到的专有名词或业务区域名称，例如 "江浙沪"、"华威"、"广州省"、"电子类"。
        """
        alias_result = _format_alias_match(keyword)
        if alias_result:
            return alias_result

        docs = vectorstore.similarity_search(keyword, k=top_k)

        if not docs:
            return f"未找到与 '{keyword}' 匹配的专有名词。"

        lines = [f"与 '{keyword}' 最匹配的数据库专有名词："]
        for i, doc in enumerate(docs, 1):
            table = doc.metadata.get("table", "")
            column = doc.metadata.get("column", "")
            lines.append(f"  {i}. `{table}`.`{column}` = '{doc.page_content}'")

        lines.append("")
        lines.append("请在 SQL 的 WHERE 条件中使用上述准确的值。")
        return "\n".join(lines)

    return lookup_proper_noun
