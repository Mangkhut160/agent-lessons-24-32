# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from messages import Message, ToolCall

class MockLLM:
    """按预设脚本返回的假模型。

    script 里每一条都是一个 assistant Message。
    脚本用完后返回一句「任务结束」，模拟模型认为没有下一步了。
    """

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        if not self.script:
            return Message("assistant", "任务结束")
        return self.script.pop(0)


def echo(text: str) -> str:
    """最简单的工具：原样返回，用来验证链路。"""
    return f"echo: {text}"


def run_loop(llm, user_input, tools, max_turns=5):
    """驱动「模型 → 工具 → 模型」的核心循环。

    参数：
      llm:        任何实现了 complete(messages) 的对象
      user_input: 用户这一轮输入
      tools:      工具名到函数的映射
      max_turns:  最大轮数，防止模型无限调用

    返回：
      (最终文本, 完整消息历史, 执行轨迹)
    """
    messages = [Message("user", user_input)]
    trace = []

    for turn in range(1, max_turns + 1):
        # 1. 把完整历史发给模型
        msg = llm.complete(messages)
        messages.append(msg)
        trace.append(("assistant", msg.content, [c.name for c in msg.tool_calls]))

        # 2. 没有工具调用，说明模型认为任务结束
        if not msg.tool_calls:
            return msg.content, messages, trace

        # 3. 逐个执行工具，把结果回注
        for call in msg.tool_calls:
            fn = tools.get(call.name)
            if fn is None:
                result = f"错误：未知工具 {call.name}"
            else:
                try:
                    result = fn(**call.args)
                except Exception as e:
                    # 工具报错不抛出，转成结果让模型自己修
                    result = f"错误：{type(e).__name__}: {e}"

            messages.append(Message("tool", str(result), tool_call_id=call.id))
            trace.append(("tool", call.name, str(result)[:60]))

    return "达到最大轮数，任务未完成", messages, trace
