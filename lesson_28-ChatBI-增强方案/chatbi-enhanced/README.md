# ChatBI 企业级智能问数平台

在单 Agent 问数方案基础上，提供表级检索、完整非敏感列 Schema、FK 血缘、Planner/Coder 双 Agent、只读沙盒、槽位继承、语义缓存、FastAPI、Web、评测和训练资产导出。

## 主链路

```text
Web / API
  → 槽位抽取与可选语义缓存
  → 表列 / 口径 / 实体 / Few-shot 检索
  → Schema 选择 + 完整列 + FK 血缘
  → Planner 只出计划
  → Coder 写 SQL
  → AST 校验 → 可选 EXPLAIN → 只读执行
  → data + SQL + warnings + trace
```

多轮对话只继承已确认槽位，每轮重新检索，不把上一轮 SQL 当成本轮事实。

## 环境

```bash
conda create -n chatbi-enhanced python=3.10 pip -y
conda activate chatbi-enhanced
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-full.txt
cp env.example .env
```

`.env` 至少配置本地 Embedding：

```bash
CHATBI_EMBEDDING=huggingface
CHATBI_EMBEDDING_MODEL=/path/to/bge-large-zh
```

## 本地模式

SQLite + 内存向量 + mock Planner/Coder，不依赖 MySQL、Milvus 或外部模型：

```bash
export CHATBI_LLM_MODE=mock
export CHATBI_DB_DIALECT=sqlite
export CHATBI_VECTOR_BACKEND=memory
export CHATBI_EMBEDDING=huggingface
export CHATBI_EMBEDDING_MODEL=/path/to/bge-large-zh

python run.py seed
python run.py index
python run.py eval
```

## 完整模式

```bash
export CHATBI_LLM_MODE=live
export CHATBI_LLM_API_KEY=your-api-key
export CHATBI_LLM_BASE_URL=https://api.deepseek.com/v1
export CHATBI_PLANNER_MODEL=deepseek-chat
export CHATBI_CODER_MODEL=deepseek-chat

export CHATBI_DB_DIALECT=mysql
export CHATBI_DB_HOST=127.0.0.1
export CHATBI_DB_PORT=3306
export CHATBI_DB_NAME=ecommerce
export CHATBI_DB_USER=root
export CHATBI_DB_PASSWORD=

export CHATBI_VECTOR_BACKEND=milvus
export CHATBI_MILVUS_HOST=127.0.0.1
export CHATBI_MILVUS_PORT=19530
```

启动 Milvus：

```bash
docker compose -f milvus/docker-compose.yml up -d
curl -fsS http://127.0.0.1:9091/healthz
```

构建索引：

```bash
python run.py index
```

## 服务

```bash
python run.py api    # http://127.0.0.1:8000/docs
python run.py web    # http://localhost:8501
python run.py mcp    # http://127.0.0.1:8788/sse
python run.py cli
```

`CHATBI_API_KEY` 非空时，`POST /query` 需要请求头：

```text
X-API-Key: <configured-key>
```

`GET /health` 始终公开。

## 评测

```bash
python run.py eval
```

引擎与产品回归分开统计：

- 引擎：当前 3 条 Gold SQL 结果集对齐用例；
- 产品：DML 拦截、多轮槽位、Fallback / 缓存打标。

当前 3 条引擎用例不能代表企业整体 EX。

## 安全

- SQL 使用 `sqlglot` AST 校验；
- 只允许单条 `SELECT / WITH`；
- 表名必须在本次选中表集合中，并叠加七表总白名单；
- 强制 `LIMIT`、执行超时和结果截断；
- MySQL 使用只读事务；
- SQLite 使用 `PRAGMA query_only`；
- 业务写权限不进入 Agent / MCP 配置。

## 测试

```bash
python -m pytest tests -q
```

## 已知边界

- Session 和语义缓存保存在进程内，API 与 Web 不共享；
- 默认返回选中表完整非敏感列；`CHATBI_SCHEMA_COLUMN_PRUNING=1` 仅为实验性列裁剪，需先通过列召回评测；
- 当前评测集较小，主要用于验证链路；
- SFT/GRPO 提供样本、Reward 和导出工具，未在本地执行训练；
- Milvus 适配仍使用 PyMilvus 3.0 ORM API，升级 3.1 前需迁移到 `MilvusClient`。
