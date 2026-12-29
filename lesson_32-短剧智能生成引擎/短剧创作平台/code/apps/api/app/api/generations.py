from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.helpers import (
    apply_mock_fault,
    get_active,
    idempotency_key,
    request_fingerprint,
    revision_conflict,
)
from app.api.reference_resolution import sync_script_references
from app.api.scripts import get_script, get_subshot
from app.api.serializers import (
    generation_record_data,
    job_data,
    reference_snapshot,
    script_data,
)
from app.api.deps import get_db
from app.domain.errors import DomainError, validation_error
from app.domain.points import estimate_for
from app.domain.references import (
    dedupe_effective_references,
    validate_prompt_references,
    validate_reference_limits,
)
from app.domain.timeline import ensure_generation_timeline
from app.jobs.service import (
    get_or_create_job,
    hash_request_body,
    replay_existing_job,
)
from app.models.entities import (
    Asset,
    AssetVersion,
    GenerationRecord,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import (
    ErrorCode,
    ReferenceRole,
    ReferenceTargetType,
)
from app.schemas.common import ApiResponse, ok
from app.schemas.script import GenerationRecordOut, VideoGenerateRequest

router = APIRouter(tags=["generation"])


def _project_id_for_script(db: Session, script: Script) -> str:
    scene = db.get(Scene, script.scene_id)
    if scene is None:
        raise validation_error("脚本所属场次不存在")
    return scene.project_id


def _requested_references(
    db: Session, project_id: str, raw_items: list[Any]
) -> list[Any]:
    """解析随生成请求提交的参考；已有引用直接复用，素材版本作为本次临时参考。"""

    result: list[Any] = []
    for raw in raw_items:
        if isinstance(raw, str):
            raw = {"referenceId": raw}
        if not isinstance(raw, dict):
            raise validation_error("references 中每项必须是对象或 ID")
        reference_id = raw.get("referenceId") or raw.get("id")
        if reference_id:
            ref = db.get(Reference, reference_id)
            if ref is None or ref.deleted_at is not None:
                raise DomainError(
                    ErrorCode.REFERENCE_INVALID,
                    "请求包含失效引用",
                    details={"referenceId": reference_id},
                )
            result.append(ref)
            continue

        version_id = raw.get("assetVersionId") or raw.get("versionId")
        asset_id = raw.get("assetId")
        version = None
        if version_id:
            version = db.get(AssetVersion, version_id)
        elif asset_id:
            version = db.scalar(
                select(AssetVersion)
                .where(
                    AssetVersion.asset_id == asset_id,
                    AssetVersion.deleted_at.is_(None),
                )
                .order_by(AssetVersion.version_no.desc())
            )
        if version is None or version.deleted_at is not None:
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "请求包含失效素材版本",
                details={"assetVersionId": version_id, "assetId": asset_id},
            )
        asset = db.get(Asset, version.asset_id)
        if asset is None or asset.deleted_at is not None or asset.project_id != project_id:
            raise DomainError(
                ErrorCode.REFERENCE_INVALID,
                "请求参考素材不属于当前项目",
                details={"assetVersionId": version.id},
            )
        role = raw.get("role") or (
            ReferenceRole.KEYFRAME.value if asset.kind.value == "image" else "motion"
        )
        result.append(
            SimpleNamespace(
                id=None,
                target_type=ReferenceTargetType.SCRIPT,
                target_id=None,
                asset_id=asset.id,
                asset_version_id=version.id,
                character_id=raw.get("characterId"),
                role=role,
                modality=asset.kind.value,
                alias=raw.get("alias"),
                is_first=False,
                deleted_at=None,
            )
        )
    return result


