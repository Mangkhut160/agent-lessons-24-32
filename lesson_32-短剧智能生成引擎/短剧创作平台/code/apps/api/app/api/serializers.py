from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.timeline import analyze_timeline
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    CharacterVariant,
    GenerationRecord,
    Job,
    Project,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import ReferenceRole, ReferenceTargetType
from app.schemas.asset import AssetOut, AssetVersionOut
from app.schemas.character import CharacterOut
from app.schemas.job import JobOut
from app.schemas.project import ProjectOut
from app.schemas.reference import ReferenceOut
from app.schemas.scene import SceneOut
from app.schemas.script import GenerationRecordOut, ScriptOut, SubshotOut

SchemaT = TypeVar("SchemaT", bound=BaseModel)


def dump(schema: type[SchemaT], obj: object) -> dict:
    return schema.model_validate(obj).model_dump(mode="json", by_alias=True)


def _timeline_issue_data(issue: Any, subshots: list[Subshot]) -> dict[str, Any]:
    data = {
        "code": issue.code,
        "message": issue.message,
        "start": issue.start,
        "end": issue.end,
        "subshotId": None,
        "index": None,
    }
    # 领域报告只携带时间值；在序列化层定位到具体子分镜，便于前端高亮一行。
    candidates = subshots
    if issue.code == "GAP":
        candidates = [item for item in subshots if abs(item.start - (issue.end or 0)) < 1e-6]
    elif issue.start is not None:
        candidates = [
            item
            for item in subshots
            if abs(item.start - issue.start) < 1e-6
            or abs(item.end - issue.end) < 1e-6
        ]
    if candidates:
        item = candidates[0]
        data["subshotId"] = item.id
        data["index"] = item.sort_order
    return data


def _script_timeline(script: Script, subshots: list[Subshot]) -> tuple[list[dict], list[str]]:
    report = analyze_timeline(subshots, target_duration=script.target_duration)
    issues = [_timeline_issue_data(issue, subshots) for issue in report.issues]
    # 相同提示可能由多个区间触发，返回给前端的 warnings 保持去重且稳定。
    warnings = list(dict.fromkeys(issue["message"] for issue in issues))
    return issues, warnings


def project_data(project: Project, db: Session | None = None) -> dict:
    data = dump(ProjectOut, project)
    if db is None:
        return data

    scene_rows = db.scalars(
        select(Scene).where(Scene.project_id == project.id, Scene.deleted_at.is_(None))
    ).all()
    scene_ids = [scene.id for scene in scene_rows]
    data["sceneCount"] = len(scene_rows)
    if not scene_ids:
        data["scriptCount"] = 0
        data["scriptDoneCount"] = 0
        data["pointsSpent"] = _project_points_spent(db, project.id)
        return data

    scripts = db.scalars(
        select(Script).where(Script.scene_id.in_(scene_ids), Script.deleted_at.is_(None))
    ).all()
    data["scriptCount"] = len(scripts)
    data["scriptDoneCount"] = sum(1 for script in scripts if script.current_video_version_id)
    data["pointsSpent"] = _project_points_spent(db, project.id)

    # 封面取最早场景、最早脚本、最早子分镜上的首帧，而不是随机素材。
    scene_order = {scene.id: (scene.sort_order, scene.number) for scene in scene_rows}
    script_order = {
        script.id: (
            scene_order.get(script.scene_id, (0, 0)),
            script.sort_order,
            script.number,
        )
        for script in scripts
    }
    script_ids = [script.id for script in scripts]
    if not script_ids:
        return data
    subshots = db.scalars(
        select(Subshot).where(
            Subshot.script_id.in_(script_ids), Subshot.deleted_at.is_(None)
        )
    ).all()
    subshot_map = {subshot.id: subshot for subshot in subshots}
    if not subshot_map:
        return data
    first_refs = db.scalars(
        select(Reference).where(
            Reference.target_type == ReferenceTargetType.SUBSHOT,
            Reference.target_id.in_(list(subshot_map)),
            Reference.role == ReferenceRole.KEYFRAME,
            Reference.is_first.is_(True),
            Reference.deleted_at.is_(None),
        )
    ).all()
    if first_refs:
        def cover_key(ref: Reference) -> tuple:
            subshot = subshot_map[ref.target_id]
            return (
                script_order.get(subshot.script_id, ((0, 0), 0, 0)),
                subshot.sort_order,
                ref.ref_no,
            )

        cover = sorted(first_refs, key=cover_key)[0]
        data["coverAssetVersionId"] = cover.asset_version_id
    return data


