from datetime import datetime
from typing import Any

from pydantic import Field

from app.models.enums import AssetKind
from app.schemas.common import APIModel, RevisionPayload


class AssetVersionOut(APIModel):
    id: str
    asset_id: str
    version_no: int
    storage_key: str
    thumbnail_key: str | None
    mime_type: str | None
    width: int | None
    height: int | None
    duration: float | None
    size_bytes: int | None
    checksum: str | None
    provider_metadata: dict[str, Any]
    generation_record_id: str | None
    revision: int
    created_at: datetime
    updated_at: datetime


class AssetOut(APIModel):
    id: str
    project_id: str
    kind: AssetKind
    source: str
    original_name: str | None
    description: str
    tags: list[str]
    revision: int
    group: str = "other"
    reference_count: int = 0
    version_count: int = 0
    current_version_id: str | None = None
    thumbnail_version_id: str | None = None
    thumbnail_url: str | None = None
    versions: list[AssetVersionOut] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AssetDeleteRequest(RevisionPayload):
    unbind: bool = False
    force: bool = False
