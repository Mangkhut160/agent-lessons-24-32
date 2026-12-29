from datetime import datetime
from typing import Any

from pydantic import AliasChoices, Field, model_validator

from app.schemas.common import APIModel, RevisionPayload


class SceneCreate(APIModel):
    number: int | None = Field(default=None, ge=1)
    title: str = Field(default="", max_length=200)
    location: str | None = Field(default=None, max_length=200)
    characters: list[str] = Field(default_factory=list)
    conflict: str = ""
    summary: str = ""


class ScenePatch(RevisionPayload):
    number: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    characters: list[str] | None = None
    conflict: str | None = None
    summary: str | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_direct_confirmation(cls, value: Any) -> Any:
        # confirmed 只能通过 /confirm 动作改变，避免绕过确认时的人物同步任务。
        if isinstance(value, dict) and "confirmed" in value:
            raise ValueError("confirmed 不能直接修改，请使用确认/取消确认接口")
        return value


class SceneReorder(RevisionPayload):
    scene_ids: list[str] = Field(
        min_length=1,
        validation_alias=AliasChoices("sceneIds", "orderedIds", "ids"),
    )


class SceneGenerateRequest(APIModel):
    project_id: str = Field(validation_alias=AliasChoices("projectId", "project_id"))
    revision: int | None = Field(
        default=None,
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )
    text: str | None = Field(default=None, max_length=30000)
    original_text: str | None = Field(default=None, max_length=30000)
    input: str | dict[str, Any] | None = None
    scene_count: int | None = Field(default=None, ge=1, le=100)
    target_duration: float | None = Field(default=None, gt=0)
    use_fixture: bool = False
    replace_existing: bool = False


class SceneRegenerateRequest(RevisionPayload):
    confirm: bool = False
    reason: str | None = Field(default=None, max_length=500)


class SceneOut(APIModel):
    id: str
    project_id: str
    number: int
    sort_order: int
    title: str
    location: str | None
    characters: list[str]
    conflict: str
    summary: str
    confirmed: bool
    revision: int
    created_at: datetime
    updated_at: datetime
