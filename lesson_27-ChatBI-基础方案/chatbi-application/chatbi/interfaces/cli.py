"""
ChatBI CLI 客户端
支持多轮对话、SQL 自纠错、MCP 工具调用
"""

import asyncio
import uuid

from colorama import Fore, Style, init as colorama_init

from chatbi.agent.factory import create_agent

colorama_init()


async def chat(agent, question: str, thread_id: str):
    """执行一轮对话，流式输出结果"""
    config = {"configurable": {"thread_id": thread_id}}

    print(f"\n{Fore.CYAN}🧑 用户: {question}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}{'─' * 60}{Style.RESET_ALL}")

    async for chunk in agent.astream(
        {"messages": [{"role": "user", "content": question}]},
        stream_mode="updates",
        config=config,
    ):
        if "agent" in chunk:
            msg = chunk["agent"]["messages"][0]
            tool_calls = msg.tool_calls
            if tool_calls:
                for tool in tool_calls:
                    args_preview = str(tool['args'])
                    if len(args_preview) > 100:
                        args_preview = args_preview[:100] + "..."
                    print(
                        f"{Fore.YELLOW}🔧 调用工具: {tool['name']}{Style.RESET_ALL}"
                    )
                    print(f"{Fore.YELLOW}   参数: {args_preview}{Style.RESET_ALL}")
            else:
                content = msg.content
                if content:
                    print(f"{Fore.GREEN}🤖 助手: {content}{Style.RESET_ALL}")

        elif "tools" in chunk:
            msg = chunk["tools"]["messages"][0]
            content = msg.content
            # 截断过长的工具返回
            if len(content) > 500:
                content = content[:500] + f"\n... (共 {len(content)} 字符)"
            print(f"{Fore.BLUE}📋 {msg.name}: {content}{Style.RESET_ALL}")

    print(f"{Fore.WHITE}{'─' * 60}{Style.RESET_ALL}")


async def main():
    print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
    print(f"{Fore.CYAN}  ChatBI 电商数据分析助手 (CLI){Style.RESET_ALL}")
    print(f"{Fore.CYAN}  输入问题开始对话，输入 'q' 退出{Style.RESET_ALL}")
    print(f"{Fore.CYAN}  输入 'new' 开始新对话{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")

    agent, tools = await create_agent()

    print(f"\n✅ 已加载 {len(tools)} 个 Agent 可用工具:")
    for tool in tools:
        print(f"   - {tool.name}: {tool.description[:60]}...")

    thread_id = str(uuid.uuid4())

    while True:
        try:
            question = input(f"\n{Fore.CYAN}🧑 请输入: {Style.RESET_ALL}").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        if not question:
            continue
        if question.lower() == 'q':
            print("再见！")
            break
        if question.lower() == 'new':
            thread_id = str(uuid.uuid4())
            print(f"{Fore.CYAN}🔄 已开始新对话{Style.RESET_ALL}")
            continue

        await chat(agent, question, thread_id)


def run():
    asyncio.run(main())


if __name__ == '__main__':
    run()