def _project_points_spent(db: Session, project_id: str) -> int:
    value = db.scalar(
        select(func.coalesce(func.sum(GenerationRecord.actual_points), 0)).where(
            GenerationRecord.project_id == project_id,
            GenerationRecord.deleted_at.is_(None),
            GenerationRecord.actual_points.is_not(None),
        )
    )
    return int(value or 0)


def scene_data(scene: Scene) -> dict:
    return dump(SceneOut, scene)


def script_data(
    script: Script,
    db: Session | None = None,
    subshots: list[Subshot] | None = None,
) -> dict:
    data = dump(ScriptOut, script)
    if subshots is None and db is not None:
        subshots = list(
            db.scalars(
                select(Subshot)
                .where(Subshot.script_id == script.id, Subshot.deleted_at.is_(None))
                .order_by(Subshot.sort_order, Subshot.number, Subshot.created_at)
            ).all()
        )
    subshots = subshots or []
    issues, warnings = _script_timeline(script, subshots)
    data["subshotCount"] = len(subshots)
    data["timelineIssues"] = issues
    data["warnings"] = warnings
    return data


def subshot_data(
    subshot: Subshot,
    db: Session | None = None,
    *,
    siblings: list[Subshot] | None = None,
    script: Script | None = None,
    first_frame: Reference | None = None,
) -> dict:
    data = dump(SubshotOut, subshot)
    if siblings is None and db is not None:
        siblings = list(
            db.scalars(
                select(Subshot).where(
                    Subshot.script_id == subshot.script_id,
                    Subshot.deleted_at.is_(None),
                )
            ).all()
        )
    siblings = siblings or [subshot]
    if script is None and db is not None:
        script = db.get(Script, subshot.script_id)
    target_duration = script.target_duration if script is not None else None
    report = analyze_timeline(siblings, target_duration=target_duration)
    all_issues = [_timeline_issue_data(issue, siblings) for issue in report.issues]
    issues = [
        issue
        for issue in all_issues
        if issue.get("subshotId") in {None, subshot.id}
        or (issue.get("code") == "DURATION_MISMATCH" and issue.get("subshotId") == subshot.id)
    ]
    data["timelineIssues"] = issues
    data["warnings"] = list(dict.fromkeys(issue["message"] for issue in issues))

    if first_frame is None and db is not None:
        first_frame = db.scalar(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SUBSHOT,
                Reference.target_id == subshot.id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.is_first.is_(True),
                Reference.deleted_at.is_(None),
            )
        )
    if first_frame is not None:
        data["firstFrameId"] = first_frame.id
        data["firstFrameVersionId"] = first_frame.asset_version_id
    if script is not None:
        data["scriptRevision"] = script.revision
        data["scriptTotalDuration"] = script.total_duration
    return data


def character_data(
    character: Character,
    db: Session | None = None,
    *,
    stats: dict[str, Any] | None = None,
) -> dict:
    data = dump(CharacterOut, character)
    if stats:
        data.update(stats)

    variants = list(character.variants or [])
    if db is not None:
        variants = list(
            db.scalars(
                select(CharacterVariant)
                .where(
                    CharacterVariant.character_id == character.id,
                    CharacterVariant.deleted_at.is_(None),
                )
                .order_by(CharacterVariant.sort_order, CharacterVariant.created_at)
            ).all()
        )
    data["variants"] = [
        dump(CharacterVariantOut, variant) for variant in variants if variant.deleted_at is None
    ]

    current_version = None
    if character.current_version_id and db is not None:
        current_version = db.get(AssetVersion, character.current_version_id)
    portrait_versions: list[AssetVersion] = []
    portrait_asset: Asset | None = None
    if current_version is not None and db is not None:
        portrait_asset = db.get(Asset, current_version.asset_id)
        if portrait_asset is not None:
            portrait_versions = list(
                db.scalars(
                    select(AssetVersion)
                    .where(
                        AssetVersion.asset_id == portrait_asset.id,
                        AssetVersion.deleted_at.is_(None),
                    )
                    .order_by(AssetVersion.version_no.desc())
                ).all()
            )
    elif db is not None:
        # 首次生成尚未选中当前图时，仍返回该角色最近的定妆版本栈供选择。
        portrait_asset = db.scalar(
            select(Asset)
            .where(
                Asset.project_id == character.project_id,
                Asset.deleted_at.is_(None),
                Asset.tags.like(f'%"character:{character.id}"%'),
            )
            .order_by(Asset.created_at.desc())
        )
        if portrait_asset is not None:
            portrait_versions = list(
                db.scalars(
                    select(AssetVersion)
                    .where(
                        AssetVersion.asset_id == portrait_asset.id,
                        AssetVersion.deleted_at.is_(None),
                    )
                    .order_by(AssetVersion.version_no.desc())
                ).all()
            )

    data["portraitAssetId"] = portrait_asset.id if portrait_asset is not None else None
    data["portraitVersions"] = [
        dump(AssetVersionOut, version) for version in portrait_versions
    ]
    thumbnail = next(
        (version for version in portrait_versions if version.thumbnail_key),
        current_version if current_version and current_version.thumbnail_key else None,
    )
    if thumbnail is not None:
        data["thumbnailVersionId"] = thumbnail.id
        data["thumbnailUrl"] = f"/asset-versions/{thumbnail.id}/thumbnail"
    return data


