"""OpenAPI：POST /query，返回 data + sql + warnings + trace_id。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from chatbi.config import API_KEY, DB_CONFIG
from chatbi.pipeline import get_engine
from chatbi.scripts.seed_sqlite import seed_sqlite


@asynccontextmanager
async def lifespan(app: FastAPI):
    if DB_CONFIG.get("dialect") == "sqlite":
        path = Path(DB_CONFIG["sqlite_path"])
        if not path.exists():
            seed_sqlite(str(path))
    yield


app = FastAPI(
    title="ChatBI 企业级智能问数 API",
    version="1.2.0",
    description="人话 → 只读 SQL → 结果可追溯。双 Agent + 检索压缩血缘 + 沙盒。",
    lifespan=lifespan,
)


class QueryRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="业务自然语言问题",
    )
    session_id: str | None = Field(None, description="同一段对话的会话 ID")
    enable_chart: bool = Field(False, description="是否尝试出图（不参与正确性判定）")


class QueryResponse(BaseModel):
    data: list
    sql: str | None
    warnings: list[str]
    trace_id: str
    session_id: str
    trace: dict
    chart: dict | None = None
    success: bool
    error: str = ""


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid API key")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post(
    "/query",
    response_model=QueryResponse,
    dependencies=[Depends(require_api_key)],
)
def query(req: QueryRequest) -> QueryResponse:
    engine = get_engine()
    result = engine.query(req.question, session_id=req.session_id)
    payload = result.as_dict()
    payload["chart"] = _chart_hint(payload["data"]) if req.enable_chart else None
    return QueryResponse(**payload)


def _chart_hint(rows: list[dict]) -> dict | None:
    if len(rows) < 2:
        return None
    keys = list(rows[0])
    numeric = [
        key
        for key in keys
        if isinstance(rows[0].get(key), (int, float))
        and not isinstance(rows[0].get(key), bool)
    ]
    text = [key for key in keys if key not in numeric]
    if not numeric:
        return None
    chart = {"type": "bar", "y": numeric[0]}
    if text:
        chart["x"] = text[0]
    return chart


def main():
    import uvicorn
    from chatbi.config import API_HOST, API_PORT

    uvicorn.run("chatbi.interfaces.api:app", host=API_HOST, port=API_PORT, reload=False)


if __name__ == "__main__":
    main()
