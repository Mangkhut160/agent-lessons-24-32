from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.assets import router as assets_router
from app.api.characters import router as characters_router
from app.api.context import new_request_id, set_request_id
from app.api.costs import router as costs_router
from app.api.errors import register_exception_handlers
from app.api.generations import router as generations_router
from app.api.jobs import router as jobs_router
from app.api.openapi import install_openapi
from app.api.projects import router as projects_router
from app.api.references import router as references_router
from app.api.scenes import router as scenes_router
from app.api.scripts import router as scripts_router
from app.config import Settings, get_settings
from app.db import build_engine, build_session_factory
from app.jobs.runner import JobRunner
from app.providers import register_mock_executors
from app.schemas.common import ApiResponse, ok


def create_app(settings: Settings | None = None) -> FastAPI:
    """应用工厂让测试使用独立 SQLite 文件与独立任务运行器。"""

    runtime_settings = settings or get_settings()
    # 执行器只在应用工厂注册一次；live 模式会在真正执行时明确报未启用。
    register_mock_executors()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runtime_settings.ensure_storage_dir()
        runner = JobRunner(app.state.session_factory, runtime_settings)
        app.state.job_runner = runner
        await runner.start()
        try:
            yield
        finally:
            await runner.stop()

    app = FastAPI(
        title="短剧生产线 API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = runtime_settings
    app.state.engine = build_engine(runtime_settings.database_url)
    app.state.session_factory = build_session_factory(app.state.engine)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or new_request_id()
        request.state.request_id = request_id
        set_request_id(request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Error-Code"],
    )

    register_exception_handlers(app)
    app.include_router(projects_router)
    app.include_router(scenes_router)
    app.include_router(scripts_router)
    app.include_router(characters_router)
    app.include_router(references_router)
    app.include_router(assets_router)
    app.include_router(generations_router)
    app.include_router(jobs_router)
    app.include_router(costs_router)

    @app.get("/healthz", response_model=ApiResponse[dict[str, str]], tags=["system"])
    def healthz() -> dict[str, Any]:
        return ok({"status": "ok"})

    install_openapi(app)
    return app


app = create_app()