def reference_snapshot(reference: Any) -> dict[str, Any]:
    def value(name: str, default: Any = None) -> Any:
        if isinstance(reference, dict):
            return reference.get(name, default)
        return getattr(reference, name, default)

    return {
        "referenceId": value("id") or value("reference_id"),
        "targetType": getattr(value("target_type"), "value", value("target_type")),
        "targetId": value("target_id"),
        "assetId": value("asset_id"),
        "assetVersionId": value("asset_version_id"),
        "characterId": value("character_id"),
        "role": getattr(value("role"), "value", value("role")),
        "modality": getattr(value("modality"), "value", value("modality")),
        "alias": value("alias"),
        "isFirst": value("is_first", False),
    }


def reference_data(reference: Reference, *, source: str = "explicit") -> dict:
    data = dump(ReferenceOut, reference)
    data["source"] = source
    return data


def asset_data(
    asset: Asset,
    db: Session | None = None,
    *,
    reference_count: int = 0,
    include_versions: bool = True,
) -> dict:
    data = dump(AssetOut, asset)
    versions = list(asset.versions or [])
    if db is not None:
        versions = list(
            db.scalars(
                select(AssetVersion)
                .where(AssetVersion.asset_id == asset.id, AssetVersion.deleted_at.is_(None))
                .order_by(AssetVersion.version_no.desc())
            ).all()
        )
    versions = [version for version in versions if version.deleted_at is None]
    data["referenceCount"] = reference_count
    data["versionCount"] = len(versions)
    if include_versions:
        data["versions"] = [dump(AssetVersionOut, version) for version in versions]
    else:
        data["versions"] = []

    group = "other"
    tags = set(asset.tags or [])
    if asset.kind.value == "image" and "portrait" in tags:
        group = "portrait"
    elif asset.kind.value == "image" and "keyframe" in tags:
        group = "keyframe"
    elif asset.kind.value == "video":
        group = "video"
    elif asset.kind.value == "audio":
        group = "audio"
    elif asset.source == "uploaded":
        group = "upload"
    data["group"] = group

    current = next((version for version in versions if version.thumbnail_key), None)
    if current is None and versions:
        current = versions[0]
    if current is not None:
        data["currentVersionId"] = current.id
        if current.thumbnail_key:
            data["thumbnailVersionId"] = current.id
            data["thumbnailUrl"] = f"/asset-versions/{current.id}/thumbnail"
    return data


def generation_record_data(record: GenerationRecord) -> dict:
    return dump(GenerationRecordOut, record)


def job_data(job: Job) -> dict:
    data = dump(JobOut, job)
    result = job.result or {}
    payload = job.payload or {}
    warnings = result.get("warnings") or payload.get("warnings") or []
    if isinstance(warnings, str):
        warnings = [warnings]
    data["warnings"] = list(warnings)
    data["voidedSubshotCount"] = result.get(
        "voidedSubshotCount", payload.get("voidedSubshotCount")
    )
    data["impact"] = result.get("impact") or payload.get("impact")
    return data
