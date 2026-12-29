from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.domain.errors import DomainError, not_found, validation_error
from app.models.base import SoftDeleteMixin, utcnow
from app.models.enums import ErrorCode
from app.models.base import Base

ModelT = TypeVar("ModelT", bound=Base)


def get_active(db: Session, model: type[ModelT], object_id: str, label: str) -> ModelT:
    obj = db.get(model, object_id)
    if obj is None or (isinstance(obj, SoftDeleteMixin) and obj.deleted_at is not None):
        raise not_found(label, object_id)
    return obj


def revision_conflict(current: dict[str, Any] | None) -> DomainError:
    return DomainError(
        ErrorCode.REVISION_CONFLICT,
        "资源已被其他人修改，请刷新后重试",
        current=current,
    )


def check_revision(obj: Any, expected: int, current: dict[str, Any]) -> None:
    if obj.revision != expected:
        raise revision_conflict(current)


def cas_update(
    db: Session,
    model: type[ModelT],
    obj: Any,
    expected_revision: int,
    values: dict[str, Any],
    current_serializer: Callable[[Any], dict[str, Any]],
) -> None:
    """以 WHERE revision=旧值 完成 CAS；影响行数为 0 时回读最新资源。"""

    if obj.revision != expected_revision:
        raise revision_conflict(current_serializer(obj))

    values = {**values, "revision": expected_revision + 1, "updated_at": utcnow()}
    conditions = [model.id == obj.id, model.revision == expected_revision]
    if hasattr(model, "deleted_at"):
        conditions.append(model.deleted_at.is_(None))
    result = db.execute(update(model).where(*conditions).values(**values))
    if result.rowcount != 1:
        db.rollback()
        latest = db.get(model, obj.id)
        current = current_serializer(latest) if latest is not None else None
        raise revision_conflict(current)
    db.expire(obj)


def require_delete_revision(
    body: Any,
    query_revision: int | None,
) -> int:
    revision = getattr(body, "revision", None)
    if revision is None:
        revision = query_revision
    if revision is None:
        raise validation_error("删除操作必须携带当前 revision")
    return revision


def apply_mock_fault(request: Request, payload: dict[str, Any]) -> None:
    # 仅在请求头存在时写入，确保缺省任务快照里不出现 mockFault 键。
    fault = request.headers.get("X-Mock-Fault")
    if fault:
        payload["mockFault"] = fault.strip()


def idempotency_key(request: Request) -> str:
    key = request.headers.get("Idempotency-Key", "").strip()
    if not key:
        raise validation_error("生成接口必须携带 Idempotency-Key 请求头")
    return key


def request_fingerprint(route: str, object_id: str | None, body: Any) -> dict[str, Any]:
    """幂等只比较客户端意图，不比较服务端生成的当前快照。"""

    if hasattr(body, "model_dump"):
        body_value = body.model_dump(mode="json", by_alias=True, exclude_unset=True)
    else:
        body_value = body
    return {"route": route, "objectId": object_id, "body": body_value}
