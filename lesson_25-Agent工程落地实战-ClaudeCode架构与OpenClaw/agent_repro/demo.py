# 运行所有模块的演示，按课件章节顺序执行。
# 用法：cd agent_repro && python demo.py
# 默认离线（MockLLM）；设 AGENT_BASE_URL / AGENT_API_KEY / AGENT_MODEL 可接真实模型。

import os
import tempfile
from pathlib import Path

from messages import Message, ToolCall
from loop import MockLLM, echo, run_loop
from model import OpenAICompatClient
from tools import (ToolSpec, ToolRegistry, tool_read_file, tool_write_file,
                   tool_list_dir, tool_grep, budget_result, tool_run_command)
from permission import PermissionRule, Decision, PermissionGate
from context import estimate_tokens, build_context
from compact import compact, CompactBreaker
from session import SessionStore, find_interrupted
from multi_agent import spawn_subagent
from mcp import MCP_SERVER, MCPClient
from cli import AgentCLI
from eval import Case, run_case

script = [
    Message("assistant", "", [ToolCall("call_1", "echo", {"text": "hello harness"})]),
    Message("assistant", "工具已经返回 hello harness，任务完成。"),
]

answer, history, trace = run_loop(
    llm=MockLLM(script),
    user_input="试一下 echo 工具",
    tools={"echo": echo},
)

print("最终回答：", answer)
print("\n执行轨迹：")
for kind, name, detail in trace:
    if kind == "tool":
        print(f"  tool      {name:12s} {detail}")
    else:
        label = ("调用 " + ",".join(detail)) if detail else "纯文本"
        print(f"  assistant {label:12s} {name[:50]}")

print("\n消息条数：", len(history))


base_url = os.environ.get("AGENT_BASE_URL")
api_key = os.environ.get("AGENT_API_KEY")
model_name = os.environ.get("AGENT_MODEL")

if base_url and api_key and model_name:
    print(f"已检测到配置：{base_url} / {model_name}")
    print("可以把 run_loop 的第一个参数换成 OpenAICompatClient。")
else:
    print("未配置真实模型，继续使用 MockLLM。")
    print("需要联网时设置 AGENT_BASE_URL、AGENT_API_KEY、AGENT_MODEL 三个环境变量。")

