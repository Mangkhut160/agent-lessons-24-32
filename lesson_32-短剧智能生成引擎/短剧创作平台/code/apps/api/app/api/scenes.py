from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import select, update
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
from app.api.resource_cascade import soft_delete_scene_descendants
from app.api.serializers import job_data, scene_data
from app.api.deps import get_db
from app.domain.points import estimate_for
from app.domain.errors import validation_error
from app.jobs.service import get_or_create_job, replay_existing_job
from app.models.base import utcnow
from app.models.entities import Reference, Scene, Script, Subshot
from app.models.enums import ReferenceRole
from app.schemas.common import ApiResponse, RevisionPayload, ok
from app.schemas.scene import (
    SceneOut,
    ScenePatch,
    SceneReorder,
    SceneRegenerateRequest,
    SceneGenerateRequest,
)

router = APIRouter(tags=["scenes"])


def _scene(db: Session, scene_id: str) -> Scene:
    return get_active(db, Scene, scene_id, "场次")


def _scene_current(db: Session, scene: Scene) -> dict:
    return scene_data(scene)


def _action_data(scene: Scene, job: Any | None = None) -> dict[str, Any]:
    data = scene_data(scene)
    data["scene"] = scene_data(scene)
    if job is not None:
        data.update(
            {
                "jobId": job.id,
                "state": job.state.value,
                "estimatedPoints": job.estimated_points,
            }
        )
        data["job"] = job_data(job)
    return data


def scene_impact(db: Session, scene: Scene) -> dict[str, Any]:
    scripts = list(
        db.scalars(
            select(Script).where(Script.scene_id == scene.id, Script.deleted_at.is_(None))
        ).all()
    )
    script_ids = [script.id for script in scripts]
    subshots = []
    if script_ids:
        subshots = list(
            db.scalars(
                select(Subshot).where(
                    Subshot.script_id.in_(script_ids), Subshot.deleted_at.is_(None)
                )
            ).all()
        )
    subshot_ids = [subshot.id for subshot in subshots]
    keyframe_count = 0
    if subshot_ids:
        keyframe_count = len(
            db.scalars(
                select(Reference).where(
                    Reference.target_id.in_(subshot_ids),
                    Reference.role == ReferenceRole.KEYFRAME,
                    Reference.deleted_at.is_(None),
                )
            ).all()
        )
    video_count = sum(1 for script in scripts if script.current_video_version_id)
    return {
        "scriptCount": len(scripts),
        "subshotCount": len(subshots),
        "keyframeCount": keyframe_count,
        "videoCount": video_count,
        "scriptIds": script_ids,
        "subshotIds": subshot_ids,
    }


@router.patch("/scenes/{scene_id}", response_model=ApiResponse[SceneOut])
def patch_scene(
    scene_id: str,
    payload: ScenePatch,
    db: Session = Depends(get_db),
) -> dict:
    scene = _scene(db, scene_id)
    changes = payload.model_dump(exclude_unset=True)
    expected = changes.pop("revision")
    for field in ("number", "title", "characters", "conflict", "summary"):
        if field in changes and changes[field] is None:
            raise validation_error(f"{field} 不能为 null", field=field)

    cas_update(
        db,
        Scene,
        scene,
        expected,
        changes,
        lambda item: _scene_current(db, item),
    )
    db.commit()
    latest = _scene(db, scene_id)
    return ok(scene_data(latest), "场次已保存")


