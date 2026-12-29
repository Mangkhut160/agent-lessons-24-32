# LedgerLens

**财报深读 Agent**：面向长结构化财务文档的 Agentic Search 产品。

给定一份或多份年报和业务问题，LedgerLens 不会把文档切块后做一次相似度检索，而是先看目录、再定位章节/页码、按需读表和正文，最后给出**带 doc_id/页码引用的答案**和**可回放的导航轨迹**。

v3 支持三份同行业年报的对比研究：主管拆题 → 每份文档一个研究员 → 汇总成带引用的对比结论。

## 它解决什么问题

传统向量 RAG 假设答案躺在若干相似 chunk 里。年报里经常不是：

- 同一个指标在“本期/上期”“合并/母公司”两处出现，相似度几乎一样；
- 数字在表格里，而检索命中的是相邻页的说明文字；
- 答案需要先看目录定位，再跨页核对表格和附注。

LedgerLens 把文档变成一棵可导航的树，让模型自己决定去哪一章、读哪一页、何时停止。

## 快速开始

```bash
cd ledgerlens
python -m pip install -e ".[dev]"
python -m pip install mineru     # 表格解析：MinerU
cp .env.example .env              # 填入 OPENAI_API_KEY / OPENAI_MODEL / OPENAI_BASE_URL

make ingest                       # 解析宁德时代、比亚迪、亿纬锂能三份 2023 年报
ledgerlens ask "2023年末应收账款账面余额和坏账准备余额分别是多少？" --doc-id catl_2023
ledgerlens ask-multi "对比三家 2023 年营业收入及同比增速，谁最高？"

make ui                       # npm install + 构建 React 前端到 frontend/dist
ledgerlens serve --reload     # http://127.0.0.1:8000/ 打开研究台
```

索引是两份解析器的产物：**页码、正文、目录来自 PDF 文本层（PyMuPDF），表格结构来自 MinerU**。
`make ingest` 默认用 MinerU `flash` 档位；换档位用 `make ingest MINERU_TIER=standard`。
只想复现第 4 章的对照实验，可以只跑 PyMuPDF 基线：`make ingest-pymupdf`。

前端开发时开两个终端：

```bash
ledgerlens serve --reload     # 后端 :8000
make ui-dev                   # Vite :5173，/ask* 请求代理到 :8000
```

没有构建前端时，`/` 会回退到 `api/ui.py` 里的单页占位界面，方便只调后端。

也可以直接调用 Python：

```python
from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.index.store import DocumentStore

agent = LedgerLensAgent(DocumentStore("data/index"), "catl_2023", max_steps=8)
result = agent.ask("2023年公司营业收入是多少？同比增长多少？")
print(result.answer)
print(result.citations)
print(result.trace)
```

## 项目结构

```text
ledgerlens/
├── data/raw/                 # 真实年报 PDF
├── data/index/               # 解析产物：tree.json / pages.json / tables.json + MinerU 原始 markdown
├── src/ledgerlens/
│   ├── ingest/pdf.py         # PDF -> 目录树 + 页文本（文本层）
│   ├── ingest/mineru.py      # PDF -> 表格结构（MinerU markdown -> TableBlock）
│   ├── index/                # 索引加载与 BM25
│   ├── tools/navigation.py   # 目录、读章节、搜页、找表、读表、引用
│   ├── agent/graph.py        # 单文档 LangGraph：计划 -> 行动 -> 观察 -> 回答
│   ├── agent/multi_doc.py    # 多文档：supervisor -> researcher -> synthesizer
│   ├── eval/                 # 8 题单文档评测 + 2 题多文档评测
│   ├── api/app.py            # FastAPI：静态托管前端 + /ask /ask-multi
│   ├── api/ui.py             # 未构建前端时的单页占位界面
│   └── cli.py                # Typer
├── frontend/                 # React + Vite 研究台（答案 / 引用卡 / 轨迹）
├── tests/                    # 树、工具、单文档循环、多文档编排的单测
└── docs/                     # 架构、开发、运维、安全边界
```

## 评测结果

