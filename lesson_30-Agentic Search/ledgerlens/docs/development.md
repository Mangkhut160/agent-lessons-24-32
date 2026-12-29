# 开发

## 1. 环境

```bash
python -m pip install -e ".[dev]"
cp .env.example .env
pytest
```

## 2. 换一份年报

```bash
ledgerlens ingest data/raw/your_report.pdf --doc-id your_doc
ledgerlens ask "..." --doc-id your_doc
```

`doc_id` 决定 `data/index/<doc_id>/` 的目录名。换文档不需要改代码，但需要确认：

- PDF 有可提取的文本层（扫描件先 OCR）；
- 有可用的 TOC（没有 TOC 时，当前实现只会得到空树）；
- 本机装了 MinerU（`pip install mineru`），表格由它解析；装不上时可用 `--tables pymupdf` 退回基线，但表结构和合计行会明显变差。

## 3. 修改工具

工具契约在 `tools/navigation.py`。新增工具时同步改三处：

1. `TOOL_CATALOG` 的描述；
2. `PlanAction.action` 的枚举；
3. `NavigationTools.run` 的 handlers。

工具必须返回 `ToolResult`，并带 `pages`，否则 trace 和引用无法回放。

## 4. 修改 Agent

- 规划提示在 `agent/llm.py` 的 `LLMPlanner`；
- 回答提示在 `LLMAnswerer`；
- 循环和终止条件在 `agent/graph.py`；
- 单测用 `ScriptedPlanner` / `ScriptedAnswerer`，不需要真实模型。

## 5. 多文档

```bash
ledgerlens ask-multi "对比三家 2023 年营业收入及同比增速，谁最高？" --json
```

多文档编排在 `agent/multi_doc.py`：

- `LLMSupervisor`：文档清单 + 问题 -> `ResearchPlan`；
- `MultiDocAgent`：按任务逐个调用单文档 Agent；
- `LLMSynthesizer`：分文档结果 -> `MultiDocAnswer`。

单测通过 `supervisor` / `synthesizer` / `researcher_factory` 注入假实现，不调用真实模型。

## 6. 评测

```bash
PYTHONPATH=src python -m ledgerlens.eval.run_eval --limit 8
PYTHONPATH=src python -m ledgerlens.eval.run_multi_eval
```

结果分别写到 `data/eval_results.json` 和 `data/multi_eval_results.json`。新增题目时同时写 `keywords` 和 `docs`，否则自动评分没有依据。
