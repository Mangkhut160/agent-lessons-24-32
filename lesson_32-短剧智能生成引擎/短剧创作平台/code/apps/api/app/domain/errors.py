from typing import Any

from app.models.enums import ErrorCode


ERROR_STATUS_CODES = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.REVISION_CONFLICT: 409,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.TIMELINE_GAP: 422,
    ErrorCode.REFERENCE_INVALID: 422,
    ErrorCode.INSUFFICIENT_POINTS: 402,
    ErrorCode.CONTENT_REJECTED: 422,
    ErrorCode.PROVIDER_ERROR: 502,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.INTERNAL_ERROR: 500,
}


class DomainError(Exception):
    """可预期业务异常；由 API 层统一转换为稳定错误响应。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        current: Any = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.current = current
        self.status_code = status_code or ERROR_STATUS_CODES[code]


def validation_error(message: str, **details: Any) -> DomainError:
    return DomainError(ErrorCode.VALIDATION_ERROR, message, details=details)


def not_found(resource: str, resource_id: str) -> DomainError:
    return DomainError(
        ErrorCode.NOT_FOUND,
        f"{resource}不存在或已删除",
        details={"resource": resource, "id": resource_id},
    )
