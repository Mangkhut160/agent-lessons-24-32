"""FastAPI boundary for LedgerLens."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.agent.multi_doc import MultiDocAgent
from ledgerlens.api.ui import INDEX_HTML
from ledgerlens.config import get_settings
from ledgerlens.index.store import DocumentStore
from ledgerlens.models import AskResult, MultiDocResult

app = FastAPI(title="LedgerLens", version="0.3.0")
settings = get_settings()
store = DocumentStore(settings.index_dir)

# 前端构建产物；没有构建时回退到内置的单页占位界面。
FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    doc_id: str = "catl_2023"
    max_steps: int = Field(8, ge=1, le=20)


class MultiAskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    max_steps: int = Field(8, ge=1, le=20)


@app.get("/", response_class=HTMLResponse)
def index() -> Response:
    if (FRONTEND_DIST / "index.html").exists():
        return FileResponse(FRONTEND_DIST / "index.html")
    return HTMLResponse(INDEX_HTML)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "documents": len(store.list_documents())}


@app.get("/documents")
def documents() -> list[dict]:
    return store.list_documents()


@app.post("/ask", response_model=AskResult)
def ask(request: AskRequest) -> AskResult:
    try:
        agent = LedgerLensAgent(store, request.doc_id, max_steps=request.max_steps)
        return agent.ask(request.question, max_steps=request.max_steps)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc


@app.post("/ask-multi", response_model=MultiDocResult)
def ask_multi(request: MultiAskRequest) -> MultiDocResult:
    try:
        agent = MultiDocAgent(store, max_steps=request.max_steps)
        return agent.ask(request.question)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc
