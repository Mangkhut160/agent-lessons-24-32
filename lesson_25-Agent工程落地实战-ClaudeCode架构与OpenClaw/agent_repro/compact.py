# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from messages import Message
from context import estimate_tokens

TOOL_TRUNCATE_CHARS = 200


def total_tokens(messages):
    return sum(estimate_tokens(m.content) for m in messages)


def compact(messages, max_tokens=1200, keep_last=4):
    """把 messages 压到 max_tokens 以内。

    返回 (新消息列表, 报告字典)。
    压缩顺序固定：先截断工具结果，再丢旧轮次，最后摘要。
    """
    report = {"before": total_tokens(messages), "steps": []}
    msgs = list(messages)

    if total_tokens(msgs) <= max_tokens:
        report["after"] = report["before"]
        return msgs, report

    # 第 1 级：截断旧工具结果，保留最近 keep_last 条不动
    for i, m in enumerate(msgs[:-keep_last]):
        if m.role == "tool" and len(m.content) > TOOL_TRUNCATE_CHARS:
            m.content = m.content[:TOOL_TRUNCATE_CHARS] + " ...[已截断]"
    report["steps"].append(("截断工具结果", total_tokens(msgs)))
    if total_tokens(msgs) <= max_tokens:
        report["after"] = total_tokens(msgs)
        return msgs, report

    # 第 2 级：保留 system 和最后一轮完整对话
    # 从倒数第二个 user 消息开始保留，保证 assistant 和它的 tool 结果不被拆散
    system = [m for m in msgs if m.role == "system"]
    user_idx = [i for i, m in enumerate(msgs) if m.role == "user"]
    start = user_idx[-2] if len(user_idx) >= 2 else 0
    msgs = system + msgs[start:]
    report["steps"].append(("丢弃旧轮次", total_tokens(msgs)))
    if total_tokens(msgs) <= max_tokens:
        report["after"] = total_tokens(msgs)
        return msgs, report

    # 第 3 级：把剩余历史压成一段摘要
    dropped = msgs[len(system):-2]
    summary = "之前做过：" + "；".join(
        m.content[:40] for m in dropped if m.content
    )[:300]
    msgs = system + [Message("system", "## 历史摘要\n" + summary)] + msgs[-2:]
    report["steps"].append(("生成摘要", total_tokens(msgs)))
    report["after"] = total_tokens(msgs)
    return msgs, report

class CompactBreaker:
    def __init__(self, max_failures=3):
        self.max_failures = max_failures
        self.failures = 0

    def record(self, before, after, threshold):
        """记录一次压缩结果。

        返回 True 表示还能继续压缩；False 表示该停下来了。
        """
        if after >= threshold and after >= before * 0.9:
            # 压完几乎没降，算一次失败
            self.failures += 1
        else:
            self.failures = 0

        if self.failures >= self.max_failures:
            raise RuntimeError(
                f"连续 {self.failures} 次压缩无效，请手动清理上下文或开新会话"
            )
        return True
