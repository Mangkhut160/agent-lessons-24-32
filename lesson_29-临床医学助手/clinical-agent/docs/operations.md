# 运行与运维

## 1. 本地运行

```bash
clinical-agent smoke
clinical-agent serve --reload
clinical-agent web
```

## 2. 容器运行

项目默认配置：

```bash
cp .env.example .env
docker compose -f deploy/docker-compose.yml up --build
```

完整版：

```bash
docker compose -f deploy/docker-compose.full.yml up --build
```

会话状态当前保存在进程内 `MemorySaver`：服务重启或多实例部署会丢失上下文。生产化时需替换为共享 Checkpointer（如 Redis 或数据库）。

## 3. 健康检查

- `/health`：基础状态、版本、运行模式；
- `/health/live`：进程存活；
- `/health/ready`：依赖层就绪情况。

## 4. 故障排查

| 现象 | 检查 |
| --- | --- |
| 导入失败 | 是否执行 `pip install -e .` |
| 资源找不到 | 是否为 editable install 或 wheel 包含 resources |
| 临床接口 401 | `.env` 是否配置了 `API_KEY` |
| CORS 失败 | `ALLOWED_ORIGINS` 是否包含 Web 地址 |
| Neo4j 不连接 | `GRAPHRAG_BACKEND` 与 Neo4j 配置 |
| 图无限循环 | 检查回退计数与条件边终止出口 |

## 5. 发布检查

```bash
make check
```

另外确认：

- `.env` 未进入构建上下文；
- 日志不含真实患者信息；
- API 只在内网或受保护网关后暴露；
- 镜像版本与模型、规则版本可追溯。
