"""Minimal FastAPI interface for ChatBI."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from chatbi.agent.factory import create_agent
from chatbi.config import API_KEY


app = FastAPI(title="ChatBI Ecommerce API", version="0.2.0")
_agent = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class QueryResponse(BaseModel):
    session_id: str
    answer: str
    sql_queries: list[str]
    tool_calls: list[dict[str, Any]]


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid API key")


async def _get_agent():
    global _agent
    if _agent is None:
        _agent, _ = await create_agent()
    return _agent


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/query",
    response_model=QueryResponse,
    dependencies=[Depends(require_api_key)],
)
async def query(request: QueryRequest) -> QueryResponse:
    agent = await _get_agent()
    session_id = request.session_id or str(uuid.uuid4())
    try:
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": request.question}]},
            config={
                "configurable": {"thread_id": session_id},
                "recursion_limit": 40,
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    answer = ""
    sql_queries: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for message in result["messages"]:
        calls = getattr(message, "tool_calls", None) or []
        for call in calls:
            tool_calls.append({"name": call["name"], "args": call["args"]})
            if call["name"] == "run_sql" and "sql" in call["args"]:
                sql_queries.append(call["args"]["sql"])
        if message.__class__.__name__ == "AIMessage" and message.content and not calls:
            answer = str(message.content)

    return QueryResponse(
        session_id=session_id,
        answer=answer,
        sql_queries=sql_queries,
        tool_calls=tool_calls,
    )
