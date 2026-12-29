from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.models.enums import (
    AspectRatio,
    AssetKind,
    CharacterStatus,
    DialogueType,
    ErrorCode,
    JobState,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)

ENUM_SCHEMAS = {
    "ErrorCode": ErrorCode,
    "AspectRatio": AspectRatio,
    "AssetKind": AssetKind,
    "CharacterStatus": CharacterStatus,
    "DialogueType": DialogueType,
    "JobState": JobState,
    "ReferenceModality": ReferenceModality,
    "ReferenceRole": ReferenceRole,
    "ReferenceTargetType": ReferenceTargetType,
}


def install_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema

        schema = get_openapi(
            title="短剧生产线 API",
            version="0.1.0",
            description="短剧创作生产线统一 API；成功与错误响应均包含 requestId。",
            routes=app.routes,
        )
        components = schema.setdefault("components", {}).setdefault("schemas", {})

        # 即使 M0 尚未暴露全部实体接口，也把后续契约使用的稳定枚举写入类型文件。
        for name, enum_type in ENUM_SCHEMAS.items():
            components[name] = {
                "type": "string",
                "enum": [item.value for item in enum_type],
            }

        components["ErrorBody"] = {
            "type": "object",
            "required": ["code", "details"],
            "properties": {
                "code": {"$ref": "#/components/schemas/ErrorCode"},
                "details": {"type": "object", "additionalProperties": True},
                "current": {
                    "type": "object",
                    "nullable": True,
                    "additionalProperties": True,
                },
            },
        }
        components["ErrorResponse"] = {
            "type": "object",
            "required": ["data", "message", "requestId"],
            "properties": {
                "data": {"$ref": "#/components/schemas/ErrorBody"},
                "message": {"type": "string"},
                "requestId": {"type": "string"},
            },
        }

        # FastAPI 默认的 422 结构不是项目统一错误契约，这里替换为 ErrorResponse。
        for path_item in schema.get("paths", {}).values():
            for method, operation in path_item.items():
                if method not in {"get", "post", "patch", "put", "delete"}:
                    continue
                responses = operation.get("responses", {})
                validation_response = responses.get("422")
                if validation_response:
                    validation_response["content"] = {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                        }
                    }

        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
