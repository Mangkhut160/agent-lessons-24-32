from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

from app.domain.errors import validation_error


@dataclass(frozen=True)
class FirstFramePlan:
    """一次删除或设为首帧后应落库的状态。"""

    first_frame_id: str | None
    previous_first_frame_id: str | None
    promoted_frame_id: str | None
    changed: bool


def _get(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _is_deleted(frame: Any) -> bool:
    return _get(frame, "deleted_at") is not None


def _frame_id(frame: Any) -> str:
    value = _get(frame, "id")
    if value is None:
        raise validation_error("关键帧缺少 id")
    return str(value)


def _is_first(frame: Any) -> bool:
    return bool(_get(frame, "is_first", False))


def _is_keyframe(frame: Any) -> bool:
    role = _get(frame, "role")
    role_value = getattr(role, "value", role)
    return role_value in {None, "keyframe"}


def _ordered_remaining(frames: Sequence[Any], excluded_id: str) -> list[Any]:
    remaining = [
        frame
        for frame in frames
        if _frame_id(frame) != excluded_id
        and not _is_deleted(frame)
        and _is_keyframe(frame)
    ]

    def sort_key(frame: Any) -> tuple:
        sort_order = _get(frame, "sort_order")
        created_at = _get(frame, "created_at")
        if not isinstance(created_at, datetime):
            created_at = datetime.min
        ref_no = _get(frame, "ref_no", 0)
        return (
            sort_order is None,
            sort_order if isinstance(sort_order, int) else 0,
            created_at,
            ref_no if isinstance(ref_no, int) else 0,
            _frame_id(frame),
        )

    return sorted(remaining, key=sort_key)


def ensure_single_first_frame(frames: Sequence[Any]) -> str | None:
    active = [frame for frame in frames if not _is_deleted(frame) and _is_keyframe(frame)]
    first_ids = [_frame_id(frame) for frame in active if _is_first(frame)]
    if len(first_ids) > 1:
        raise validation_error(
            "同一子分镜只能有一张首帧", firstFrameIds=first_ids
        )
    return first_ids[0] if first_ids else None


def plan_delete_first_frame(frames: Sequence[Any], deleted_id: str) -> FirstFramePlan:
    """删除首帧时按现有顺序顺延；删除普通参考帧不改变首帧。

    调用方需在同一事务内软删除目标帧，并把 promoted_frame_id 对应行设为首帧。
    """

    active = [frame for frame in frames if not _is_deleted(frame)]
    deleted = next((frame for frame in active if _frame_id(frame) == deleted_id), None)
    if deleted is None:
        raise validation_error("待删除关键帧不存在", referenceId=deleted_id)

    previous_first_id = ensure_single_first_frame(
        [frame for frame in active if _frame_id(frame) != deleted_id]
    )
    deleted_was_first = _is_first(deleted) or previous_first_id == deleted_id

    if not deleted_was_first:
        current_first = ensure_single_first_frame(active)
        return FirstFramePlan(
            first_frame_id=current_first,
            previous_first_frame_id=current_first,
            promoted_frame_id=None,
            changed=False,
        )

    remaining = _ordered_remaining(active, deleted_id)
    promoted_id = _frame_id(remaining[0]) if remaining else None
    return FirstFramePlan(
        first_frame_id=promoted_id,
        previous_first_frame_id=deleted_id,
        promoted_frame_id=promoted_id,
        changed=True,
    )


def plan_set_first_frame(frames: Sequence[Any], target_id: str) -> FirstFramePlan:
    """设置新首帧时同时清除旧首帧标记，由调用方在同一事务执行。"""

    active = [frame for frame in frames if not _is_deleted(frame) and _is_keyframe(frame)]
    target = next((frame for frame in active if _frame_id(frame) == target_id), None)
    if target is None:
        raise validation_error("目标关键帧不存在", referenceId=target_id)

    previous_first_id = ensure_single_first_frame(active)
    if previous_first_id == target_id and _is_first(target):
        return FirstFramePlan(
            first_frame_id=target_id,
            previous_first_frame_id=previous_first_id,
            promoted_frame_id=None,
            changed=False,
        )
    return FirstFramePlan(
        first_frame_id=target_id,
        previous_first_frame_id=previous_first_id,
        promoted_frame_id=target_id,
        changed=True,
    )
