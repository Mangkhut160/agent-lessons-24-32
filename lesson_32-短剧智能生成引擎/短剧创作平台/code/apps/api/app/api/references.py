from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.helpers import (
    apply_mock_fault,
    get_active,
    idempotency_key,
    request_fingerprint,
    require_delete_revision,
    revision_conflict,
)
from app.api.reference_resolution import (
    is_system_reference,
    sync_project_references,
    sync_script_references,
    sync_subshot_references,
    target_references,
)
from app.api.serializers import (
    job_data,
    reference_data,
    reference_snapshot,
    script_data,
    subshot_data,
)
from app.api.deps import get_db
from app.domain.errors import DomainError, not_found, validation_error
from app.domain.points import estimate_for
from app.domain.references import allocate_reference_alias, modality_for_asset_kind
from app.jobs.service import get_or_create_job, replay_existing_job
from app.models.base import utcnow
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    Project,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import (
    AssetKind,
    ErrorCode,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)
from app.schemas.common import ApiResponse, RevisionPayload, ok
from app.schemas.reference import ReferenceCreate, ReferenceOut
from app.schemas.script import KeyframeGenerateRequest

router = APIRouter(tags=["references"])


def get_target(
    db: Session, target_type: ReferenceTargetType, target_id: str
) -> tuple[Script | Subshot, Script, Project]:
    if target_type == ReferenceTargetType.SCRIPT:
        target = get_active(db, Script, target_id, "脚本")
        script = target
    else:
        target = get_active(db, Subshot, target_id, "子分镜")
        script = get_active(db, Script, target.script_id, "脚本")
    scene = db.get(Scene, script.scene_id)
    project = get_active(db, Project, scene.project_id, "项目") if scene else None
    if project is None:
        raise not_found("项目", script.id)
    return target, script, project


def _target_data(target: Script | Subshot, db: Session) -> dict:
    if isinstance(target, Script):
        return script_data(target, db)
    return subshot_data(target, db)


def _next_asset_version(
    db: Session, asset_id: str, version_id: str | None
) -> AssetVersion:
    if version_id:
        version = db.get(AssetVersion, version_id)
        if version is None or version.deleted_at is not None:
            raise validation_error("素材版本不存在", assetVersionId=version_id)
        return version
    version = db.scalar(
        select(AssetVersion)
        .where(AssetVersion.asset_id == asset_id, AssetVersion.deleted_at.is_(None))
        .order_by(AssetVersion.version_no.desc())
    )
    if version is None:
        raise validation_error("素材没有可用版本", assetId=asset_id)
    return version


def _reference_with_storage(db: Session, reference: Any) -> dict[str, Any]:
    snapshot = reference_snapshot(reference)
    version_id = snapshot.get("assetVersionId")
    version = db.get(AssetVersion, version_id) if version_id else None
    if version is not None and version.deleted_at is None:
        snapshot["storageKey"] = version.storage_key
        snapshot["mimeType"] = version.mime_type
    return snapshot


