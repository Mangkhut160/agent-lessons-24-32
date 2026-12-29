"""Agent 工厂模块 - 统一创建 LangGraph ReAct Agent"""

from langgraph.prebuilt import create_react_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import InMemorySaver
from langchain_openai.chat_models import ChatOpenAI
from langchain_core.messages import SystemMessage

from chatbi.config import (
    ALLOWED_MCP_TOOLS,
    MCP_SERVERS,
    LLM_CONFIG,
    FEW_SHOT_CONFIG,
)
from chatbi.agent.prompts import AGENT_SYSTEM_PROMPT, build_prompt_with_examples
from chatbi.fewshot.selector import build_few_shot_selector, format_few_shot_examples
from chatbi.fewshot.proper_nouns import create_proper_noun_tool


def _current_turn_has_tool_messages(messages: list) -> bool:
    """判断最新一条用户消息之后是否已经发生过工具调用。"""
    last_human_index = -1
    for index, message in enumerate(messages):
        if getattr(message, "type", "") == "human":
            last_human_index = index
    return any(
        getattr(message, "type", "") == "tool"
        for message in messages[last_human_index + 1:]
    )


async def create_agent():
    """创建带有 MCP 工具、动态 Few-shot 和专有名词检索的 ReAct Agent

    当 FEW_SHOT_CONFIG["enabled"] 为 True 时，会构建基于 Milvus 的
    语义相似度选择器，在每轮用户提问的首次模型调用中检索最相似的
    SQL 示例并注入系统提示词。

    当 PROPER_NOUN_CONFIG["enabled"] 为 True 时，会构建高维列专有名词
    向量索引，Agent 可通过 lookup_proper_noun 工具查找品牌名、地名等
    专有名词的准确写法，避免 WHERE 条件拼写错误。

    Returns:
        tuple: (agent, tools) - LangGraph agent 和已加载的工具列表
    """
    client = MultiServerMCPClient(MCP_SERVERS)
    tools = [
        tool
        for tool in await client.get_tools()
        if tool.name in ALLOWED_MCP_TOOLS
    ]

    # 添加高维列专有名词检索工具（非 MCP，本地 LangChain Tool）
    proper_noun_tool = create_proper_noun_tool()
    if proper_noun_tool is not None:
        tools.append(proper_noun_tool)

    llm = ChatOpenAI(
        model=LLM_CONFIG["model"],
        openai_api_key=LLM_CONFIG["api_key"],
        base_url=LLM_CONFIG["base_url"],
        temperature=LLM_CONFIG["temperature"],
    )

    checkpointer = InMemorySaver()

    # 构建动态 Few-shot 选择器
    few_shot_selector = None
    if FEW_SHOT_CONFIG.get("enabled", False):
        few_shot_selector = build_few_shot_selector()

    def state_modifier(state):
        """在每轮用户提问的首次模型调用中注入 Few-shot。

        当前用户消息之后一旦出现工具消息，本轮后续决策使用基础提示词，
        避免工具循环中反复注入示例和消耗 token。
        """
        messages = state["messages"]

        if few_shot_selector and not _current_turn_has_tool_messages(messages):
            # 提取用户最新的问题
            user_question = ""
            for msg in reversed(messages):
                if getattr(msg, "type", "") == "human":
                    user_question = msg.content
                    break

            if user_question:
                selected = few_shot_selector.select(
                    {"question": user_question}
                )
                few_shot_text = format_few_shot_examples(selected)
                system_prompt = build_prompt_with_examples(few_shot_text)
            else:
                system_prompt = AGENT_SYSTEM_PROMPT
        else:
            system_prompt = AGENT_SYSTEM_PROMPT

        return [SystemMessage(content=system_prompt)] + messages

    agent = create_react_agent(
        llm,
        tools,
        checkpointer=checkpointer,
        prompt=state_modifier,
    )

    return agent, tools
