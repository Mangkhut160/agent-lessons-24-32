# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from dataclasses import dataclass
from typing import Any
from pathlib import Path
import tempfile
from messages import Message, ToolCall
from loop import MockLLM
from tools import (ToolRegistry, ToolSpec, tool_read_file, tool_write_file,
                   tool_list_dir, tool_grep, tool_run_command)
from permission import PermissionGate, PermissionRule
from session import SessionStore
from cli import AgentCLI

@dataclass
class Case:
    name: str
    files: dict
    script: list
    check: Any


def run_case(case):
    """跑一个用例，返回指标字典。"""
    ws = Path(tempfile.mkdtemp(prefix="eval_"))
    for name, content in case.files.items():
        (ws / name).write_text(content, encoding="utf-8")

    # 每个用例独立注册一套本地工具，不依赖外部全局 registry
    reg = ToolRegistry(ws)
    reg.register(ToolSpec("read_file", "读取工作目录内的文本文件", {"required": ["path"]}, tool_read_file))
    reg.register(ToolSpec("write_file", "写入工作目录内的文本文件", {"required": ["path", "content"]}, tool_write_file))
    reg.register(ToolSpec("list_dir", "列出目录内容", {"required": []}, tool_list_dir))
    reg.register(ToolSpec("grep", "在目录内按正则搜索", {"required": ["pattern"]}, tool_grep))
    reg.register(ToolSpec("run_command", "在工作目录内执行白名单命令", {"required": ["command"]}, tool_run_command))

    denials = []
    def confirm(call):
        return True

    gate = PermissionGate(mode="default", rules=[
        PermissionRule("run_command", "rm *", "deny"),
        PermissionRule("run_command", "sudo *", "deny"),
    ], confirm=confirm)

    cli = AgentCLI(
        llm=MockLLM(case.script),
        registry=reg,
        gate=gate,
        store=SessionStore(ws / ".agent"),
        workspace=ws,
        session_id=f"eval-{case.name}",
    )
    answer, trace = cli.run(case.name)

    tool_errors = sum(1 for k, _, d in trace if k == "tool" and str(d).startswith("错误"))
    denials = sum(1 for k, _, d in trace if k == "tool" and str(d).startswith("拒绝"))
    success = case.check(ws, answer)

    return {
        "name": case.name,
        "success": success,
        "turns": sum(1 for k, _, _ in trace if k == "assistant"),
        "tool_errors": tool_errors,
        "denials": denials,
    }