def _keyframe_reference_snapshots(
    db: Session,
    *,
    project_id: str,
    script: Script,
    subshot: Subshot,
    reference_ids: list[str],
    raw_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """解析已有引用与素材库临时参考，保证生图链路拿到不可变素材版本。"""

    resolved: list[Any] = []
    for reference_id in reference_ids:
        reference = db.get(Reference, reference_id)
        if reference is None or reference.deleted_at is not None:
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "生图参考引用不存在或已失效",
                details={"referenceId": reference_id},
            )
        belongs = (
            reference.target_type == ReferenceTargetType.SUBSHOT
            and reference.target_id == subshot.id
        ) or (
            reference.target_type == ReferenceTargetType.SCRIPT
            and reference.target_id == script.id
        )
        if not belongs:
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "生图参考不属于当前子分镜或脚本",
                details={"referenceId": reference_id},
            )
        resolved.append(reference)

    for raw in raw_items:
        if not isinstance(raw, dict):
            raise validation_error("references 中每项必须是对象")
        reference_id = raw.get("referenceId") or raw.get("id")
        if reference_id:
            reference = db.get(Reference, str(reference_id))
            if reference is None or reference.deleted_at is not None:
                raise DomainError(
                    ErrorCode.REFERENCE_INVALID,
                    "素材参考不存在或已失效",
                    details={"referenceId": reference_id},
                )
            resolved.append(reference)
            continue

        version_id = raw.get("assetVersionId") or raw.get("versionId")
        asset_id = raw.get("assetId")
        version = db.get(AssetVersion, version_id) if version_id else None
        if version is None and asset_id:
            version = _next_asset_version(db, str(asset_id), None)
        if version is None or version.deleted_at is not None:
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "素材库参考图不存在或已失效",
                details={"assetVersionId": version_id, "assetId": asset_id},
            )
        asset = db.get(Asset, version.asset_id)
        if (
            asset is None
            or asset.deleted_at is not None
            or asset.project_id != project_id
        ):
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "参考素材不属于当前项目",
                details={"assetVersionId": version.id},
            )
        if asset.kind != AssetKind.IMAGE:
            raise validation_error("关键帧生图参考仅支持图片素材")

        raw_role = raw.get("role")
        if raw_role:
            try:
                role = ReferenceRole(str(raw_role))
            except ValueError as exc:
                raise validation_error("参考用途无效", role=raw_role) from exc
        else:
            role = (
                ReferenceRole.CHARACTER
                if "portrait" in (asset.tags or [])
                else ReferenceRole.STYLE
            )
        resolved.append(
            SimpleNamespace(
                id=None,
                target_type=ReferenceTargetType.SCRIPT,
                target_id=script.id,
                asset_id=asset.id,
                asset_version_id=version.id,
                character_id=raw.get("characterId"),
                role=role,
                modality=ReferenceModality.IMAGE,
                alias=raw.get("alias"),
                is_first=False,
                deleted_at=None,
            )
        )

    snapshots: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for reference in resolved:
        snapshot = _reference_with_storage(db, reference)
        key = (
            str(snapshot.get("assetId") or ""),
            str(snapshot.get("assetVersionId") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        snapshots.append(snapshot)
    return snapshots


@router.get("/references", response_model=ApiResponse[dict[str, Any]])
def list_references(
    target_type: ReferenceTargetType | None = Query(default=None),
    target_id: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    asset_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if target_type is not None and target_id:
        target, _script, _project = get_target(db, target_type, target_id)
        if target_type == ReferenceTargetType.SCRIPT:
            sync_script_references(db, target)
        else:
            sync_subshot_references(db, target)
        explicit, effective = target_references(db, target_type, target_id)
        target_revision = target.revision
        target_revisions = {target_id: target_revision}
    elif project_id:
        get_active(db, Project, project_id, "项目")
        sync_project_references(db, project_id)
        scene_ids = list(
            db.scalars(
                select(Scene.id).where(
                    Scene.project_id == project_id, Scene.deleted_at.is_(None)
                )
            ).all()
        )
        scripts = list(
            db.scalars(
                select(Script).where(
                    Script.scene_id.in_(scene_ids), Script.deleted_at.is_(None)
                )
            ).all()
        ) if scene_ids else []
        script_ids = [script.id for script in scripts]
        subshots = list(
            db.scalars(
                select(Subshot).where(
                    Subshot.script_id.in_(script_ids), Subshot.deleted_at.is_(None)
                )
            ).all()
        ) if script_ids else []
        ids_by_type = {
            ReferenceTargetType.SCRIPT: script_ids,
            ReferenceTargetType.SUBSHOT: [item.id for item in subshots],
        }
        explicit = []
        effective = []
        target_revisions = {script.id: script.revision for script in scripts}
        target_revisions.update({item.id: item.revision for item in subshots})
        for ref_type, ids in ids_by_type.items():
            if not ids:
                continue
            rows = list(
                db.scalars(
                    select(Reference)
                    .where(
                        Reference.target_type == ref_type,
                        Reference.target_id.in_(ids),
                        Reference.deleted_at.is_(None),
                    )
                    .order_by(Reference.target_id, Reference.ref_no)
                ).all()
            )
            effective.extend(rows)
            explicit.extend(ref for ref in rows if not is_system_reference(ref))
    elif asset_id:
        rows = list(
            db.scalars(
                select(Reference).where(
                    Reference.asset_id == asset_id, Reference.deleted_at.is_(None)
                )
            ).all()
        )
        explicit = [ref for ref in rows if not is_system_reference(ref)]
        effective = rows
        target_revisions = {}
    else:
        raise validation_error("请提供 targetType+targetId、projectId 或 assetId")

    if asset_id:
        explicit = [ref for ref in explicit if ref.asset_id == asset_id]
        effective = [ref for ref in effective if ref.asset_id == asset_id]

    def serialize(ref: Reference, effective_view: bool) -> dict:
        source = "explicit"
        inherited_from = None
        if effective_view and is_system_reference(ref):
            source = "resolved"
            if ref.target_type == ReferenceTargetType.SUBSHOT:
                inherited_from = "script-or-character"
            elif ref.role == ReferenceRole.KEYFRAME:
                inherited_from = "subshot"
            else:
                inherited_from = "character"
        data = reference_data(ref, source=source)
        data["inheritedFrom"] = inherited_from
        data["targetRevision"] = target_revisions.get(ref.target_id)
        return data

    explicit_data = [serialize(ref, False) for ref in explicit]
    effective_data = [serialize(ref, True) for ref in effective]
    aliases: dict[str, list[dict[str, str]]] = {"image": [], "video": [], "audio": []}
    for ref in effective:
        modality = getattr(ref.modality, "value", ref.modality)
        aliases.setdefault(modality, []).append(
            {"alias": ref.alias, "targetId": ref.target_id, "assetId": ref.asset_id}
        )
    db.commit()
    return ok(
        {
            "explicit": explicit_data,
            "effective": effective_data,
            "items": effective_data,
            "aliases": aliases,
        }
    )


@router.post("/references", response_model=ApiResponse[ReferenceOut])
def create_reference(
    payload: ReferenceCreate,
    db: Session = Depends(get_db),
) -> dict:
    target, script, project = get_target(db, payload.target_type, payload.target_id)
    if payload.revision is not None and target.revision != payload.revision:
        raise revision_conflict(_target_data(target, db))

    asset_id = payload.asset_id
    version = None
    if payload.asset_version_id:
        version = _next_asset_version(db, asset_id or "", payload.asset_version_id)
        asset_id = version.asset_id
    if not asset_id:
        raise validation_error("必须提供 assetId 或 assetVersionId")
    asset = get_active(db, Asset, asset_id, "素材")
    if asset.project_id != project.id:
        raise validation_error("素材不属于当前项目")
    if version is None:
        version = _next_asset_version(db, asset.id, None)
    if version.asset_id != asset.id:
        raise validation_error("素材版本与素材不匹配")

    modality_value = modality_for_asset_kind(asset.kind)
    role = payload.role
    expected_modality = {
        ReferenceRole.MOTION: ReferenceModality.VIDEO.value,
        ReferenceRole.AUDIO: ReferenceModality.AUDIO.value,
    }.get(role, ReferenceModality.IMAGE.value)
    if modality_value != expected_modality:
        raise validation_error(
            "参考用途与素材类型不匹配", role=role.value, assetKind=asset.kind.value
        )
    if payload.character_id:
        character = get_active(db, Character, payload.character_id, "角色")
        if character.project_id != project.id:
            raise validation_error("角色不属于当前项目")

    all_refs = list(
        db.scalars(
            select(Reference).where(
                Reference.target_type == payload.target_type,
                Reference.target_id == target.id,
            )
        ).all()
    )
    same_modality = [
        ref
        for ref in all_refs
        if getattr(ref.modality, "value", ref.modality) == modality_value
    ]
    ref_no, alias = allocate_reference_alias(same_modality, modality_value)

    make_first = False
    if role == ReferenceRole.KEYFRAME and payload.target_type == ReferenceTargetType.SUBSHOT:
        first_exists = any(
            ref.deleted_at is None and ref.is_first and ref.role == ReferenceRole.KEYFRAME
            for ref in all_refs
        )
        make_first = payload.is_first or (
            "is_first" not in payload.model_fields_set and not first_exists
        )
        if make_first:
            now = utcnow()
            for ref in all_refs:
                if ref.deleted_at is None and ref.is_first:
                    db.execute(
                        update(Reference)
                        .where(Reference.id == ref.id)
                        .values(is_first=False, updated_at=now, revision=Reference.revision + 1)
                    )

    reference = Reference(
        target_type=payload.target_type,
        target_id=target.id,
        asset_id=asset.id,
        asset_version_id=version.id,
        character_id=payload.character_id,
        role=role,
        modality=ReferenceModality(modality_value),
        ref_no=ref_no,
        alias=alias,
        is_first=make_first,
    )
    db.add(reference)
    now = utcnow()
    model = Script if payload.target_type == ReferenceTargetType.SCRIPT else Subshot
    if payload.revision is not None:
        result = db.execute(
            update(model)
            .where(
                model.id == target.id,
                model.revision == payload.revision,
                model.deleted_at.is_(None),
            )
            .values(revision=model.revision + 1, updated_at=now)
        )
        if result.rowcount != 1:
            db.rollback()
            latest = get_target(db, payload.target_type, payload.target_id)[0]
            raise revision_conflict(_target_data(latest, db))
    else:
        db.execute(
            update(model)
            .where(model.id == target.id)
            .values(revision=model.revision + 1, updated_at=now)
        )
    db.flush()
    if payload.target_type == ReferenceTargetType.SCRIPT:
        sync_script_references(db, script)
    else:
        sync_subshot_references(db, target)
    db.commit()
    db.refresh(reference)
    latest_target = db.get(model, target.id)
    data = reference_data(reference)
    data["targetRevision"] = latest_target.revision
    return ok(data, "参考已挂载")


def _delete_reference(
    db: Session,
    reference: Reference,
    expected: int,
) -> dict[str, Any]:
    target_type = reference.target_type
    target, script, _project = get_target(db, target_type, reference.target_id)
    target_revision = target.revision
    if expected not in {target_revision, reference.revision}:
        raise revision_conflict(_target_data(target, db))
    if is_system_reference(reference):
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "系统解析引用不能单独删除，请修改其人物或首帧来源",
            status_code=409,
        )

    now = utcnow()
    was_first = bool(reference.is_first)
    was_keyframe = reference.role == ReferenceRole.KEYFRAME
    promoted_id = None
    db.execute(
        update(Reference)
        .where(Reference.id == reference.id, Reference.deleted_at.is_(None))
        .values(
            deleted_at=now,
            is_first=False,
            updated_at=now,
            revision=Reference.revision + 1,
        )
    )
    if was_keyframe and was_first:
        next_frame = db.scalar(
            select(Reference)
            .where(
                Reference.target_type == target_type,
                Reference.target_id == reference.target_id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.deleted_at.is_(None),
                Reference.id != reference.id,
            )
            .order_by(Reference.ref_no)
        )
        if next_frame is not None:
            promoted_id = next_frame.id
            db.execute(
                update(Reference)
                .where(Reference.id == next_frame.id)
                .values(is_first=True, updated_at=now, revision=Reference.revision + 1)
            )

    model = Script if target_type == ReferenceTargetType.SCRIPT else Subshot
    db.execute(
        update(model)
        .where(model.id == target.id)
        .values(revision=model.revision + 1, updated_at=now)
    )
    db.flush()
    if target_type == ReferenceTargetType.SCRIPT:
        sync_script_references(db, script)
    else:
        sync_subshot_references(db, target)
        sync_script_references(db, script)
    db.commit()
    return {
        "id": reference.id,
        "deleted": True,
        "promotedKeyframeId": promoted_id,
        "targetRevision": target_revision + 1,
    }


@router.delete("/references/{reference_id}", response_model=ApiResponse[dict[str, Any]])
def delete_reference(
    reference_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    reference = db.get(Reference, reference_id)
    if reference is None or reference.deleted_at is not None:
        raise not_found("引用", reference_id)
    expected = require_delete_revision(payload, revision)
    return ok(_delete_reference(db, reference, expected), "引用已解绑")


@router.post("/subshots/{subshot_id}/keyframes", response_model=ApiResponse[dict[str, Any]])
def generate_keyframe(
    subshot_id: str,
    payload: KeyframeGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    subshot = get_active(db, Subshot, subshot_id, "子分镜")
    script = get_active(db, Script, subshot.script_id, "脚本")
    fingerprint = request_fingerprint("keyframe.generate", subshot_id, payload)
    key = idempotency_key(request)
    scene = db.get(Scene, script.scene_id)
    project_id = scene.project_id if scene else None
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="keyframe.generate",
        project_id=project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")
    if subshot.revision != payload.revision:
        raise revision_conflict(subshot_data(subshot, db))
    if script.locked:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "脚本已锁定，请先解锁后再生成或覆盖关键帧",
            status_code=409,
        )

    snapshot = subshot_data(subshot, db, script=script)
    reference_snapshots = _keyframe_reference_snapshots(
        db,
        project_id=str(project_id or ""),
        script=script,
        subshot=subshot,
        reference_ids=list(payload.reference_ids),
        raw_items=list(payload.references),
    )
    job_payload: dict[str, Any] = {
        "projectId": project_id,
        "scriptId": script.id,
        "subshotId": subshot.id,
        "objectId": subshot.id,
        "subshot": snapshot,
        "prompt": payload.prompt or subshot.image_prompt,
        "isFirst": payload.is_first,
        "referenceIds": payload.reference_ids,
        "references": reference_snapshots,
        "effectiveReferences": reference_snapshots,
        "count": payload.count,
        "useFixture": payload.use_fixture,
        "params": {
            "isFirst": payload.is_first,
            "count": payload.count,
            "referenceCount": len(reference_snapshots),
            "mode": "reference" if reference_snapshots else "text",
        },
    }
    apply_mock_fault(request, job_payload)
    job, _created = get_or_create_job(
        db,
        job_type="keyframe.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=project_id,
        estimated_points=estimate_for("keyframe.generate", count=payload.count),
        request_fingerprint=fingerprint,
    )
    data = job_data(job)
    data["subshotId"] = subshot.id
    return ok(data, "关键帧生成任务已入队")


@router.delete("/keyframes/{keyframe_id}", response_model=ApiResponse[dict[str, Any]])
def delete_keyframe(
    keyframe_id: str,
    payload: RevisionPayload | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    reference = db.get(Reference, keyframe_id)
    if reference is None or reference.deleted_at is not None:
        reference = db.scalar(
            select(Reference)
            .where(
                Reference.asset_version_id == keyframe_id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.deleted_at.is_(None),
            )
            .order_by(Reference.is_first.desc(), Reference.ref_no)
        )
    if reference is None:
        raise not_found("关键帧", keyframe_id)
    expected = require_delete_revision(payload, revision)
    return ok(_delete_reference(db, reference, expected), "关键帧已删除")
