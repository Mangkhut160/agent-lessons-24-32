# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from messages import Message

def estimate_tokens(text):
    """粗估 token 数。

    英文大约 4 字符 1 token，中文大约 1.5 字符 1 token。
    这里取折中值 3，只用于演示预算判断，不追求精确。
    """
    return max(1, len(text) // 3)


def build_context(workspace, tools, history, user_input, agent_md=""):
    """组装一轮请求的完整 messages。

    workspace: 工作目录，用于生成环境信息
    tools:     ToolSpec 列表，用于生成工具说明
    history:   之前的消息
    user_input: 当前用户输入
    agent_md:  项目约定文件的内容
    """
    identity = (
        "你是一个在终端里工作的编程 Agent。"
        "你可以读写文件、搜索代码、运行命令。"
        "每次只做一步，看到工具结果后再决定下一步。"
    )

    tool_text = "\n".join(
        f"- {s.name}: {s.description} 参数 {list(s.schema.get('required', []))}"
        for s in tools
    )

    env = (
        f"工作目录：{workspace}\n"
        f"平台：{__import__('platform').system()}\n"
        f"Python：{__import__('sys').version.split()[0]}"
    )

    system = "\n\n".join([
        "## 身份\n" + identity,
        "## 可用工具\n" + tool_text,
        "## 项目约定\n" + (agent_md or "（无）"),
        "## 环境\n" + env,
    ])

    return [Message("system", system)] + list(history) + [Message("user", user_input)]
