from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.character_usage import CharacterUsageIndex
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
from app.api.reference_resolution import sync_project_references
from app.api.serializers import character_data, dump, job_data, scene_data
from app.api.deps import get_db
from app.domain.errors import DomainError, validation_error
from app.domain.points import estimate_for
from app.domain.references import allocate_reference_alias
from app.jobs.service import get_or_create_job, replay_existing_job
from app.models.base import utcnow
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    CharacterVariant,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import (
    ErrorCode,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)
from app.schemas.character import (
    CharacterOut,
    CharacterPatch,
    CharacterSyncRequest,
    CharacterVariantOut,
    CharacterVariantRequest,
    CurrentPortraitRequest,
    PortraitGenerateRequest,
    PortraitImpactOut,
)
from app.schemas.common import ApiResponse, RevisionPayload, ok

router = APIRouter(tags=["characters"])


def get_character(db: Session, character_id: str) -> Character:
    return get_active(db, Character, character_id, "角色")


def _character_response(
    db: Session, character: Character, usage: CharacterUsageIndex | None = None
) -> dict:
    usage = usage or CharacterUsageIndex(db, character.project_id)
    return character_data(character, db, stats=usage.stats(character))


@router.get("/projects/{project_id}/characters", response_model=ApiResponse[list[CharacterOut]])
def list_characters(
    project_id: str,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    usage = CharacterUsageIndex(db, project_id)
    rows = list(
        db.scalars(
            select(Character)
            .where(Character.project_id == project_id, Character.deleted_at.is_(None))
            .order_by(Character.appearance_order, Character.created_at)
        ).all()
    )
    if status:
        rows = [character for character in rows if character.status.value == status]
    return ok([_character_response(db, character, usage) for character in rows])


@router.patch("/characters/{character_id}", response_model=ApiResponse[CharacterOut])
def patch_character(
    character_id: str,
    payload: CharacterPatch,
    db: Session = Depends(get_db),
) -> dict:
    character = get_character(db, character_id)
    changes = payload.model_dump(exclude_unset=True)
    expected = changes.pop("revision")
    for field in ("name", "aliases", "description", "status"):
        if field in changes and changes[field] is None:
            raise validation_error(f"{field} 不能为 null", field=field)
    cas_update(
        db,
        Character,
        character,
        expected,
        changes,
        lambda item: character_data(item, db),
    )
    db.commit()
    latest = get_character(db, character_id)
    return ok(_character_response(db, latest), "角色已保存")


@router.delete("/characters/{character_id}", response_model=ApiResponse[dict[str, Any]])
def delete_character(
    character_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    character = get_character(db, character_id)
    expected = require_delete_revision(payload, revision)
    if character.revision != expected:
        raise revision_conflict(character_data(character, db))
    usage = CharacterUsageIndex(db, character.project_id)
    impact = usage.impact(character)
    explicit_refs = usage.references_for_character(character.id)
    if impact["subshotCount"] or explicit_refs:
        references = [
            {
                "targetType": ref.target_type.value,
                "targetId": ref.target_id,
                "alias": ref.alias,
                "assetId": ref.asset_id,
                "assetVersionId": ref.asset_version_id,
            }
            for ref in explicit_refs
        ]
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "角色仍被场次或子分镜引用，不能删除；请改为停用",
            status_code=409,
            details={
                "reason": "CHARACTER_IN_USE",
                "impact": impact,
                "references": references,
            },
            current=_character_response(db, character, usage),
        )

    character.deleted_at = utcnow()
    character.revision += 1
    character.updated_at = character.deleted_at
    db.commit()
    return ok({"id": character_id, "deleted": True}, "角色已删除")


@router.get(
    "/characters/{character_id}/portrait-impact",
    response_model=ApiResponse[PortraitImpactOut],
)
def portrait_impact(character_id: str, db: Session = Depends(get_db)) -> dict:
    character = get_character(db, character_id)
    usage = CharacterUsageIndex(db, character.project_id)
    return ok(usage.impact(character))


@router.post("/characters/{character_id}/portraits", response_model=ApiResponse[dict[str, Any]])
def generate_portraits(
    character_id: str,
    payload: PortraitGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    character = get_character(db, character_id)
    fingerprint = request_fingerprint("portrait.generate", character_id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="portrait.generate",
        project_id=character.project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")
    if character.revision != payload.revision:
        raise revision_conflict(_character_response(db, character))

    snapshot = character_data(character, db)
    job_payload: dict[str, Any] = {
        "projectId": character.project_id,
        "characterId": character.id,
        "objectId": character.id,
        "character": snapshot,
        "prompt": payload.prompt,
        "useFixture": payload.use_fixture,
        "count": 4,
        "params": {"count": 4, "useFixture": payload.use_fixture},
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="portrait.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=character.project_id,
        estimated_points=estimate_for("portrait.generate"),
        request_fingerprint=fingerprint,
    )
    data = job_data(job)
    data["candidateCount"] = 4
    return ok(data, "定妆图生成任务已入队，一次生成 4 张")


@router.post(
    "/characters/{character_id}/current-portrait",
    response_model=ApiResponse[CharacterOut],
)
def select_current_portrait(
    character_id: str,
    payload: CurrentPortraitRequest,
    db: Session = Depends(get_db),
) -> dict:
    character = get_character(db, character_id)
    if character.revision != payload.revision:
        raise revision_conflict(_character_response(db, character))
    version = db.get(AssetVersion, payload.asset_version_id)
    if version is None or version.deleted_at is not None:
        raise validation_error("定妆图版本不存在", assetVersionId=payload.asset_version_id)
    asset = db.get(Asset, version.asset_id)
    if (
        asset is None
        or asset.deleted_at is not None
        or asset.project_id != character.project_id
    ):
        raise validation_error("定妆图不属于当前项目", assetVersionId=version.id)

    old_version_id = character.current_version_id
    if payload.replacement_mode == "newOnly" and old_version_id:
        _pin_existing_character_references(db, character, old_version_id)

    cas_update(
        db,
        Character,
        character,
        payload.revision,
        {"current_version_id": version.id},
        lambda item: character_data(item, db),
    )
    db.flush()
    sync_project_references(db, character.project_id)
    db.commit()
    latest = get_character(db, character_id)
    return ok(_character_response(db, latest), "当前定妆图已更新")


def _pin_existing_character_references(
    db: Session, character: Character, old_version_id: str
) -> None:
    """newOnly 在继承层级固化旧版本，后续换当前图不影响已有分镜。"""

    usage = CharacterUsageIndex(db, character.project_id)
    for subshot in usage.subshots_for(character):
        script = usage.script_by_id.get(subshot.script_id)
        if script is None:
            continue
        if subshot.character_ids is not None and character.id in subshot.character_ids:
            _ensure_character_ref(
                db,
                target_type=ReferenceTargetType.SUBSHOT,
                target=subshot,
                character=character,
                version_id=old_version_id,
            )
        elif character.id in (script.character_ids or []):
            _ensure_character_ref(
                db,
                target_type=ReferenceTargetType.SCRIPT,
                target=script,
                character=character,
                version_id=old_version_id,
            )


def _ensure_character_ref(
    db: Session,
    *,
    target_type: ReferenceTargetType,
    target: Script | Subshot,
    character: Character,
    version_id: str,
) -> None:
    existing = db.scalar(
        select(Reference).where(
            Reference.target_type == target_type,
            Reference.target_id == target.id,
            Reference.role == ReferenceRole.CHARACTER,
            Reference.character_id == character.id,
            Reference.deleted_at.is_(None),
        )
    )
    if existing is not None:
        return
    all_refs = list(
        db.scalars(
            select(Reference).where(
                Reference.target_type == target_type,
                Reference.target_id == target.id,
            )
        ).all()
    )
    ref_no, alias = allocate_reference_alias(all_refs, ReferenceModality.IMAGE)
    db.add(
        Reference(
            target_type=target_type,
            target_id=target.id,
            asset_id=db.get(AssetVersion, version_id).asset_id,
            asset_version_id=version_id,
            character_id=character.id,
            role=ReferenceRole.CHARACTER,
            modality=ReferenceModality.IMAGE,
            ref_no=ref_no,
            alias=alias,
            is_first=False,
        )
    )
    db.flush()
    now = utcnow()
    model = Script if target_type == ReferenceTargetType.SCRIPT else Subshot
    db.execute(
        update(model)
        .where(model.id == target.id)
        .values(revision=model.revision + 1, updated_at=now)
    )


@router.post("/characters/{character_id}/variants", response_model=ApiResponse[dict[str, Any]])
def upsert_variant(
    character_id: str,
    payload: CharacterVariantRequest,
    db: Session = Depends(get_db),
) -> dict:
    character = get_character(db, character_id)
    if payload.current_version_id:
        version = db.get(AssetVersion, payload.current_version_id)
        if version is None or version.deleted_at is not None:
            raise validation_error("造型版本不存在")

    if payload.id:
        variant = get_active(db, CharacterVariant, payload.id, "角色变体")
        if variant.character_id != character.id:
            raise validation_error("造型变体不属于当前角色")
        if payload.revision is None:
            raise validation_error("更新造型变体必须携带 revision")
        changes = payload.model_dump(exclude_unset=True)
        expected = changes.pop("revision")
        changes.pop("id", None)
        cas_update(
            db,
            CharacterVariant,
            variant,
            expected,
            changes,
            lambda item: {"id": item.id, "revision": item.revision},
        )
        db.commit()
        db.refresh(variant)
        return ok(dump(CharacterVariantOut, variant), "角色造型已更新")

    max_order = len(character.variants or [])
    variant = CharacterVariant(
        character_id=character.id,
        name=payload.name or "新造型",
        description=payload.description,
        sort_order=max_order,
        current_version_id=payload.current_version_id,
    )
    db.add(variant)
    if payload.revision is not None:
        cas_update(
            db,
            Character,
            character,
            payload.revision,
            {},
            lambda item: character_data(item, db),
        )
    db.commit()
    db.refresh(variant)
    return ok(dump(CharacterVariantOut, variant), "角色造型已创建")


@router.post("/scenes/{scene_id}/characters/sync", response_model=ApiResponse[dict[str, Any]])
def sync_scene_characters(
    scene_id: str,
    payload: CharacterSyncRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    scene = get_active(db, Scene, scene_id, "场次")
    fingerprint = request_fingerprint("character.sync", scene_id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="character.sync",
        project_id=scene.project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")
    if payload.revision is not None and scene.revision != payload.revision:
        raise revision_conflict(scene_data(scene))

    snapshot = scene_data(scene)
    project = get_active_project(db, scene.project_id)
    job_payload: dict[str, Any] = {
        "projectId": scene.project_id,
        "sceneId": scene.id,
        "objectId": scene.id,
        "scene": snapshot,
        "scenes": [snapshot],
        "projectContext": project_model_context(project),
        "existingCharacters": character_model_context(db, scene.project_id),
        "trigger": "scene.sync",
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="character.sync",
        payload=job_payload,
        idempotency_key=key,
        project_id=scene.project_id,
        estimated_points=estimate_for("character.sync"),
        request_fingerprint=fingerprint,
    )
    return ok(job_data(job), "人物归纳任务已入队")
