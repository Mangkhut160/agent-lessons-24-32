"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .. import __version__
from ..config.settings import get_settings
from ..services.graphrag import get_graphrag_service
from .routes import router

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    graphrag_service = get_graphrag_service()
    graphrag_service.connect()
    try:
        yield
    finally:
        graphrag_service.close()


settings = get_settings()

app = FastAPI(
    title="临床多智能体教学实验",
    description=(
        "第五期 L29 项目实验。用 LangGraph 串联接诊、诊断、处置、编码和审计节点，"
        "重点观察共享状态、条件边、失败回退和可审计输出。仅用于工程教学，不构成诊疗建议。"
    ),
    version=__version__,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", uuid4().hex)
    logger.exception("api.unhandled_error", request_id=request_id, error=str(exc))
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Unexpected service error",
                "request_id": request_id,
            }
        },
    )


app.include_router(router, prefix="/api/v1")


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "l29-clinical-agent-lab",
        "version": __version__,
        "llm_configured": bool(settings.openai_api_key),
    }


@app.get("/health/live")
def liveness_check():
    return {"status": "alive"}


@app.get("/health/ready")
def readiness_check():
    if not settings.openai_api_key:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "reason": "missing_openai_api_key",
                "graph_backend": get_graphrag_service().backend_name,
            },
        )
    return {
        "status": "ready",
        "graph_backend": get_graphrag_service().backend_name,
    }
