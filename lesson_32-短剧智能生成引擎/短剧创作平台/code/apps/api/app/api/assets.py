import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.asset_usage import AssetUsageIndex
from app.api.helpers import cas_update, get_active, revision_conflict
from app.api.reference_resolution import sync_project_references
from app.api.serializers import asset_data
from app.config import get_settings
from app.api.deps import get_db
from app.domain.errors import DomainError, not_found, validation_error
from app.models.base import utcnow
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    CharacterVariant,
    Project,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import AssetKind, ErrorCode, ReferenceRole
from app.providers.storage import store_media
from app.schemas.asset import AssetDeleteRequest, AssetOut
from app.schemas.common import ApiResponse, ok

router = APIRouter(tags=["assets"])

MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def get_asset(db: Session, asset_id: str) -> Asset:
    return get_active(db, Asset, asset_id, "素材")


def _usage(db: Session, project_id: str, *, sync: bool = True) -> AssetUsageIndex:
    if sync:
        sync_project_references(db, project_id)
        db.flush()
    return AssetUsageIndex(db, project_id)


@router.get("/projects/{project_id}/assets", response_model=ApiResponse[list[AssetOut]])
def list_assets(
    project_id: str,
    response: Response,
    kind: AssetKind | None = Query(default=None),
    group: str | None = Query(default=None),
    source: str | None = Query(default=None),
    q: str | None = Query(default=None),
    character_id: str | None = Query(default=None),
    referenced: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    get_active(db, Project, project_id, "项目")
    usage = _usage(db, project_id)
    rows = list(
        db.scalars(
            select(Asset)
            .where(Asset.project_id == project_id, Asset.deleted_at.is_(None))
            .order_by(Asset.created_at.desc())
        ).all()
    )
    items = []
    needle = (q or "").strip().lower()
    for asset in rows:
        if kind is not None and asset.kind != kind:
            continue
        if source and asset.source != source:
            continue
        if character_id and f"character:{character_id}" not in (asset.tags or []):
            continue
        data = asset_data(asset, db, reference_count=usage.count(asset.id), include_versions=False)
        if group and group not in {"all", ""} and data["group"] != group:
            continue
        if referenced is True and data["referenceCount"] <= 0:
            continue
        if referenced is False and data["referenceCount"] > 0:
            continue
        if needle:
            haystack = " ".join(
                [asset.original_name or "", asset.description, " ".join(asset.tags or [])]
            ).lower()
            if needle not in haystack:
                continue
        items.append(data)

    total = len(items)
    response.headers["X-Total-Count"] = str(total)
    page = items[offset : offset + limit]
    db.commit()
    return ok(page)


@router.get("/assets/{asset_id}", response_model=ApiResponse[AssetOut])
def get_asset_detail(asset_id: str, db: Session = Depends(get_db)) -> dict:
    asset = get_asset(db, asset_id)
    usage = _usage(db, asset.project_id)
    data = asset_data(asset, db, reference_count=usage.count(asset.id))
    data["references"] = usage.references(asset.id)
    db.commit()
    return ok(data)


@router.get("/assets/{asset_id}/references", response_model=ApiResponse[list[dict[str, Any]]])
def get_asset_references(asset_id: str, db: Session = Depends(get_db)) -> dict:
    asset = get_asset(db, asset_id)
    usage = _usage(db, asset.project_id)
    data = usage.references(asset.id)
    db.commit()
    return ok(data)


@router.delete("/assets/{asset_id}", response_model=ApiResponse[dict[str, Any]])
def delete_asset(
    asset_id: str,
    payload: AssetDeleteRequest | None = Body(default=None),
    revision: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    asset = get_asset(db, asset_id)
    expected = payload.revision if payload else revision
    if expected is None:
        raise validation_error("删除素材必须携带当前 revision")
    if asset.revision != expected:
        raise revision_conflict(asset_data(asset, db))
    usage = _usage(db, asset.project_id)
    references = usage.references(asset.id)
    unbind = bool(payload and (payload.unbind or payload.force))
    if references and not unbind:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "素材仍被有效引用，请先解绑或确认强制解绑",
            status_code=409,
            details={"references": references, "referenceCount": len(references)},
            current=asset_data(asset, db, reference_count=len(references)),
        )

    now = utcnow()
    version_ids = list(
        db.scalars(
            select(AssetVersion.id).where(AssetVersion.asset_id == asset.id)
        ).all()
    )
    first_targets = list(
        db.scalars(
            select(Reference).where(
                Reference.asset_id == asset.id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.is_first.is_(True),
                Reference.deleted_at.is_(None),
            )
        ).all()
    )
    if references:
        db.execute(
            update(Reference)
            .where(Reference.asset_id == asset.id, Reference.deleted_at.is_(None))
            .values(deleted_at=now, is_first=False, updated_at=now, revision=Reference.revision + 1)
        )
    for ref in first_targets:
        next_frame = db.scalar(
            select(Reference).where(
                Reference.target_type == ref.target_type,
                Reference.target_id == ref.target_id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.deleted_at.is_(None),
                Reference.asset_id != asset.id,
            ).order_by(Reference.ref_no)
        )
        if next_frame is not None:
            db.execute(
                update(Reference)
                .where(Reference.id == next_frame.id)
                .values(is_first=True, updated_at=now, revision=Reference.revision + 1)
            )

    if version_ids:
        db.execute(
            update(Character)
            .where(Character.current_version_id.in_(version_ids))
            .values(current_version_id=None, revision=Character.revision + 1, updated_at=now)
        )
        db.execute(
            update(CharacterVariant)
            .where(CharacterVariant.current_version_id.in_(version_ids))
            .values(current_version_id=None, revision=CharacterVariant.revision + 1, updated_at=now)
        )
        scripts = list(
            db.scalars(
                select(Script).where(Script.current_video_version_id.in_(version_ids))
            ).all()
        )
        if scripts:
            db.execute(
                update(Script)
                .where(Script.id.in_([script.id for script in scripts]))
                .values(
                    current_video_version_id=None,
                    revision=Script.revision + 1,
                    updated_at=now,
                )
            )
        db.execute(
            update(AssetVersion)
            .where(AssetVersion.asset_id == asset.id, AssetVersion.deleted_at.is_(None))
            .values(deleted_at=now, updated_at=now, revision=AssetVersion.revision + 1)
        )

    cas_update(
        db,
        Asset,
        asset,
        expected,
        {"deleted_at": now},
        lambda item: asset_data(item, db),
    )
    db.commit()
    return ok(
        {
            "id": asset_id,
            "deleted": True,
            "unboundReferenceCount": len(references) if unbind else 0,
        },
        "素材已删除",
    )


def _kind_from_upload(filename: str | None, content_type: str | None) -> AssetKind:
    content_type = (content_type or "").lower()
    suffix = Path(filename or "").suffix.lower()
    if content_type.startswith("image/") or suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        return AssetKind.IMAGE
    if content_type.startswith("video/") or suffix in {".mp4", ".mov", ".m4v", ".webm"}:
        return AssetKind.VIDEO
    if content_type.startswith("audio/") or suffix in {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}:
        return AssetKind.AUDIO
    raise validation_error("仅支持图片、视频或音频素材")


def _parse_tags(tags: str | None) -> list[str]:
    if not tags:
        return []
    try:
        value = json.loads(tags)
        if isinstance(value, list):
            return [str(item) for item in value]
    except json.JSONDecodeError:
        pass
    return [item.strip() for item in tags.split(",") if item.strip()]


@router.post("/assets/upload", response_model=ApiResponse[AssetOut])
async def upload_asset(
    project_id: str = Form(alias="projectId"),
    character_id: str | None = Form(default=None, alias="characterId"),
    file: UploadFile = File(...),
    description: str = Form(default=""),
    tags: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> dict:
    get_active(db, Project, project_id, "项目")
    kind = _kind_from_upload(file.filename, file.content_type)
    character: Character | None = None
    if character_id:
        character = get_active(db, Character, character_id, "角色")
        if character.project_id != project_id:
            raise validation_error("角色不属于当前项目")
        if kind != AssetKind.IMAGE:
            raise validation_error("角色定妆素材仅支持图片")
    settings = get_settings()
    storage_dir = settings.ensure_storage_dir()
    suffix = Path(file.filename or "").suffix
    if not suffix:
        suffix = {
            AssetKind.IMAGE: ".png",
            AssetKind.VIDEO: ".mp4",
            AssetKind.AUDIO: ".mp3",
        }[kind]
    temporary_path: Path | None = None
    size = 0
    try:
        with tempfile.NamedTemporaryFile(
            delete=False, dir=storage_dir, suffix=suffix
        ) as temporary:
            temporary_path = Path(temporary.name)
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise DomainError(
                        ErrorCode.VALIDATION_ERROR,
                        "素材不能超过 100MB",
                        status_code=413,
                    )
                temporary.write(chunk)
        if size == 0:
            raise validation_error("上传文件为空")

        artifact = store_media(
            temporary_path,
            storage_dir,
            kind.value,
            original_name=file.filename,
        )
    except DomainError:
        raise
    except Exception as exc:
        raise validation_error(f"素材处理失败: {exc}") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        await file.close()

    parsed_tags = _parse_tags(tags)
    existing_portrait: Asset | None = None
    if character is not None:
        existing_portrait = db.scalar(
            select(Asset)
            .where(
                Asset.project_id == project_id,
                Asset.kind == AssetKind.IMAGE,
                Asset.deleted_at.is_(None),
                Asset.tags.like('%"portrait"%'),
                Asset.tags.like(f'%"character:{character.id}"%'),
            )
            .order_by(Asset.created_at)
            .limit(1)
        )

    now = utcnow()
    if existing_portrait is not None:
        asset = existing_portrait
        asset.original_name = asset.original_name or file.filename
        asset.description = description or asset.description
        asset.tags = list(
            dict.fromkeys(
                [
                    *(asset.tags or []),
                    *parsed_tags,
                    "portrait",
                    f"character:{character.id}",
                ]
            )
        )
        asset.updated_at = now
        asset.revision += 1
    else:
        if character is not None:
            parsed_tags = list(
                dict.fromkeys(
                    [*parsed_tags, "portrait", f"character:{character.id}"]
                )
            )
        asset = Asset(
            project_id=project_id,
            kind=kind,
            source="uploaded",
            original_name=file.filename,
            description=description,
            tags=parsed_tags,
        )
        db.add(asset)
    db.flush()
    next_version_no = (
        db.scalar(
            select(func.max(AssetVersion.version_no)).where(
                AssetVersion.asset_id == asset.id
            )
        )
        or 0
    ) + 1
    version = AssetVersion(
        asset_id=asset.id,
        version_no=next_version_no,
        storage_key=artifact.storage_key,
        thumbnail_key=artifact.thumbnail_key,
        mime_type=artifact.mime_type,
        width=artifact.width,
        height=artifact.height,
        duration=artifact.duration,
        size_bytes=artifact.size_bytes,
        checksum=artifact.checksum,
        provider_response_digest=artifact.provider_response_digest,
        provider_metadata=artifact.metadata,
    )
    db.add(version)
    db.commit()
    db.refresh(asset)
    data = asset_data(asset, db, reference_count=0)
    return ok(data, "素材已上传")


def _resolve_storage_path(version: AssetVersion, thumbnail: bool) -> Path:
    settings = get_settings()
    root = Path(settings.storage_dir).resolve()
    key = version.thumbnail_key if thumbnail else version.storage_key
    if thumbnail and not key:
        raise not_found("缩略图", version.id)
    path = (root / key).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise not_found("媒体文件", version.id)
    return path


@router.get("/asset-versions/{version_id}/content")
def get_asset_version_content(version_id: str, db: Session = Depends(get_db)) -> FileResponse:
    version = db.get(AssetVersion, version_id)
    if version is None or version.deleted_at is not None:
        raise not_found("素材版本", version_id)
    path = _resolve_storage_path(version, thumbnail=False)
    return FileResponse(path, media_type=version.mime_type or "application/octet-stream")


@router.get("/asset-versions/{version_id}/thumbnail")
def get_asset_version_thumbnail(version_id: str, db: Session = Depends(get_db)) -> FileResponse:
    version = db.get(AssetVersion, version_id)
    if version is None or version.deleted_at is not None:
        raise not_found("素材版本", version_id)
    path = _resolve_storage_path(version, thumbnail=True)
    return FileResponse(path, media_type="image/webp")
