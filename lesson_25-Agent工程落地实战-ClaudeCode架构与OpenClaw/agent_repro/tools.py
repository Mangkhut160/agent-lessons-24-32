# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from dataclasses import dataclass
from typing import Any
from messages import ToolCall

import re
import tempfile
from pathlib import Path


@dataclass
class ToolSpec:
    """一个工具的全部信息。

    name:        模型看到的工具名
    description: 给模型看的用途说明，写得越清楚，选错工具越少
    schema:      参数结构，用于校验和生成提示
    func:        真正执行的 Python 函数
    """
    name: str
    description: str
    schema: dict
    func: Any


class ToolRegistry:
    """工具注册表：注册、列出、执行。

    workspace: 文件工具的沙箱根目录，所有路径都必须落在它下面。
    """

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec):
        self._tools[spec.name] = spec

    def specs(self):
        """返回所有工具描述，后面会拼进 System Prompt。"""
        return list(self._tools.values())

    def _safe_path(self, raw):
        """把用户给的相对路径解析到 workspace 内。

        任何试图跳出 workspace 的路径都会被拒绝。
        """
        p = (self.workspace / raw).resolve()
        if not str(p).startswith(str(self.workspace)):
            raise ValueError(f"路径越界：{raw}")
        return p

    def execute(self, call: ToolCall):
        """执行一次工具调用，返回字符串结果。"""
        spec = self._tools.get(call.name)
        if spec is None:
            return f"错误：未知工具 {call.name}"

        # 参数校验：Schema 里声明 required 的字段必须存在
        missing = [k for k in spec.schema.get("required", []) if k not in call.args]
        if missing:
            return f"错误：缺少参数 {missing}"

        try:
            result = spec.func(self, **call.args)
            return str(result)
        except Exception as e:
            return f"错误：{type(e).__name__}: {e}"

def tool_read_file(registry, path):
    p = registry._safe_path(path)
    if not p.exists():
        return f"错误：文件不存在 {path}"
    return p.read_text(encoding="utf-8", errors="replace")


def tool_write_file(registry, path, content):
    p = registry._safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"已写入 {path}，共 {len(content)} 字符"


def tool_list_dir(registry, path="."):
    p = registry._safe_path(path)
    if not p.is_dir():
        return f"错误：不是目录 {path}"
    lines = []
    for child in sorted(p.iterdir()):
        suffix = "/" if child.is_dir() else ""
        lines.append(child.name + suffix)
    return "\n".join(lines) or "（空目录）"


def tool_grep(registry, pattern, path="."):
    p = registry._safe_path(path)
    target = p if p.is_file() else list(p.rglob("*.py"))
    hits = []
    for f in target:
        if not f.is_file():
            continue
        try:
            for no, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if re.search(pattern, line):
                    hits.append(f"{f.relative_to(registry.workspace)}:{no}: {line.strip()}")
        except OSError:
            continue
    return "\n".join(hits[:200]) or "没有匹配"

MAX_RESULT_CHARS = 400


def budget_result(registry, call_id, result):
    """给工具结果加预算。

    短结果直接返回；长结果写盘，只回注预览。
    写盘文件名带 call_id，避免多次调用互相覆盖。
    """
    if len(result) <= MAX_RESULT_CHARS:
        return result

    spill = registry.workspace / ".agent_spill" / f"{call_id}.txt"
    spill.parent.mkdir(parents=True, exist_ok=True)
    spill.write_text(result, encoding="utf-8")

    preview = result[:MAX_RESULT_CHARS]
    return (
        f"{preview}\n...（结果共 {len(result)} 字符，已截断）\n"
        f"完整内容：{spill.relative_to(registry.workspace)}"
    )

import subprocess

ALLOWED_PREFIXES = ("python", "pytest", "git status")


def tool_run_command(registry, command):
    """在工作目录里执行一条命令。"""
    if not command.startswith(ALLOWED_PREFIXES):
        return f"错误：命令不在白名单内 {command}"

    result = subprocess.run(
        command,
        shell=True,
        cwd=registry.workspace,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return (
        f"exit={result.returncode}\n"
        f"stdout:\n{result.stdout[-2000:]}\n"
        f"stderr:\n{result.stderr[-2000:]}"
    )
