# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from messages import Message
from context import build_context
from tools import budget_result

class AgentCLI:
    """一个可运行的命令行 Agent。

    职责边界：
      - 维护对话历史
      - 驱动模型与工具
      - 把权限决策和会话记录串进循环
    不负责：模型协议细节、工具具体实现、存储格式。
    """

    def __init__(self, llm, registry, gate, store, workspace, session_id, agent_md=""):
        self.llm = llm
        self.registry = registry
        self.gate = gate
        self.store = store
        self.workspace = workspace
        self.session_id = session_id
        self.agent_md = agent_md

        self.history = []
        self.parent = None
        # system 只构建一次，环境信息在长会话里可以按需刷新
        self.system = build_context(workspace, registry.specs(), [], "", agent_md)[0]

    def _record(self, msg):
        """把一条消息写成会话事件，parent 串成链。"""
        event = {
            "type": msg.role,
            "content": msg.content,
            "parent_id": self.parent,
        }
        if msg.tool_calls:
            event["tool_calls"] = [
                {"id": c.id, "name": c.name, "args": c.args} for c in msg.tool_calls
            ]
        if msg.tool_call_id:
            event["tool_call_id"] = msg.tool_call_id
        self.parent = self.store.append(self.session_id, event)

    def run(self, user_input, max_turns=6):
        """处理一次用户输入，返回 (最终文本, 轨迹)。"""
        user_msg = Message("user", user_input)
        self.history.append(user_msg)
        self._record(user_msg)

        messages = [self.system] + self.history
        trace = []

        for turn in range(1, max_turns + 1):
            msg = self.llm.complete(messages)
            messages.append(msg)
            self.history.append(msg)
            self._record(msg)
            trace.append(("assistant", msg.content, [c.name for c in msg.tool_calls]))

            if not msg.tool_calls:
                return msg.content, trace

            for call in msg.tool_calls:
                # 1. 先过权限
                decision = self.gate.check(call)
                if decision.action == "deny":
                    result = f"拒绝执行：{decision.reason}"
                else:
                    # 2. 执行工具，再做结果预算
                    raw = self.registry.execute(call)
                    result = budget_result(self.registry, call.id, raw)

                tool_msg = Message("tool", result, tool_call_id=call.id)
                messages.append(tool_msg)
                self.history.append(tool_msg)
                self._record(tool_msg)
                trace.append(("tool", call.name, result[:60]))

        return "达到最大轮数，任务未完成", trace
