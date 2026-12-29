from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, Field

from app.models.enums import CharacterStatus
from app.schemas.common import APIModel, RevisionPayload


class CharacterPatch(RevisionPayload):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    aliases: list[str] | None = None
    description: str | None = None
    status: CharacterStatus | None = None


class PortraitGenerateRequest(RevisionPayload):
    prompt: str | None = None
    use_fixture: bool = False


class CurrentPortraitRequest(RevisionPayload):
    asset_version_id: str = Field(
        validation_alias=AliasChoices("assetVersionId", "versionId", "portraitVersionId")
    )
    replacement_mode: Literal["newOnly", "markStale"] = Field(
        default="markStale",
        validation_alias=AliasChoices("replacementMode", "replacement_mode"),
    )


class CharacterVariantRequest(APIModel):
    id: str | None = None
    revision: int | None = Field(default=None, ge=1)
    name: str = Field(default="", max_length=200)
    description: str = ""
    current_version_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("currentVersionId", "assetVersionId", "versionId"),
    )


class CharacterSyncRequest(APIModel):
    revision: int | None = Field(
        default=None,
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )


class CharacterVariantOut(APIModel):
    id: str
    character_id: str
    name: str
    description: str
    sort_order: int
    current_version_id: str | None
    revision: int
    created_at: datetime
    updated_at: datetime


class CharacterAppearanceOut(APIModel):
    scene_id: str
    scene_number: int
    scene_title: str
    subshot_count: int


class CharacterOut(APIModel):
    id: str
    project_id: str
    name: str
    aliases: list[str]
    description: str
    appearance_order: int
    status: CharacterStatus
    current_version_id: str | None
    revision: int
    scene_count: int = 0
    subshot_count: int = 0
    video_count: int = 0
    portrait_asset_id: str | None = None
    thumbnail_version_id: str | None = None
    thumbnail_url: str | None = None
    portrait_versions: list[dict[str, Any]] = Field(default_factory=list)
    variants: list[CharacterVariantOut] = Field(default_factory=list)
    appearances: list[CharacterAppearanceOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PortraitImpactOut(APIModel):
    character_id: str
    subshot_count: int
    video_script_count: int
    affected_subshots: list[dict[str, Any]] = Field(default_factory=list)
    affected_scripts: list[dict[str, Any]] = Field(default_factory=list)
