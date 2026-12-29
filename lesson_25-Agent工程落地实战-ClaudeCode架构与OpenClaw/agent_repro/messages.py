# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    """模型发起的一次工具调用。

    id:   唯一标识。工具执行完回注结果时必须带上它，
          模型靠它把「结果」和「当时的调用」配对。
    name: 工具名，比如 read_file。
    args: 参数字典，比如 {"path": "utils.py"}。
    """
    id: str
    name: str
    args: dict


@dataclass
class Message:
    """对话里的一条消息。

    role:        user / assistant / tool / system
    content:     文本内容。assistant 消息可能为空，只有工具调用。
    tool_calls:  只有 assistant 消息会有，表示这一轮想调用哪些工具。
    tool_call_id: 只有 tool 消息需要，对应 ToolCall.id。
    """
    role: str
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
