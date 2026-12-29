"""ChatBI 增强版全局配置。

默认走方案 M1：双 Agent + 检索压缩血缘 + 只读沙盒 + Web/API。
P1 旋钮：语义缓存 / Few-shot 默认开；EXPLAIN / 多候选 / 图表默认关。
"""

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SQL_DIR = ROOT_DIR / "sql"


def _load_dotenv() -> None:
    """README 要求可 source .env；这里在未 export 时也读取，已有环境变量不覆盖。"""
    path = ROOT_DIR / ".env"
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

# 演示域：单库电商七表。多库 Router 仅做成配置常量。
DATABASE_ROUTER = {
    "default": "ecommerce",
}

DB_CONFIG = {
    # sqlite：本地 Demo / 测试；mysql：对接原 chatbi-application 的 ecommerce 库
    "dialect": os.getenv("CHATBI_DB_DIALECT", "sqlite"),
    "sqlite_path": os.getenv(
        "CHATBI_SQLITE_PATH",
        str(ROOT_DIR / "data" / "ecommerce.db"),
    ),
    "host": os.getenv("CHATBI_DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("CHATBI_DB_PORT", "3306")),
    "database": os.getenv("CHATBI_DB_NAME", "ecommerce"),
    "user": os.getenv("CHATBI_DB_USER", "root"),
    "password": os.getenv("CHATBI_DB_PASSWORD", ""),
    "connect_timeout": int(os.getenv("CHATBI_DB_CONNECT_TIMEOUT", "5")),
    "read_timeout": int(os.getenv("CHATBI_DB_READ_TIMEOUT", "10")),
    "write_timeout": int(os.getenv("CHATBI_DB_WRITE_TIMEOUT", "10")),
}

# Planner 用通用模型；Coder 可用同一端点或换成代码向模型。不训 Planner。
PLANNER_LLM = {
    "model": os.getenv("CHATBI_PLANNER_MODEL", "deepseek-chat"),
    "base_url": os.getenv("CHATBI_LLM_BASE_URL", "https://api.deepseek.com/v1"),
    "api_key": os.getenv("CHATBI_LLM_API_KEY", ""),
    "temperature": 0,
}

CODER_LLM = {
    "model": os.getenv("CHATBI_CODER_MODEL", PLANNER_LLM["model"]),
    "base_url": os.getenv("CHATBI_LLM_BASE_URL", PLANNER_LLM["base_url"]),
    "api_key": os.getenv("CHATBI_LLM_API_KEY", PLANNER_LLM["api_key"]),
    "temperature": 0,
}

# mock：不调外部 LLM，走 Fallback 计划 + 启发式 Coder，保证离线可跑。
# auto：有 api_key 则调模型，失败再 Fallback。
LLM_MODE = os.getenv("CHATBI_LLM_MODE", "mock")  # mock | auto | live

SANDBOX_CONFIG = {
    "max_rows": int(os.getenv("CHATBI_MAX_ROWS", "200")),
    "timeout_seconds": float(os.getenv("CHATBI_SQL_TIMEOUT", "8")),
    "force_limit": True,
    "explain_enabled": os.getenv("CHATBI_EXPLAIN", "0") == "1",
    "max_repair_rounds": 3,
}

FEATURE_FLAGS = {
    "semantic_cache": os.getenv("CHATBI_SEM_CACHE", "1") == "1",
    "fewshot": os.getenv("CHATBI_FEWSHOT", "1") == "1",
    "schema_column_pruning": os.getenv("CHATBI_SCHEMA_COLUMN_PRUNING", "0") == "1",
    "multi_candidate": os.getenv("CHATBI_MULTI_CANDIDATE", "0") == "1",
    "chart": os.getenv("CHATBI_CHART", "0") == "1",
    "explain": SANDBOX_CONFIG["explain_enabled"],
}

# 默认 N=1；仅 Hard / 低置信时 N=2~3
CODER_CONFIG = {
    "default_n": 1,
    "hard_n": 3,
    "low_confidence_threshold": 0.45,
}

VECTOR_BACKEND = os.getenv("CHATBI_VECTOR_BACKEND", "memory")  # memory | milvus
# Demo 也必须用真实句向量模型；hash 仅单测加速。
EMBEDDING_BACKEND = os.getenv("CHATBI_EMBEDDING", "huggingface")  # huggingface | hash
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-large-zh-v1.5"
HUB_EMBEDDING_MODEL = "BAAI/bge-large-zh-v1.5"

EMBEDDING_CONFIG = {
    "backend": EMBEDDING_BACKEND,
    "model_path": os.getenv("CHATBI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
    "hub_model": os.getenv("CHATBI_EMBEDDING_HUB", HUB_EMBEDDING_MODEL),
    "hash_dim": 256,
    "device": os.getenv("CHATBI_EMBEDDING_DEVICE", "cpu"),
}

# 方案 4.3：生产 1 个向量库，按 collection 拆开；本地 Demo 可用内存向量。
MILVUS_CONFIG = {
    "host": os.getenv("CHATBI_MILVUS_HOST", "127.0.0.1"),
    "port": int(os.getenv("CHATBI_MILVUS_PORT", "19530")),
    "token": os.getenv("CHATBI_MILVUS_TOKEN", ""),
    "collections": {
        "schema_tables": "ecommerce_schema_tables",
        "schema_columns": "ecommerce_schema_columns",
        "metrics": "ecommerce_metrics",
        "values": "ecommerce_values",
        "fewshot": "ecommerce_fewshot",
        "sem_cache": "ecommerce_sem_cache",
    },
}

RETRIEVAL_CONFIG = {
    "table_top_k": 4,
    "column_top_k": 12,
    "metric_top_k": 3,
    "value_top_k": 6,
    "fewshot_top_k": 3,
    "hybrid_bm25_weight": 0.45,
    "hybrid_vector_weight": 0.55,
}

CACHE_CONFIG = {
    "enabled": FEATURE_FLAGS["semantic_cache"],
    "skeleton_sim_threshold": 0.88,
    "admit_first_pass_only": True,
}

MCP_SERVER_PORT = int(os.getenv("CHATBI_MCP_PORT", "8788"))
API_HOST = os.getenv("CHATBI_API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("CHATBI_API_PORT", "8000"))
API_KEY = os.getenv("CHATBI_API_KEY", "")
SENSITIVE_COLUMNS = {"phone", "email", "shipping_address"}

EFFECTIVE_TABLES = {
    "customers": "客户信息表，存储客户基本资料、注册信息和会员等级",
    "categories": "商品分类表，存储商品的分类层级结构",
    "products": "商品信息表，存储商品名称、价格、品牌、库存等",
    "orders": "订单主表，存储订单基本信息、金额和状态",
    "order_items": "订单明细表，存储每笔订单中的商品明细",
    "payments": "支付记录表，存储订单的支付方式和状态",
    "reviews": "商品评价表，存储客户对商品的评分和评论",
}

VALUE_INDEX_COLUMNS = {
    "products": ["brand", "product_name"],
    "categories": ["category_name"],
    "customers": ["province", "city"],
    "orders": ["shipping_province", "shipping_city", "status"],
    "payments": ["payment_method", "status"],
}