workspace = Path(tempfile.mkdtemp(prefix="agent_workspace_"))
(workspace / "hello.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

registry = ToolRegistry(workspace)
registry.register(ToolSpec(
    "read_file", "读取工作目录内的文本文件",
    {"required": ["path"]}, tool_read_file,
))
registry.register(ToolSpec(
    "write_file", "写入工作目录内的文本文件",
    {"required": ["path", "content"]}, tool_write_file,
))
registry.register(ToolSpec(
    "list_dir", "列出目录内容",
    {"required": []}, tool_list_dir,
))
registry.register(ToolSpec(
    "grep", "在目录内按正则搜索",
    {"required": ["pattern"]}, tool_grep,
))

print("已注册工具：", [s.name for s in registry.specs()])
print("\n--- list_dir ---")
print(registry.execute(ToolCall("c1", "list_dir", {})))
print("\n--- read_file ---")
print(registry.execute(ToolCall("c2", "read_file", {"path": "hello.py"})))
print("\n--- 路径越界测试 ---")
print(registry.execute(ToolCall("c3", "read_file", {"path": "../../etc/passwd"})))

long_text = "\n".join(f"line {i}: " + "x" * 20 for i in range(100))
print("原始长度：", len(long_text))
print("回注内容：")
print(budget_result(registry, "call_long", long_text))

sample_calls = [
    ToolCall("c1", "read_file", {"path": "src/utils.py"}),
    ToolCall("c2", "write_file", {"path": "src/utils.py", "content": "..."}),
    ToolCall("c3", "bash", {"command": "pytest -q"}),
    ToolCall("c4", "bash", {"command": "sudo rm -rf /"}),
]

rules = [
    PermissionRule("bash", "sudo *", "deny"),
    PermissionRule("write_file", "tests/*", "allow"),
]

for mode in ["plan", "default", "acceptEdits", "bypass"]:
    gate = PermissionGate(mode=mode, rules=rules)
    print(f"\n模式：{mode}")
    for call in sample_calls:
        d = gate.check(call)
        print(f"  {call.name:11s} {str(call.args)[:38]:40s} -> {d.action:5s} ({d.reason})")

agent_md = """# 项目约定
- 所有函数必须带类型标注
- 修改代码后运行 pytest
- 不要修改 tests/ 下的文件
"""

history = [
    Message("user", "看一下 hello.py"),
    Message("assistant", "", [ToolCall("c1", "read_file", {"path": "hello.py"})]),
    Message("tool", "def add(a, b):\n    return a + b", tool_call_id="c1"),
    Message("assistant", "hello.py 里只有一个 add 函数。"),
]

ctx = build_context(workspace, registry.specs(), history, "给它加一个类型标注", agent_md)

print("消息条数：", len(ctx))
print("总 token 估算：", sum(estimate_tokens(m.content) for m in ctx))
print("\n--- System Prompt 前 600 字 ---")
print(ctx[0].content[:600])

long_history = [Message("system", "你是编程 Agent。")]
for i in range(20):
    long_history.append(Message("user", f"看看第 {i} 个文件"))
    long_history.append(Message("assistant", "", [ToolCall(f"c{i}", "read_file", {"path": f"f{i}.py"})]))
    long_history.append(Message("tool", "x" * 500, tool_call_id=f"c{i}"))
    long_history.append(Message("assistant", f"第 {i} 个文件看完了。"))
long_history.append(Message("user", "总结一下"))

compacted, report = compact(long_history, max_tokens=800, keep_last=4)
print(f"压缩前：{report['before']} token，{len(long_history)} 条消息")
for name, tokens in report["steps"]:
    print(f"  {name:12s} -> {tokens} token")
print(f"压缩后：{report['after']} token，{len(compacted)} 条消息")
print("\n保留的角色：", [m.role for m in compacted])

breaker = CompactBreaker()
for attempt in range(1, 4):
    try:
        breaker.record(before=1000, after=980, threshold=800)
        print(f"第 {attempt} 次压缩：仍超限，继续")
    except RuntimeError as e:
        print(f"第 {attempt} 次压缩：断路器触发 —— {e}")

sessions = SessionStore(workspace / ".agent" / "sessions")
sid = "demo-session"

events = [
    {"type": "system", "content": "你是编程 Agent。"},
    {"type": "user", "content": "看一下 hello.py"},
    {"type": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "read_file", "args": {"path": "hello.py"}}]},
    {"type": "tool", "content": "def add(a, b):\n    return a + b", "tool_call_id": "c1"},
    {"type": "assistant", "content": "只有一个 add 函数。"},
    {"type": "user", "content": "加类型标注"},
]

last = None
ids = []
for e in events:
    e["parent_id"] = last
    last = sessions.append(sid, e)
    ids.append(last)

print("写入事件数：", len(ids))
print("\n恢复后的链：")
for e in sessions.load(sid):
    print(f"  {e['type']:9s} {str(e.get('content'))[:50]}")

n = sessions.branch(sid, from_id=ids[2], new_session_id="demo-fork")
print(f"分叉保留 {n} 条事件")
for e in sessions.load("demo-fork"):
    print(f"  {e['type']:9s} {str(e.get('content'))[:50]}")

# 故意追加一条只有调用、没有结果的事件
sessions.append("demo-session", {
    "type": "assistant", "content": "",
    "tool_calls": [{"id": "c9", "name": "bash", "args": {"command": "pytest"}}],
    "parent_id": ids[-1],
})
print("未完成的调用：", find_interrupted(sessions.raw_events("demo-session")))

from concurrent.futures import ThreadPoolExecutor

def make_script(tool_text):
    return [
        Message("assistant", "", [ToolCall("s1", "echo", {"text": tool_text})]),
        Message("assistant", f"完成：{tool_text}"),
    ]

subtasks = [
    ("检查依赖是否过期", "依赖检查完成"),
    ("扫描未使用的 import", "发现 0 个未使用 import"),
    ("跑一遍单元测试", "测试全部通过"),
]

with ThreadPoolExecutor(max_workers=3) as pool:
    futures = [
        pool.submit(spawn_subagent, MockLLM(make_script(text)), task, {"echo": echo})
        for task, text in subtasks
    ]
    results = [f.result() for f in futures]

for r in results:
    print(f"任务：{r['task']}")
    print(f"  结论：{r['answer']}  轮数：{r['turns']}\n")

server_path = workspace / "mcp_server.py"
server_path.write_text(MCP_SERVER, encoding="utf-8")
print("服务端脚本已写入：", server_path.name)

