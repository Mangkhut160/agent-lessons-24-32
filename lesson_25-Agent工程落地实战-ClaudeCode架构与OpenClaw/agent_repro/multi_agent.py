# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from loop import run_loop

def spawn_subagent(llm, task, tools, max_turns=4):
    """跑一个独立子任务。

    llm:       子 Agent 自己的模型客户端
    task:      子任务描述
    tools:     子 Agent 可以用的工具（通常是主 Agent 的子集）
    max_turns: 子 Agent 自己的轮数上限
    """
    answer, history, trace = run_loop(llm, task, tools, max_turns=max_turns)
    return {
        "task": task,
        "answer": answer,
        "turns": len(trace),
        "messages": len(history),
    }
