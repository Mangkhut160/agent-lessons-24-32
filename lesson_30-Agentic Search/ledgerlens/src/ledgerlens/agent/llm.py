"""Model clients and the two LLM roles used by the graph."""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_openai import ChatOpenAI

from ledgerlens.config import get_settings
from ledgerlens.models import FinalAnswer, PlanAction
from ledgerlens.tools.navigation import TOOL_CATALOG

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def build_chat_llm(*, temperature: float = 0.0) -> ChatOpenAI:
    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required to run the agent.")
    kwargs: dict[str, Any] = {
        "model": settings.openai_model,
        "api_key": settings.openai_api_key,
        "temperature": temperature,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return ChatOpenAI(**kwargs)


def _observation_text(observations: list[dict]) -> str:
    if not observations:
        return "（还没有观察结果）"
    lines = []
    for item in observations[-6:]:
        lines.append(
            f"第{item['step']}步 {item['action']} {item.get('args', {})}\n"
            f"{item['summary'][:1400]}"
        )
    return "\n\n".join(lines)


def _json_fallback(llm: ChatOpenAI, prompt: str, model_type: type) -> Any:
    instruction = prompt + (
        "\n只输出一个 JSON 对象，不要 markdown 代码块。"
        f"\nJSON 字段参考：{json.dumps(model_type.model_json_schema(), ensure_ascii=False)}"
    )
    response = llm.invoke(instruction)
    content = response.content if hasattr(response, "content") else str(response)
    match = _JSON_BLOCK.search(str(content))
    if not match:
        raise ValueError("model did not return JSON")
    return model_type.model_validate(json.loads(match.group(0)))


class LLMPlanner:
    """Ask the model for one navigation action at a time."""

    def __init__(self, llm: ChatOpenAI) -> None:
        self.llm = llm
        self.structured = llm.with_structured_output(PlanAction, method="function_calling")

    def __call__(self, question: str, observations: list[dict], meta: dict) -> PlanAction:
        prompt = f"""你是 LedgerLens 的文档导航规划器。你的任务不是凭记忆回答，而是决定下一步去文档里做什么。

文档：{meta['title']}，共 {meta['pages']} 页，目录节点 {meta['toc_nodes']} 个，表格 {meta['tables']} 张。
用户问题：{question}

{TOOL_CATALOG}

已经看到的证据：
{_observation_text(observations)}

规则：
- 第一步优先 list_sections 或 search_pages，先定位再读；财务数字优先 find_tables。
- 一次只做一个动作；不要重复已经读过的完全相同内容。
- 如果证据已经足够回答，选择 answer；如果不够，继续定位。
- 不要编造页码；args 必须符合工具签名，例如 search_pages 必须有 query，read_section 必须有 section_id，read_table 必须有 table_id 或 page。
"""
        try:
            return self.structured.invoke(prompt)
        except Exception:
            return _json_fallback(self.llm, prompt, PlanAction)


class LLMAnswerer:
    """Synthesise the final answer from the observations, with citations."""

    def __init__(self, llm: ChatOpenAI) -> None:
        self.llm = llm
        self.structured = llm.with_structured_output(FinalAnswer, method="function_calling")

    def __call__(self, question: str, observations: list[dict], meta: dict) -> FinalAnswer:
        prompt = f"""你是 LedgerLens 的财报分析助手。只根据下面这些文档观察结果回答，不要使用外部知识。

文档：{meta['title']}，共 {meta['pages']} 页。
问题：{question}

观察结果：
{_observation_text(observations)}

要求：
- 每个关键结论都要给出来自文档的页码引用；引用 quote 尽量摘录原文。
- 如果证据不足以回答，sufficient=false，并在 missing 里写清楚缺什么。
- 不要把“没有找到”写成猜测。
"""
        try:
            return self.structured.invoke(prompt)
        except Exception:
            return _json_fallback(self.llm, prompt, FinalAnswer)
