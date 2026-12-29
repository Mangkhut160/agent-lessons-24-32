# agent_repro：Claude Code 核心链路的可运行复现

这个文件夹放的是「能跑起来」的最小 Agent 实现，按架构层拆成多个模块，用来验证《ClaudeCode架构》讲义里的每一条架构论断。

**整份只依赖 Python 标准库，默认用假模型离线跑通。** 每个模块只定义、不执行；运行演示看 `demo.py`。

- 配套讲义：`../ClaudeCode架构.ipynb`（讲"为什么这样设计"，并在对应小节引用这里的代码）。

## 怎么跑

```bash
cd agent_repro
python demo.py
```

默认离线（`MockLLM`），会输出一次完整任务轨迹和三个评测用例的汇总。接真实模型时设三个环境变量：

```bash
export AGENT_BASE_URL=...
export AGENT_API_KEY=...
export AGENT_MODEL=...
# 把代码里的 MockLLM 换成 OpenAICompatClient 即可，循环不用改
```

## 模块 → 架构层 对照

讲义每讲一层，都能用下面对应模块的源码交叉验证。行号是模块文件内的位置。

| 架构层 | 讲义章节 | 模块文件 | 关键符号（行号） |
|---|---|---|---|
| 消息与工具调用 | 1.1 | `messages.py` | `ToolCall` L9、`Message` L23 |
| 主循环 | 1.1 | `loop.py` | `MockLLM` L6、`echo` L24、`run_loop` L29-L69 |
| 模型适配 | 1.2 | `model.py` | `OpenAICompatClient` L11 |
| 工具系统 | 1.3 | `tools.py` | `ToolSpec` L14、`ToolRegistry` L28、文件工具 L73-L113、`budget_result` L116、`tool_run_command` L140 |
| 权限门控 | 2.1 | `permission.py` | `PermissionRule` L9、`Decision` L22、`PermissionGate` L27 |
| 上下文组装 | 1.4 | `context.py` | `estimate_tokens` L6、`build_context` L15 |
| 压缩 | 2.2 | `compact.py` | `compact` L14、`CompactBreaker` L57 |
| 会话持久化 | 1.5 | `session.py` | `SessionStore` L9、`find_interrupted` L86 |
| 多 Agent | 1.6 | `multi_agent.py` | `spawn_subagent` L6 |
| MCP 接入 | 1.7 | `mcp.py` | `handle` L9、`MCPClient` L42 |
| 完整 CLI 组装 | 1.1 / 2.x | `cli.py` | `AgentCLI` L8 |
| 评测 | 2.x | `eval.py` | `Case` L17、`run_case` L24 |
| 串联所有演示 | — | `demo.py` | 依次跑上面各模块的最小用例 |

## 说明

- 代码为教学做了简化（比如压缩只做三级、默认不接真实模型），用来亲手跑通每一条论断。
- 读讲义时遇到「真的是这样吗」，翻到对应模块跑一下，或直接在讲义的可运行格验证。
