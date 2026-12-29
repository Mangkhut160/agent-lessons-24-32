"""LLM 客户端：Planner / Coder 分角色。mock 模式保证离线可跑。"""

from __future__ import annotations

from chatbi.config import PLANNER_LLM, CODER_LLM, LLM_MODE


class LLMClient:
    def __init__(self, role: str = "coder"):
        cfg = PLANNER_LLM if role == "planner" else CODER_LLM
        self.role = role
        self.cfg = cfg
        mode = LLM_MODE
        has_key = bool(cfg.get("api_key")) and not str(cfg.get("api_key")).startswith("sk-your")
        if mode == "mock":
            self.mode = "mock"
        elif mode == "live":
            self.mode = "live"
        else:
            self.mode = "live" if has_key else "mock"

    def chat(self, system: str, user: str) -> str:
        if self.mode == "mock":
            raise NotImplementedError("mock 模式由 Fallback/启发式 Coder 承接，不调 LLM")
        from openai import OpenAI

        client = OpenAI(api_key=self.cfg["api_key"], base_url=self.cfg["base_url"])
        resp = client.chat.completions.create(
            model=self.cfg["model"],
            temperature=self.cfg.get("temperature", 0),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return (resp.choices[0].message.content or "").strip()