@router.post("/scripts/{script_id}/video", response_model=ApiResponse[dict[str, Any]])
def generate_script_video(
    script_id: str,
    payload: VideoGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    script = get_script(db, script_id)
    project_id = _project_id_for_script(db, script)
    fingerprint = request_fingerprint("video.generate", script_id, payload)
    key = idempotency_key(request)
    existing = replay_existing_job(
        db,
        idempotency_key=key,
        job_type="video.generate",
        project_id=project_id,
        request_fingerprint=fingerprint,
    )
    if existing is not None:
        return ok(job_data(existing), "任务已存在")

    if script.revision != payload.revision:
        raise revision_conflict(script_data(script, db))

    subshots = list(
        db.scalars(
            select(Subshot)
            .where(Subshot.script_id == script.id, Subshot.deleted_at.is_(None))
            .order_by(Subshot.sort_order, Subshot.number)
        ).all()
    )
    timeline = payload.timeline or subshots
    if not timeline:
        raise DomainError(
            ErrorCode.TIMELINE_GAP,
            "脚本还没有子分镜，不能生成视频",
            details={"reason": "EMPTY_TIMELINE"},
        )
    target_duration = (
        payload.target_duration
        if payload.target_duration is not None
        else script.target_duration
    )
    total_duration = ensure_generation_timeline(
        timeline, target_duration=target_duration
    )

    sync_script_references(db, script)
    effective = list(
        db.scalars(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SCRIPT,
                Reference.target_id == script.id,
                Reference.deleted_at.is_(None),
            )
        ).all()
    )
    effective = list(dedupe_effective_references(effective))

    raw_references = [
        *payload.references,
        *[{"referenceId": item} for item in payload.reference_ids],
    ]
    requested = _requested_references(db, project_id, raw_references)

    # 同一素材在同一脚本上只占一个名额；额外显式请求也参与上限校验。
    asset_modalities: dict[str, set[str]] = {"image": set(), "video": set(), "audio": set()}
    for ref in [*effective, *requested]:
        modality = getattr(ref.modality, "value", ref.modality)
        asset_modalities.setdefault(modality, set()).add(ref.asset_id)
    counts = {modality: len(items) for modality, items in asset_modalities.items()}
    validate_reference_limits(counts)

    prompt = payload.prompt if payload.prompt is not None else script.content
    negative_prompt = (
        payload.negative_prompt
        if payload.negative_prompt is not None
        else script.negative_prompt or ""
    )
    valid_aliases = [ref.alias for ref in effective if getattr(ref, "alias", None)]
    valid_aliases.extend(
        ref.alias for ref in requested if getattr(ref, "alias", None)
    )
    validate_prompt_references(f"{prompt or ''}\n{negative_prompt or ''}", valid_aliases)

    character_ids = set(script.character_ids or [])
    for subshot in subshots:
        if subshot.character_ids is not None:
            character_ids.update(subshot.character_ids)
    referenced_character_ids = {
        ref.character_id
        for ref in effective
        if ref.role == ReferenceRole.CHARACTER and ref.character_id
    }
    missing_character_ids = sorted(character_ids - referenced_character_ids)

    first_refs = db.scalars(
        select(Reference).where(
            Reference.target_type == ReferenceTargetType.SUBSHOT,
            Reference.target_id.in_([item.id for item in subshots]),
            Reference.role == ReferenceRole.KEYFRAME,
            Reference.is_first.is_(True),
            Reference.deleted_at.is_(None),
        )
    ).all()
    first_subshot_ids = {ref.target_id for ref in first_refs}
    missing_first_frames = [
        item.id for item in subshots if item.id not in first_subshot_ids
    ]

    warnings: list[str] = []
    warning_details: dict[str, Any] = {}
    if not character_ids:
        warnings.append("脚本尚未配置人物参考")
    elif missing_character_ids:
        warnings.append("部分出场人物缺少有效定妆参考")
        warning_details["missingCharacterIds"] = missing_character_ids
    if payload.use_subshot_first_frames and missing_first_frames:
        warnings.append("部分子分镜缺少首帧，将使用文字参考生成")
        warning_details["missingFirstFrameSubshotIds"] = missing_first_frames

    reference_snapshots = []
    for ref in [*effective, *requested]:
        snapshot = reference_snapshot(ref)
        version_id = snapshot.get("assetVersionId")
        version = db.get(AssetVersion, version_id) if version_id else None
        if version is not None and version.deleted_at is None:
            # Provider 在 live 模式下可从受控存储读取不可变原件，避免保存外部临时 URL。
            snapshot["storageKey"] = version.storage_key
            snapshot["mimeType"] = version.mime_type
        reference_snapshots.append(snapshot)
    job_payload: dict[str, Any] = {
        "projectId": project_id,
        "scriptId": script.id,
        "sceneId": script.scene_id,
        "objectId": script.id,
        "input": prompt,
        "prompt": prompt,
        "negativePrompt": negative_prompt,
        "timeline": [
            item if isinstance(item, dict) else {
                "subshotId": item.id,
                "number": item.number,
                "start": item.start,
                "end": item.end,
                "duration": item.duration,
                "description": item.description,
                "imagePrompt": item.image_prompt,
                "dialogueType": item.dialogue_type.value,
                "dialogue": item.dialogue,
                "characterIds": item.character_ids,
                "shotSize": item.shot_size,
                "cameraAngle": item.camera_angle,
                "cameraMove": item.camera_move,
                "shotType": item.shot_type,
            }
            for item in timeline
        ],
        "targetDuration": target_duration,
        "totalDuration": total_duration,
        "useSubshotFirstFrames": payload.use_subshot_first_frames,
        "references": reference_snapshots,
        "effectiveReferences": reference_snapshots,
        "warnings": warnings,
        "warningDetails": warning_details,
        "model": payload.model,
        "resolution": payload.resolution,
        "aspectRatio": payload.aspect_ratio,
        "seed": payload.seed,
        "useFixture": payload.use_fixture,
        "params": {
            "targetDuration": target_duration,
            "resolution": payload.resolution,
            "aspectRatio": payload.aspect_ratio,
            "seed": payload.seed,
            "useFixture": payload.use_fixture,
        },
    }
    apply_mock_fault(request, job_payload)
    request_hash = hash_request_body(fingerprint)
    job, created = get_or_create_job(
        db,
        job_type="video.generate",
        payload=job_payload,
        idempotency_key=key,
        project_id=project_id,
        estimated_points=estimate_for("video.generate"),
        request_fingerprint=fingerprint,
        commit=False,
    )
    if created:
        record = GenerationRecord(
            project_id=project_id,
            script_id=script.id,
            job_id=job.id,
            task_type="video.generate",
            input_hash=request_hash,
            input_snapshot=job_payload,
            effective_references=reference_snapshots,
            params=job_payload["params"],
            warnings=warnings,
            estimated_points=job.estimated_points,
            result={"state": job.state.value},
        )
        db.add(record)
    db.commit()
    return ok(job_data(job), "视频生成任务已入队；时间轴与引用校验通过")


@router.get(
    "/scripts/{script_id}/generation-records",
    response_model=ApiResponse[list[GenerationRecordOut]],
)
def list_script_generation_records(
    script_id: str, db: Session = Depends(get_db)
) -> dict:
    script = get_script(db, script_id)
    records = list(
        db.scalars(
            select(GenerationRecord)
            .where(
                GenerationRecord.script_id == script.id,
                GenerationRecord.deleted_at.is_(None),
            )
            .order_by(GenerationRecord.created_at.desc())
        ).all()
    )
    return ok([generation_record_data(record) for record in records])


@router.get(
    "/subshots/{subshot_id}/generation-records",
    response_model=ApiResponse[list[GenerationRecordOut]],
)
def list_subshot_generation_records(
    subshot_id: str, db: Session = Depends(get_db)
) -> dict:
    subshot = get_subshot(db, subshot_id)
    records = list(
        db.scalars(
            select(GenerationRecord)
            .where(
                GenerationRecord.subshot_id == subshot.id,
                GenerationRecord.deleted_at.is_(None),
            )
            .order_by(GenerationRecord.created_at.desc())
        ).all()
    )
    return ok([generation_record_data(record) for record in records])
