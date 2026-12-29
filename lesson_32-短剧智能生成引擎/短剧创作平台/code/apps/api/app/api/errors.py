import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.context import get_request_id
from app.domain.errors import DomainError
from app.models.enums import ErrorCode

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or get_request_id()


def _error_payload(
    request: Request,
    code: ErrorCode,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    current: Any = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {"code": code.value, "details": details or {}}
    if current is not None:
        data["current"] = current
    return {
        "data": data,
        "message": message,
        "requestId": _request_id(request),
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                request,
                exc.code,
                exc.message,
                details=exc.details,
                current=exc.current,
            ),
            headers={"X-Error-Code": exc.code.value},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = []
        for error in exc.errors():
            # ctx 中可能包含 ValueError 等不可直接 JSON 序列化的对象，只保留稳定字段。
            errors.append(
                {
                    "type": error.get("type"),
                    "loc": list(error.get("loc", [])),
                    "msg": error.get("msg"),
                    "input": error.get("input"),
                }
            )
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                request,
                ErrorCode.VALIDATION_ERROR,
                "请求字段校验失败",
                details={"errors": errors},
            ),
            headers={"X-Error-Code": ErrorCode.VALIDATION_ERROR.value},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.VALIDATION_ERROR
        message = str(exc.detail) if exc.detail else "请求失败"
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, code, message),
            headers={"X-Error-Code": code.value},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理的服务端异常 requestId=%s", _request_id(request), exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_error_payload(
                request,
                ErrorCode.INTERNAL_ERROR,
                "服务端内部错误",
            ),
            headers={"X-Error-Code": ErrorCode.INTERNAL_ERROR.value},
        )
