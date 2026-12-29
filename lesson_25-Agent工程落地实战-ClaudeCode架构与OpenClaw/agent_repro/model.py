# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from messages import Message, ToolCall

import json
import os
import urllib.request


class OpenAICompatClient:
    """OpenAI 兼容协议的模型适配器。

    base_url: 例如 https://api.deepseek.com/v1
    api_key:  对应平台的 Key
    model:    模型名，例如 deepseek-chat

    返回统一的 Message，工具调用统一成 ToolCall。
    """

    def __init__(self, base_url, api_key, model, timeout=60):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _to_wire(self, messages):
        """内部 Message → OpenAI 协议格式。"""
        out = []
        for m in messages:
            if m.role == "tool":
                # 工具结果必须带 tool_call_id，否则模型对不上
                out.append({
                    "role": "tool",
                    "tool_call_id": m.tool_call_id,
                    "content": m.content,
                })
            elif m.role == "assistant" and m.tool_calls:
                out.append({
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {
                                "name": c.name,
                                "arguments": json.dumps(c.args, ensure_ascii=False),
                            },
                        }
                        for c in m.tool_calls
                    ],
                })
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    def complete(self, messages):
        """发一次请求，返回统一 Message。"""
        payload = {
            "model": self.model,
            "messages": self._to_wire(messages),
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.load(resp)

        choice = data["choices"][0]["message"]
        calls = []
        for tc in choice.get("tool_calls") or []:
            calls.append(ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                args=json.loads(tc["function"]["arguments"] or "{}"),
            ))
        return Message("assistant", choice.get("content") or "", calls)
