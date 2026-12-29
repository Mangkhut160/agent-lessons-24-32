# 架构

## 1. 分层

```text
cli / api
  -> multi_doc (supervisor -> researchers -> synthesizer)
    -> agent (single-document LangGraph)
      -> tools (navigation)
        -> index (tree / pages / tables / BM25)
          -> ingest (PDF parser)
```

| 层 | 职责 | 目录 |
| --- | --- | --- |
| CLI / API | 参数、响应契约、错误码 | `src/ledgerlens/cli.py`、`api/` |
| Agent | 计划、行动、观察、终止条件 | `agent/` |
| Tools | 目录、读章节、搜页、找表、读表、引用 | `tools/` |
| Index | 加载索引、页文本、BM25 | `index/` |
| Ingest | PDF -> 目录树、页文本、表格 | `ingest/` |

边界：

- `tools/` 不调用模型，只做确定性读操作；
- `agent/` 不直接读 PDF，只通过工具；
- `api/` 不写业务判断，只做请求编排。

## 2. 核心数据

`ingest` 产出三份文件：

- `tree.json`：`SectionNode` 树，含标题、层级、起止页、父子关系；
- `pages.json`：页码 -> 清洗后的页文本；
- `tables.json`：页码、表题、表头、行。

树来自 PDF 自带的 TOC。页范围由同级下一个节点的起始页决定；`page_section` 记录每页属于哪个最深节点。

## 3. Agent 循环

```text
START -> planner -> act -> (status? END : planner)
```

- `planner`：模型输出一个 `PlanAction`（动作 + 参数 + 理由）；
- `act`：执行工具，或生成最终答案；
- 条件边：`status` 有值就结束，否则回到 planner；
- 终止条件：`answered`、`insufficient`、`max_steps`。

规划器输出会经过一层参数规整：缺 `query` 时用原问题补，缺 `section_id` 时退化为搜索，第一步不允许直接读表/读章节，重复动作会强制收敛到回答。这样模型能力较弱时也不会把循环跑死。

## 4. 引用

最终答案的每条 `Citation` 包含 `doc_id`、页码、章节、原文摘录和 `verified`。`cite` 工具会把摘录和页文本做归一化匹配；模型只给页码时，`suggest_quote` 从该页挑一条和问题最相关、带数字的句子。

多文档合成时，引用还要经过 `_validate_citation`：逐字不命中就用问题重挑候选句，再校验一次。`verified` 只证明“原文里确实有这段字”，不证明“这段话一定支持结论”，所以 UI 始终展示页码和原文。

## 5. 多文档

```text
START -> supervisor -> researcher -> (还有任务? researcher : synthesizer) -> END
```

- `supervisor` 读取文档清单，输出 `ResearchPlan`：每个任务包含 `doc_id`、子问题和理由；
- `researcher` 复用单文档 `LedgerLensAgent`，每次只研究一份文档；
- `synthesizer` 只根据分文档结果写对比答案，并回填 `doc_id/page/quote`；
- 任一研究员失败不会中断全局，失败会记在 `DocResearchResult.status` 里。

多文档层不直接读 PDF，也不直接调工具；它只负责“分工、汇总、引用归属”。

## 6. 产品界面

`GET /` 托管 `frontend/dist`（React + Vite 构建的研究台）：左侧答案与引用卡，右侧研究计划与逐步 trace，覆盖空、研究中、answered、insufficient、error 五种状态。开发期用 Vite proxy 连后端；未构建前端时回退到 `api/ui.py` 的单页占位界面。`POST /ask-multi` 返回 `MultiDocResult`，前端只消费结构化字段，不解析日志。`/docs` 保留 OpenAPI 调试入口。
