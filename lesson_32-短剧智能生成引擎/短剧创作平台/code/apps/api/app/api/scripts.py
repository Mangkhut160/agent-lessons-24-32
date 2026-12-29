from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.helpers import (
    apply_mock_fault,
    cas_update,
    get_active,
    idempotency_key,
    request_fingerprint,
    require_delete_revision,
    revision_conflict,
)
from app.api.model_context import character_model_context, project_model_context
from app.api.projects import get_active_project
from app.api.reference_resolution import (
    sync_script_references,
    sync_subshot_references,
)
from app.api.resource_cascade import soft_delete_script_descendants
from app.api.serializers import job_data, scene_data, script_data, subshot_data
from app.api.deps import get_db
from app.domain.errors import DomainError, validation_error
from app.domain.points import estimate_for
from app.domain.timeline import analyze_timeline
from app.jobs.service import get_or_create_job, replay_existing_job
from app.models.base import utcnow
from app.models.entities import Character, Reference, Scene, Script, Subshot
from app.models.enums import ErrorCode
from app.schemas.common import ApiResponse, RevisionPayload, ok
from app.schemas.script import (
    ScriptCreate,
    ScriptGenerateRequest,
    ScriptLockRequest,
    ScriptOut,
    ScriptPatch,
    ScriptSplitRequest,
    SubshotCreate,
    SubshotOut,
    SubshotPatch,
    SubshotReorder,
)

router = APIRouter(tags=["scripts"])


def get_script(db: Session, script_id: str) -> Script:
    return get_active(db, Script, script_id, "脚本")


def get_subshot(db: Session, subshot_id: str) -> Subshot:
    return get_active(db, Subshot, subshot_id, "子分镜")


def _script_current(db: Session, script: Script) -> dict:
    return script_data(script, db)


def _subshot_current(db: Session, subshot: Subshot) -> dict:
    return subshot_data(subshot, db)


def validate_character_ids(db: Session, project_id: str, character_ids: list[str]) -> None:
    if not character_ids:
        return
    rows = db.scalars(
        select(Character.id).where(
            Character.project_id == project_id,
            Character.id.in_(character_ids),
            Character.deleted_at.is_(None),
        )
    ).all()
    invalid = sorted(set(character_ids) - set(rows))
    if invalid:
        raise validation_error("人物引用不存在或已删除", invalidCharacterIds=invalid)


def _active_subshots(db: Session, script_id: str) -> list[Subshot]:
    return list(
        db.scalars(
            select(Subshot)
            .where(Subshot.script_id == script_id, Subshot.deleted_at.is_(None))
            .order_by(Subshot.sort_order, Subshot.number, Subshot.created_at)
        ).all()
    )


def _recompute_script_total(db: Session, script: Script) -> float:
    subshots = _active_subshots(db, script.id)
    report = analyze_timeline(subshots, target_duration=script.target_duration)
    now = utcnow()
    db.execute(
        update(Script)
        .where(Script.id == script.id, Script.deleted_at.is_(None))
        .values(
            total_duration=report.total_duration,
            revision=Script.revision + 1,
            updated_at=now,
        )
    )
    db.expire(script)
    return report.total_duration


@router.get("/scenes/{scene_id}/scripts", response_model=ApiResponse[list[ScriptOut]])
def list_scripts(scene_id: str, db: Session = Depends(get_db)) -> dict:
    scene = get_active(db, Scene, scene_id, "场次")
    scripts = list(
        db.scalars(
            select(Script)
            .where(Script.scene_id == scene.id, Script.deleted_at.is_(None))
            .order_by(Script.sort_order, Script.number)
        ).all()
    )
    return ok([script_data(script, db) for script in scripts])


@router.post("/scenes/{scene_id}/scripts", response_model=ApiResponse[ScriptOut])
def create_script(
    scene_id: str,
    payload: ScriptCreate,
    db: Session = Depends(get_db),
) -> dict:
    scene = get_active(db, Scene, scene_id, "场次")
    if payload.revision is not None and scene.revision != payload.revision:
        raise revision_conflict(scene_data(scene))
    validate_character_ids(db, scene.project_id, payload.character_ids)

    max_sort = db.scalar(
        select(func.max(Script.sort_order)).where(
            Script.scene_id == scene.id, Script.deleted_at.is_(None)
        )
    )
    max_number = db.scalar(
        select(func.max(Script.number)).where(
            Script.scene_id == scene.id, Script.deleted_at.is_(None)
        )
    )
    script = Script(
        scene_id=scene.id,
        number=int(max_number or 0) + 1,
        sort_order=int(max_sort if max_sort is not None else -1) + 1,
        content=payload.content,
        style=payload.style,
        lighting=payload.lighting,
        color_tone=payload.color_tone,
        sound_effect=payload.sound_effect,
        negative_prompt=payload.negative_prompt,
        target_duration=payload.target_duration,
        total_duration=0,
        character_ids=payload.character_ids,
        locked=False,
    )
    db.add(script)
    db.flush()
    sync_script_references(db, script)
    db.commit()
    return ok(script_data(script, db), "脚本已创建")


