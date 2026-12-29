"""ChatBI 全局配置。

所有部署差异通过环境变量覆盖。默认值针对本地教学环境，
但数据库连接、SQL 执行和远程工具默认采用保守策略。
"""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# 数据库配置
DB_CONFIG = {
    "host": os.getenv("CHATBI_DB_HOST", "127.0.0.1"),
    "port": _env_int("CHATBI_DB_PORT", 3306),
    "database": os.getenv("CHATBI_DB_NAME", "ecommerce"),
    "user": os.getenv("CHATBI_DB_USER", "root"),
    "password": os.getenv("CHATBI_DB_PASSWORD", ""),
    "autocommit": True,
    "charset": "utf8mb4",
    "connect_timeout": _env_int("CHATBI_DB_CONNECT_TIMEOUT", 5),
    "read_timeout": _env_int("CHATBI_DB_READ_TIMEOUT", 10),
    "write_timeout": _env_int("CHATBI_DB_WRITE_TIMEOUT", 10),
    "readonly": _env_bool("CHATBI_DB_READONLY", True),
}

# LLM 配置
LLM_CONFIG = {
    "model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
    "base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
    "api_key": os.getenv("DEEPSEEK_API_KEY", ""),
    "temperature": 0,
}

# Embedding 配置（用于动态 Few-shot 向量检索）
# 使用本地部署的 HuggingFace 模型，无需 API Key
EMBEDDING_CONFIG = {
    "model_path": os.getenv(
        "CHATBI_EMBEDDING_MODEL",
        "BAAI/bge-large-zh-v1.5",
    ),
    "hub_model": os.getenv("CHATBI_EMBEDDING_HUB", "BAAI/bge-large-zh-v1.5"),
    "device": os.getenv("CHATBI_EMBEDDING_DEVICE", "cpu"),
}

# Milvus 向量数据库配置（Docker 容器）
# 启动: docker compose -f milvus/docker-compose.yml up -d
MILVUS_CONFIG = {
    "host": os.getenv("CHATBI_MILVUS_HOST", "127.0.0.1"),
    "port": _env_int("CHATBI_MILVUS_PORT", 19530),
    "collection_name": os.getenv("CHATBI_FEWSHOT_COLLECTION", "chatbi_fewshot"),
    "proper_noun_collection_name": os.getenv(
        "CHATBI_PROPER_NOUN_COLLECTION",
        "chatbi_proper_nouns",
    ),
    "token": os.getenv("CHATBI_MILVUS_TOKEN", ""),
}

# 动态 Few-shot 配置
FEW_SHOT_CONFIG = {
    "enabled": _env_bool("CHATBI_FEWSHOT_ENABLED", True),
    "top_k": _env_int("CHATBI_FEWSHOT_TOP_K", 3),
    "rebuild": _env_bool("CHATBI_FEWSHOT_REBUILD", False),
}

# 高维列专有名词检索配置
# 用于处理用户输入的品牌名、商品名、地名等专有名词的模糊匹配问题
# Agent 在生成 WHERE 条件前，可先调用 lookup_proper_noun 工具查找正确拼写
PROPER_NOUN_CONFIG = {
    "enabled": _env_bool("CHATBI_PROPER_NOUN_ENABLED", True),
    "top_k": _env_int("CHATBI_PROPER_NOUN_TOP_K", 5),
    "rebuild": _env_bool("CHATBI_PROPER_NOUN_REBUILD", False),
    # 一个业务表达需要展开成多个数据库值时，使用显式别名映射。
    # 一对多区域名称不能只依赖 Top-K 相似度召回。
    "aliases": {
        "江浙沪": {
            "values": ["浙江", "江苏", "上海"],
            "columns": [
                {"table": "customers", "column": "province"},
                {"table": "orders", "column": "shipping_province"},
            ],
        },
    },
    # 需要建立向量索引的高维列（表名 -> 列名列表）
    "columns": {
        "products": ["brand", "product_name"],
        "categories": ["category_name"],
        "customers": ["province", "city"],
        "orders": ["shipping_province", "shipping_city"],
    },
}

# MCP Server 配置
MCP_SERVER_PORT = _env_int("CHATBI_MCP_PORT", 8787)
API_HOST = os.getenv("CHATBI_API_HOST", "127.0.0.1")
API_PORT = _env_int("CHATBI_API_PORT", 8000)
API_KEY = os.getenv("CHATBI_API_KEY", "")

# MCP 远程服务地址
MCP_SERVERS = {
    "ecommerce-query": {
        "url": f"http://127.0.0.1:{MCP_SERVER_PORT}/sse",
        "transport": "sse",
    },
}

if _env_bool("CHATBI_ENABLE_REMOTE_CHART", False):
    MCP_SERVERS["chart"] = {
        "url": os.getenv(
            "CHATBI_REMOTE_CHART_URL",
            "https://mcp.api-inference.modelscope.net/530c948576c248/sse",
        ),
        "transport": "sse",
    }

ALLOWED_MCP_TOOLS = {
    "list_tables",
    "get_table_schema",
    "get_sample_data",
    "validate_sql",
    "run_sql",
    "explain_result",
    "lookup_proper_noun",
}
if _env_bool("CHATBI_ENABLE_REMOTE_CHART", False):
    ALLOWED_MCP_TOOLS.update(
        {
            "generate_area_chart",
            "generate_bar_chart",
            "generate_boxplot_chart",
            "generate_column_chart",
            "generate_district_map",
            "generate_dual_axes_chart",
            "generate_fishbone_diagram",
            "generate_flow_diagram",
            "generate_funnel_chart",
            "generate_histogram_chart",
            "generate_line_chart",
            "generate_liquid_chart",
            "generate_mind_map",
            "generate_network_graph",
            "generate_organization_chart",
            "generate_path_map",
            "generate_pie_chart",
            "generate_pin_map",
            "generate_radar_chart",
            "generate_sankey_chart",
            "generate_scatter_chart",
            "generate_treemap_chart",
            "generate_venn_chart",
            "generate_violin_chart",
            "generate_waterfall_chart",
            "generate_word_cloud_chart",
            "generate_spreadsheet",
        }
    )

SANDBOX_CONFIG = {
    "max_rows": _env_int("CHATBI_SQL_MAX_ROWS", 200),
    "timeout_seconds": _env_float("CHATBI_SQL_TIMEOUT", 8),
    "max_sql_length": _env_int("CHATBI_SQL_MAX_LENGTH", 10000),
}

SENSITIVE_SAMPLE_COLUMNS = {"phone", "email", "shipping_address"}

# 有效表列表及其业务描述
EFFECTIVE_TABLES = {
    "customers": "客户信息表，存储客户基本资料、注册信息和会员等级",
    "categories": "商品分类表，存储商品的分类层级结构",
    "products": "商品信息表，存储商品名称、价格、品牌、库存等",
    "orders": "订单主表，存储订单基本信息、金额和状态",
    "order_items": "订单明细表，存储每笔订单中的商品明细",
    "payments": "支付记录表，存储订单的支付方式和状态",
    "reviews": "商品评价表，存储客户对商品的评分和评论",
}