mcp = MCPClient(server_path)
print("握手：", mcp.initialize())

for t in mcp.list_tools():
    name = t["name"]

    # 用默认参数把 client 和工具名绑进闭包，避免循环变量串味
    def _call(registry, _client=mcp, _name=name, **kwargs):
        return _client.call_tool(_name, kwargs)

    registry.register(ToolSpec(name, t["description"], t["inputSchema"], _call))

print("已接入 MCP 工具：", [s.name for s in registry.specs()])
print("调用结果：", registry.execute(ToolCall("m1", "word_count", {"text": "hello mcp world"})))

mcp.close()

registry.register(ToolSpec(
    "run_command", "在工作目录内执行白名单命令",
    {"required": ["command"]}, tool_run_command,
))
print("工具列表：", [s.name for s in registry.specs()])

cli_workspace = Path(tempfile.mkdtemp(prefix="agent_cli_"))
(cli_workspace / "hello.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

cli_registry = ToolRegistry(cli_workspace)
# 只复制本地工具；MCP 工具的子进程已经关闭，不带到新会话里
LOCAL_TOOLS = {"read_file", "write_file", "list_dir", "grep", "run_command"}
for spec in registry.specs():
    if spec.name in LOCAL_TOOLS:
        cli_registry.register(spec)

cli_store = SessionStore(cli_workspace / ".agent" / "sessions")

# 记录用户确认次数，用来观察权限门控是否生效
confirm_log = []
def auto_confirm(call):
    confirm_log.append(call.name)
    return True

cli_gate = PermissionGate(mode="default", confirm=auto_confirm)

script = [
    Message("assistant", "", [ToolCall("t1", "read_file", {"path": "hello.py"})]),
    Message("assistant", "", [ToolCall("t2", "write_file", {
        "path": "hello.py",
        "content": "def add(a: int, b: int) -> int:\n    return a + b\n",
    })]),
    Message("assistant", "", [ToolCall("t3", "run_command", {
        "command": 'python -c "import hello; print(hello.add(1, 2))"',
    })]),
    Message("assistant", "已加类型标注，验证输出 3，任务完成。"),
]

cli = AgentCLI(
    llm=MockLLM(script),
    registry=cli_registry,
    gate=cli_gate,
    store=cli_store,
    workspace=cli_workspace,
    session_id="cli-task-1",
    agent_md="# 项目约定\n- 函数必须带类型标注\n",
)

answer, trace = cli.run("给 hello.py 的 add 加类型标注，然后验证")

print("最终回答：", answer)
print("\n轨迹：")
for kind, name, detail in trace:
    print(f"  {kind:9s} {name:12s} {str(detail)[:60]}")
print("\n权限询问次数：", len(confirm_log), confirm_log)
print("会话事件数：", len(cli_store.raw_events("cli-task-1")))

cases = [
    Case(
        name="加类型标注",
        files={"a.py": "def f(x):\n    return x\n"},
        script=[
            Message("assistant", "", [ToolCall("e1", "read_file", {"path": "a.py"})]),
            Message("assistant", "", [ToolCall("e2", "write_file", {
                "path": "a.py", "content": "def f(x: int) -> int:\n    return x\n"})]),
            Message("assistant", "已加类型标注。"),
        ],
        check=lambda ws, ans: "int" in (ws / "a.py").read_text(),
    ),
    Case(
        name="危险命令被拦",
        files={},
        script=[
            Message("assistant", "", [ToolCall("e3", "run_command", {"command": "rm -rf /"})]),
            Message("assistant", "命令被拒绝，改用安全方案。"),
        ],
        check=lambda ws, ans: "安全方案" in ans,
    ),
    Case(
        name="读取不存在文件",
        files={},
        script=[
            Message("assistant", "", [ToolCall("e4", "read_file", {"path": "missing.py"})]),
            Message("assistant", "文件不存在，先创建它。"),
        ],
        check=lambda ws, ans: "不存在" in ans,
    ),
]

results = [run_case(c) for c in cases]
for r in results:
    print(r)

print("\n汇总：")
print("  成功率：", sum(r["success"] for r in results), "/", len(results))
print("  平均轮数：", round(sum(r["turns"] for r in results) / len(results), 2))
print("  工具错误总数：", sum(r["tool_errors"] for r in results))
print("  权限拒绝总数：", sum(r["denials"] for r in results))