@router.patch("/scripts/{script_id}", response_model=ApiResponse[ScriptOut])
def patch_script(
    script_id: str,
    payload: ScriptPatch,
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    changes = payload.model_dump(exclude_unset=True)
    expected = changes.pop("revision")
    for field in ("content", "character_ids"):
        if field in changes and changes[field] is None:
            raise validation_error(f"{field} 不能为 null", field=field)
    if "character_ids" in changes:
        scene = db.get(Scene, script.scene_id)
        validate_character_ids(db, scene.project_id, changes["character_ids"])

    cas_update(
        db,
        Script,
        script,
        expected,
        changes,
        lambda item: _script_current(db, item),
    )
    db.flush()
    latest = get_script(db, script_id)
    sync_script_references(db, latest)
    db.commit()
    latest = get_script(db, script_id)
    return ok(script_data(latest, db), "脚本已保存")


@router.delete("/scripts/{script_id}", response_model=ApiResponse[dict[str, Any]])
def delete_script(
    script_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    expected = require_delete_revision(payload, revision)
    now = utcnow()
    cas_update(
        db,
        Script,
        script,
        expected,
        {"deleted_at": now},
        lambda item: _script_current(db, item),
    )
    soft_delete_script_descendants(db, script.id, now)
    db.commit()
    return ok({"id": script_id, "deleted": True}, "脚本已删除")


@router.post("/scripts/{script_id}/lock", response_model=ApiResponse[ScriptOut])
def lock_script(
    script_id: str,
    payload: ScriptLockRequest,
    db: Session = Depends(get_db),
) -> dict:
    return _set_script_locked(script_id, True, payload.revision, db)


@router.post("/scripts/{script_id}/unlock", response_model=ApiResponse[ScriptOut])
def unlock_script(
    script_id: str,
    payload: ScriptLockRequest,
    db: Session = Depends(get_db),
) -> dict:
    return _set_script_locked(script_id, False, payload.revision, db)


def _set_script_locked(
    script_id: str, locked: bool, expected: int, db: Session
) -> dict:
    script = get_script(db, script_id)
    now = utcnow()
    cas_update(
        db,
        Script,
        script,
        expected,
        {"locked": locked, "locked_at": now if locked else None},
        lambda item: _script_current(db, item),
    )
    db.commit()
    latest = get_script(db, script_id)
    return ok(script_data(latest, db), "脚本已锁定" if locked else "脚本已解锁")


@router.post("/scripts/generate", response_model=ApiResponse[dict[str, Any]])
def generate_scripts(
    payload: ScriptGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    scene = get_active(db, Scene, payload.scene_id, "场次")
    fingerprint = request_fingerprint("script.generate", scene.id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="script.generate",
        project_id=scene.project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")
    if payload.revision is not None and scene.revision != payload.revision:
        raise revision_conflict(scene_data(scene))
    if not scene.confirmed:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "场次尚未确认，不能生成脚本",
            status_code=409,
            details={"sceneId": scene.id, "confirmed": False},
        )

    snapshot = scene_data(scene)
    project = get_active_project(db, scene.project_id)
    job_payload: dict[str, Any] = {
        "projectId": scene.project_id,
        "sceneId": scene.id,
        "sceneNumber": scene.number,
        "objectId": scene.id,
        "scene": snapshot,
        "projectContext": project_model_context(project),
        "availableCharacters": character_model_context(db, scene.project_id),
        "input": payload.prompt or scene.summary or scene.conflict,
        "prompt": payload.prompt,
        "style": payload.style,
        "useFixture": payload.use_fixture,
        "params": {
            "targetDuration": payload.target_duration,
            "style": payload.style,
            "useFixture": payload.use_fixture,
        },
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="script.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=scene.project_id,
        estimated_points=estimate_for("script.generate"),
        request_fingerprint=fingerprint,
    )
    return ok(job_data(job), "脚本生成任务已入队")


@router.post("/scripts/{script_id}/split", response_model=ApiResponse[dict[str, Any]])
def split_script(
    script_id: str,
    payload: ScriptSplitRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    fingerprint = request_fingerprint("script.split", script_id, payload)
    key = idempotency_key(request)
    # 先定位项目用于幂等比较；已有任务即使脚本随后被删除也应能按同键返回。
    scene = db.get(Scene, script.scene_id)
    project_id = scene.project_id if scene else None
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="script.split",
        project_id=project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")

    if script.revision != payload.revision:
        raise revision_conflict(_script_current(db, script))
    if script.locked:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "脚本已锁定，请先解锁后再拆分或覆盖子分镜",
            status_code=409,
        )

    active_count = len(_active_subshots(db, script.id))
    voided = active_count if payload.mode == "replace" else 0
    snapshot = script_data(script, db)
    project = (
        get_active_project(db, project_id) if project_id is not None else None
    )
    job_payload: dict[str, Any] = {
        "projectId": project_id,
        "scriptId": script.id,
        "sceneId": script.scene_id,
        "objectId": script.id,
        "script": snapshot,
        "projectContext": project_model_context(project) if project else None,
        "availableCharacters": (
            character_model_context(db, project_id)
            if project_id is not None
            else []
        ),
        "mode": payload.mode,
        "input": payload.prompt or script.content,
        "prompt": payload.prompt,
        "targetDuration": payload.target_duration or script.target_duration,
        "generateFirstFrames": payload.generate_first_frames,
        "useFixture": payload.use_fixture,
        "voidedSubshotCount": voided,
        "impact": {
            "scriptCount": 1,
            "subshotCount": voided,
            "voidedSubshotCount": voided,
        },
        "params": {
            "targetDuration": payload.target_duration or script.target_duration,
            "useFixture": payload.use_fixture,
        },
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="script.split",
        payload=job_payload,
        idempotency_key=key,
        project_id=project_id,
        estimated_points=estimate_for("script.split"),
        request_fingerprint=fingerprint,
    )
    data = job_data(job)
    data["voidedSubshotCount"] = voided
    return ok(data, "拆分任务已入队")


@router.get("/scripts/{script_id}/subshots", response_model=ApiResponse[list[SubshotOut]])
def list_subshots(script_id: str, db: Session = Depends(get_db)) -> dict:
    script = get_script(db, script_id)
    subshots = _active_subshots(db, script.id)
    return ok(
        [subshot_data(item, db, siblings=subshots, script=script) for item in subshots]
    )


@router.post("/scripts/{script_id}/subshots", response_model=ApiResponse[SubshotOut])
def create_subshot(
    script_id: str,
    payload: SubshotCreate,
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    if payload.revision is not None and script.revision != payload.revision:
        raise revision_conflict(_script_current(db, script))
    scene = db.get(Scene, script.scene_id)
    if payload.character_ids is not None:
        validate_character_ids(db, scene.project_id, payload.character_ids)

    subshots = _active_subshots(db, script.id)
    last = subshots[-1] if subshots else None
    cursor = last.end if last is not None else 0.0
    previous_duration = (last.end - last.start) if last is not None else 3.0
    start = payload.start if payload.start is not None else cursor
    if payload.end is not None:
        end = payload.end
    elif payload.duration is not None:
        end = start + payload.duration
    else:
        end = start + previous_duration
    if end <= start:
        raise validation_error("子分镜结束时间必须大于开始时间", start=start, end=end)
    duration = payload.duration if payload.duration is not None else round(end - start, 6)

    values = payload.model_dump(exclude_unset=True)
    values.pop("revision", None)
    values.update(
        {
            "script_id": script.id,
            "number": (last.number + 1) if last is not None else 1,
            "sort_order": (last.sort_order + 1) if last is not None else 0,
            "start": start,
            "end": end,
            "duration": duration,
        }
    )
    # 未显式提供的镜头语言与人物继承上一行；character_ids=null 表示继承脚本默认人物。
    if last is not None:
        for field in (
            "shot_size",
            "camera_angle",
            "camera_move",
            "shot_type",
            "character_ids",
        ):
            if field not in values:
                values[field] = getattr(last, field)
    subshot = Subshot(**values)
    db.add(subshot)
    db.flush()
    _recompute_script_total(db, script)
    sync_subshot_references(db, subshot)
    db.commit()
    latest_script = get_script(db, script_id)
    latest = get_subshot(db, subshot.id)
    siblings = _active_subshots(db, script_id)
    return ok(
        subshot_data(latest, db, siblings=siblings, script=latest_script),
        "子分镜已创建",
    )


@router.patch("/subshots/{subshot_id}", response_model=ApiResponse[SubshotOut])
def patch_subshot(
    subshot_id: str,
    payload: SubshotPatch,
    db: Session = Depends(get_db),
) -> dict:
    subshot = get_subshot(db, subshot_id)
    script = get_script(db, subshot.script_id)
    changes = payload.model_dump(exclude_unset=True)
    expected = changes.pop("revision")
    for field in (
        "number",
        "description",
        "dialogue_type",
        "dialogue",
        "image_prompt",
    ):
        if field in changes and changes[field] is None:
            raise validation_error(f"{field} 不能为 null", field=field)
    if "character_ids" in changes and changes["character_ids"] is not None:
        scene = db.get(Scene, script.scene_id)
        validate_character_ids(db, scene.project_id, changes["character_ids"])

    new_start = changes.get("start", subshot.start)
    new_end = changes.get("end", subshot.end)
    if new_end <= new_start:
        raise validation_error(
            "子分镜结束时间必须大于开始时间", start=new_start, end=new_end
        )
    if "duration" not in changes and ("start" in changes or "end" in changes):
        changes["duration"] = round(new_end - new_start, 6)

    cas_update(
        db,
        Subshot,
        subshot,
        expected,
        changes,
        lambda item: _subshot_current(db, item),
    )
    db.flush()
    _recompute_script_total(db, script)
    latest = get_subshot(db, subshot_id)
    sync_subshot_references(db, latest)
    db.commit()

    latest_script = get_script(db, script.id)
    latest = get_subshot(db, subshot_id)
    siblings = _active_subshots(db, script.id)
    return ok(
        subshot_data(latest, db, siblings=siblings, script=latest_script),
        "子分镜已保存，时间轴警告不阻断保存",
    )


@router.delete("/subshots/{subshot_id}", response_model=ApiResponse[dict[str, Any]])
def delete_subshot(
    subshot_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    subshot = get_subshot(db, subshot_id)
    script = get_script(db, subshot.script_id)
    expected = require_delete_revision(payload, revision)
    now = utcnow()
    cas_update(
        db,
        Subshot,
        subshot,
        expected,
        {"deleted_at": now},
        lambda item: _subshot_current(db, item),
    )
    db.execute(
        update(Reference)
        .where(
            Reference.target_type == "subshot",
            Reference.target_id == subshot_id,
            Reference.deleted_at.is_(None),
        )
        .values(deleted_at=now, updated_at=now, revision=Reference.revision + 1)
    )
    _recompute_script_total(db, script)
    db.commit()
    return ok({"id": subshot_id, "deleted": True}, "子分镜已删除")


@router.post(
    "/scripts/{script_id}/subshots/reorder",
    response_model=ApiResponse[list[SubshotOut]],
)
def reorder_subshots(
    script_id: str,
    payload: SubshotReorder,
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    provided = list(dict.fromkeys(payload.subshot_ids))
    subshots = _active_subshots(db, script_id)
    by_id = {item.id: item for item in subshots}
    invalid = [item for item in provided if item not in by_id]
    if invalid or len(provided) != len(payload.subshot_ids):
        raise validation_error("排序列表包含不属于当前脚本或重复的子分镜", invalidIds=invalid)
    remaining = [item.id for item in subshots if item.id not in provided]
    ordered_ids = provided + remaining

    cas_update(
        db,
        Script,
        script,
        payload.revision,
        {},
        lambda item: _script_current(db, item),
    )
    now = utcnow()
    for index, subshot_id in enumerate(ordered_ids):
        db.execute(
            update(Subshot)
            .where(Subshot.id == subshot_id, Subshot.deleted_at.is_(None))
            .values(
                sort_order=index,
                number=index + 1,
                revision=Subshot.revision + 1,
                updated_at=now,
            )
        )
    db.commit()
    latest_script = get_script(db, script_id)
    latest = _active_subshots(db, script_id)
    return ok(
        [subshot_data(item, db, siblings=latest, script=latest_script) for item in latest],
        "子分镜顺序已保存",
    )
