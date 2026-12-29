from typing import Any, Generic, TypeVar

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.api.context import get_request_id
from app.models.enums import ErrorCode

T = TypeVar("T")


class APIModel(BaseModel):
    """所有出入参使用 camelCase，Python 内部保持 snake_case。"""

    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        extra="forbid",
        from_attributes=True,
    )


class RevisionPayload(APIModel):
    """写操作的 CAS 入参，兼容 PRD 中的 inputRevision 命名。"""

    revision: int = Field(
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )


class ApiResponse(BaseModel, Generic[T]):
    data: T | None
    message: str
    request_id: str

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    @model_validator(mode="before")
    @classmethod
    def fill_request_id(cls, value: Any) -> Any:
        # 字段在 OpenAPI 中保持必填；路由未显式传值时从请求上下文补齐。
        if isinstance(value, dict):
            payload = dict(value)
            if "requestId" not in payload and "request_id" not in payload:
                payload["requestId"] = get_request_id()
            return payload
        return value


class ErrorBody(BaseModel):
    code: ErrorCode
    details: dict[str, Any] = Field(default_factory=dict)
    current: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    data: ErrorBody
    message: str
    request_id: str = Field(default_factory=get_request_id)

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"data": data, "message": message, "requestId": get_request_id()}