同一份年报、同一组 8 道题，Agent 与 BM25 RAG（top-3）对比：

| 指标 | Agent | RAG top-3 |
| --- | --- | --- |
| 关键词覆盖率均值 | 1.00 | 0.94 |
| 引用页命中 | 8/8 | 7/8 |
| 平均步数 | 4.0 | 1 次检索 |

RAG 在简单定位题上很强。差距出现在“相似页/相似列”需要区分的题：例如 2023 年末应收账款，RAG 命中了相邻页的期初数和母公司数，Agent 则回到了 p.167 的合并报表期末列。

多文档对比（3 份年报 × 2 题）：

| 题号 | 状态 | 关键词命中 | 文档覆盖 | 引用逐字校验 | 步数 |
| --- | --- | --- | --- | --- | --- |
| m01 营收与增速 | answered | 7/7 | 3/3 | 6/6 | 27 |
| m02 研发投入与强度 | answered | 7/7 | 3/3 | 4/4 | 24 |

结论可复现：营收规模和增速最高均为比亚迪（6,023.15 亿元，+42.04%）；研发投入金额和占营收比例最高也均为比亚迪（399.18 亿元，6.63%）。

## 技术选型：对标，不是拼装

LedgerLens 的核心竞争力是**文档树 + 导航轨迹 + 引用回溯 + 评测闭环**，不是解析器。因此策略是：

- **核心层自己实现**：树索引、7 个工具、LangGraph 循环、引用校验、评测；
- **解析层分层**：页码与逐字原文用 PDF 文本层（PyMuPDF），表格结构用 MinerU；两者共享物理页码锚点；
- **产品层只对标**：不把 PageIndex、Morphic 直接嵌进运行时；
- **编排层借模式**：v3 已按 Open Deep Research 的 supervisor/researcher 思路落地，但不复用它的搜索与报告栈。

| 项目 | 关系 | 计划 |
| --- | --- | --- |
| PageIndex | 对标 | 作为树索引的 A/B 基线，不进入核心依赖 |
| DeepRead | 借鉴 | 借 `Retrieve` / `ReadSection` 工具拆分与评测思路 |
| MinerU-Document-Explorer | 部分复用 | 借解析/表格后端；`ingest/mineru.py` 只调 CLI 与 markdown，不复用整产品 |
| Morphic | 对标 | 参考 quick/adaptive 交互，不做网页搜索 |
| Open Deep Research | 借鉴 | 多文档阶段的 supervisor/researcher 编排参考 |

许可证要单独评估：PageIndex 是 MIT；Morphic、Open Deep Research 为宽松许可；MinerU 系和 PyMuPDF 的商用条款需要逐一确认。原型可以直接用，产品化前必须完成许可证确认，并保留“换解析器只换一层”的可替换性。

## 迭代状态

| 阶段 | 已交付 |
| --- | --- |
| v0 索引 | PDF -> 目录树、页文本、表格；BM25 页检索 |
| v1 工具 | 7 个只读导航工具；页码与章节回填 |
| v2 Agent | LangGraph 循环、参数守卫、终止条件、trace |
| v3 单文档评测/API | 8 题评测、RAG 基线、FastAPI、CLI、单测 |
| v3 多文档 | supervisor / researcher / synthesizer；3 份年报、2 题对比评测 |
| v3 产品界面 | React + Vite 研究台：五种运行状态、引用卡、可展开轨迹；FastAPI 托管构建产物 |
| 下一步 | OCR、共享 Checkpointer、权限与审计、更多行业样本 |

## 边界

- 只做文档内导航，不做网页搜索；
- 只支持文本型 PDF，扫描件需要先 OCR；
- 索引是离线产物，换文档需要重新 `ingest`；
- 多文档对比依赖统一的指标口径；跨公司会计口径差异需要人工复核；
- 引用校验保证“逐字命中”，不保证“语义一定支持结论”，关键数字仍要回看原页；
- 当前会话无长期记忆，每次提问独立；
- 答案必须带 doc_id/页码引用；没有证据时返回 `insufficient`，不猜。
