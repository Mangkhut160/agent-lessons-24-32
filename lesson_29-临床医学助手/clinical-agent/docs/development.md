# 开发说明

## 1. 环境

```bash
python -m pip install -e ".[dev]"
cp .env.example .env
```

## 2. 常用命令

```bash
make lint
make unit
make integration
make smoke
make check
```

## 3. 修改节点

1. 确认输入字段已经存在于 `ClinicalState`；
2. 明确节点写回字段；
3. 失败时写入 `errors`；
4. 补单元测试或集成测试；
5. 更新 `docs/architecture.md`。

## 4. 修改条件边

必须同时验证：

- 每个出口的触发条件；
- 追问轮次上限（`follow_up_round` 与 `max_follow_up_rounds`）；
- 空输入或空结果的终止路径；
- 图不会触发递归上限。

## 5. 新增依赖

依赖统一写入 `pyproject.toml`：

- 运行必需放 `dependencies`；
- 开发与测试放 `dev`；
- Neo4j、FHIR、Presidio 放 `full`。

不要重新引入单独维护的 `requirements.txt`。

