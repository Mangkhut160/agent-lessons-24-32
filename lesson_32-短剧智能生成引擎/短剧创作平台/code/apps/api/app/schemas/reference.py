from datetime import datetime
from typing import Any

from pydantic import AliasChoices, Field

from app.models.enums import ReferenceModality, ReferenceRole, ReferenceTargetType
from app.schemas.common import APIModel, RevisionPayload


class ReferenceCreate(APIModel):
    target_type: ReferenceTargetType
    target_id: str
    revision: int = Field(
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )
    asset_id: str | None = None
    asset_version_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("assetVersionId", "versionId"),
    )
    role: ReferenceRole
    character_id: str | None = None
    is_first: bool = False


class ReferenceDelete(RevisionPayload):
    pass


class ReferenceOut(APIModel):
    id: str
    target_type: ReferenceTargetType
    target_id: str
    asset_id: str
    asset_version_id: str
    character_id: str | None
    role: ReferenceRole
    modality: ReferenceModality
    ref_no: int
    alias: str
    is_first: bool
    revision: int
    source: str = "explicit"
    inherited_from: str | None = None
    target_revision: int | None = None
    created_at: datetime
    updated_at: datetime


class ReferenceListOut(APIModel):
    explicit: list[ReferenceOut]
    effective: list[ReferenceOut]
    items: list[ReferenceOut] = Field(default_factory=list)
    aliases: dict[str, Any] = Field(default_factory=dict)


class AssetReferenceOut(APIModel):
    reference_id: str | None = None
    target_type: str
    target_id: str
    target_name: str = ""
    scene_id: str | None = None
    scene_title: str = ""
    script_id: str | None = None
    subshot_id: str | None = None
    character_id: str | None = None
    role: str | None = None
    alias: str | None = None
    source: str = "explicit"
    asset_id: str
    asset_version_id: str