@router.delete("/scenes/{scene_id}", response_model=ApiResponse[dict[str, Any]])
def delete_scene(
    scene_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    scene = _scene(db, scene_id)
    expected = require_delete_revision(payload, revision)
    now = utcnow()
    cas_update(
        db,
        Scene,
        scene,
        expected,
        {"deleted_at": now},
        lambda item: _scene_current(db, item),
    )
    soft_delete_scene_descendants(db, scene_id, now)
    db.commit()
    return ok({"id": scene_id, "deleted": True}, "场次已删除")


@router.post(
    "/projects/{project_id}/scenes/reorder",
    response_model=ApiResponse[list[SceneOut]],
)
def reorder_scenes(
    project_id: str,
    payload: SceneReorder,
    db: Session = Depends(get_db),
) -> dict:
    project = get_active_project(db, project_id)
    provided = list(dict.fromkeys(payload.scene_ids))
    scenes = list(
        db.scalars(
            select(Scene).where(
                Scene.project_id == project_id, Scene.deleted_at.is_(None)
            )
        ).all()
    )
    by_id = {scene.id: scene for scene in scenes}
    invalid = [scene_id for scene_id in provided if scene_id not in by_id]
    if invalid or len(provided) != len(payload.scene_ids):
        raise validation_error("排序列表包含不属于当前项目或重复的场次", invalidIds=invalid)

    # 允许只提交需要前置的一段 ID；未提交的已有场次保持原相对顺序排在后面。
    remaining = [scene.id for scene in sorted(scenes, key=lambda item: item.sort_order) if scene.id not in provided]
    ordered_ids = provided + remaining
    cas_update(
        db,
        type(project),
        project,
        payload.revision,
        {},
        lambda item: {"id": item.id, "revision": item.revision},
    )
    now = utcnow()
    for index, scene_id in enumerate(ordered_ids):
        db.execute(
            update(Scene)
            .where(Scene.id == scene_id, Scene.deleted_at.is_(None))
            .values(sort_order=index, revision=Scene.revision + 1, updated_at=now)
        )
    db.commit()
    latest = list(
        db.scalars(
            select(Scene)
            .where(Scene.project_id == project_id, Scene.deleted_at.is_(None))
            .order_by(Scene.sort_order, Scene.number)
        ).all()
    )
    return ok([scene_data(scene) for scene in latest], "场次顺序已保存")


@router.post("/scenes/{scene_id}/confirm", response_model=ApiResponse[dict[str, Any]])
def confirm_scene(
    scene_id: str,
    request: Request,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    expected = require_delete_revision(payload, revision)
    return _set_scene_confirmed(scene_id, True, expected, request, db)


@router.post("/scenes/{scene_id}/unlock", response_model=ApiResponse[dict[str, Any]])
def unlock_scene(
    scene_id: str,
    request: Request,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    expected = require_delete_revision(payload, revision)
    return _set_scene_confirmed(scene_id, False, expected, request, db)


def _set_scene_confirmed(
    scene_id: str,
    confirmed: bool,
    expected: int,
    request: Request,
    db: Session,
) -> dict:
    scene = _scene(db, scene_id)
    fingerprint = request_fingerprint(
        f"scene.{'confirm' if confirmed else 'unlock'}", scene_id, {"revision": expected}
    )
    idem = request.headers.get("Idempotency-Key", "").strip()
    if idem and confirmed:
        existing = replay_existing_job(
            db,
            idempotency_key=idem,
            job_type="character.sync",
            project_id=scene.project_id,
            request_fingerprint=fingerprint,
        )
        if existing is not None:
            return ok(_action_data(scene, existing), "场次已确认")

    snapshot = scene_data(scene)
    cas_update(
        db,
        Scene,
        scene,
        expected,
        {"confirmed": confirmed},
        lambda item: _scene_current(db, item),
    )
    if not confirmed:
        db.commit()
        latest = _scene(db, scene_id)
        return ok(_action_data(latest), "场次已解锁")

    key = idem or f"scene-confirm:{scene_id}:{expected}"
    project = get_active_project(db, scene.project_id)
    payload: dict[str, Any] = {
        "projectId": scene.project_id,
        "sceneId": scene.id,
        "objectId": scene.id,
        "scene": {**snapshot, "confirmed": True},
        "scenes": [{**snapshot, "confirmed": True}],
        "projectContext": project_model_context(project),
        "existingCharacters": character_model_context(db, scene.project_id),
        "trigger": "scene.confirm",
    }
    apply_mock_fault(request, payload)
    job, _created = get_or_create_job(
        db,
        job_type="character.sync",
        payload=payload,
        idempotency_key=key,
        project_id=scene.project_id,
        estimated_points=estimate_for("character.sync"),
        request_fingerprint=fingerprint,
    )
    latest = _scene(db, scene_id)
    return ok(_action_data(latest, job), "场次已确认，人物归纳任务已入队")


@router.post("/scenes/generate", response_model=ApiResponse[dict[str, Any]])
def generate_scenes(
    payload: SceneGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    project = get_active_project(db, payload.project_id)
    fingerprint = request_fingerprint("scene.generate", project.id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="scene.generate",
        project_id=project.id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")

    if payload.revision is not None and project.revision != payload.revision:
        from app.api.serializers import project_data

        raise revision_conflict(project_data(project, db))

    input_value = payload.input
    if isinstance(input_value, dict):
        input_text = input_value.get("text") or input_value.get("originalText") or ""
    else:
        input_text = input_value or ""
    text = payload.text or payload.original_text or input_text or project.original_text
    job_payload: dict[str, Any] = {
        "projectId": project.id,
        "objectId": project.id,
        "input": text,
        "text": text,
        "originalText": text,
        "projectContext": project_model_context(project),
        "useFixture": payload.use_fixture,
        "replaceExisting": payload.replace_existing,
        "params": {
            "sceneCount": payload.scene_count,
            "targetDuration": payload.target_duration,
            "useFixture": payload.use_fixture,
        },
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="scene.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=project.id,
        estimated_points=estimate_for("scene.generate"),
        request_fingerprint=fingerprint,
    )
    return ok(job_data(job), "场次生成任务已入队")


@router.post("/scenes/{scene_id}/regenerate", response_model=ApiResponse[dict[str, Any]])
def regenerate_scene(
    scene_id: str,
    payload: SceneRegenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    scene = _scene(db, scene_id)
    fingerprint = request_fingerprint("scene.regenerate", scene_id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="scene.generate",
        project_id=scene.project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")
    if scene.revision != payload.revision:
        raise revision_conflict(scene_data(scene))

    impact = scene_impact(db, scene)
    impact_view = {key: value for key, value in impact.items() if not key.endswith("Ids")}
    if not payload.confirm:
        return ok(
            {
                "sceneId": scene.id,
                "requiresConfirmation": True,
                "confirmed": False,
                "impact": impact_view,
                **impact_view,
            },
            "请确认重新生成影响范围",
        )

    snapshot = scene_data(scene)
    project = get_active_project(db, scene.project_id)
    job_payload: dict[str, Any] = {
        "projectId": scene.project_id,
        "sceneId": scene.id,
        "objectId": scene.id,
        "sceneNumber": scene.number,
        "regenerateSceneId": scene.id,
        "reason": payload.reason,
        "impact": impact_view,
        "input": scene.summary or scene.conflict or scene.title,
        "scene": snapshot,
        "projectContext": project_model_context(project),
        "params": {"sceneNumber": scene.number},
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="scene.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=scene.project_id,
        estimated_points=estimate_for("scene.generate"),
        request_fingerprint=fingerprint,
    )
    data = job_data(job)
    data["impact"] = impact_view
    data["voidedSubshotCount"] = impact_view["subshotCount"]
    return ok(data, "场次重新生成任务已入队")
