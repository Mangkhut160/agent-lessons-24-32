from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, Field, model_validator

from app.models.enums import DialogueType
from app.schemas.common import APIModel, RevisionPayload


class TimelineIssueOut(APIModel):
    code: str
    message: str
    subshot_id: str | None = None
    index: int | None = None
    start: float | None = None
    end: float | None = None


class ScriptCreate(APIModel):
    revision: int | None = Field(
        default=None,
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )
    content: str = ""
    style: str | None = None
    lighting: str | None = None
    color_tone: str | None = None
    sound_effect: str | None = None
    negative_prompt: str | None = None
    target_duration: float | None = Field(default=90, gt=0)
    character_ids: list[str] = Field(default_factory=list)


class ScriptPatch(RevisionPayload):
    content: str | None = None
    style: str | None = None
    lighting: str | None = None
    color_tone: str | None = None
    sound_effect: str | None = None
    negative_prompt: str | None = None
    target_duration: float | None = Field(default=None, gt=0)
    character_ids: list[str] | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_direct_state_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            forbidden = {"locked", "currentVideoVersionId", "totalDuration"} & set(value)
            if forbidden:
                raise ValueError(f"字段不能直接修改: {', '.join(sorted(forbidden))}")
        return value


class ScriptGenerateRequest(APIModel):
    scene_id: str = Field(validation_alias=AliasChoices("sceneId", "scene_id"))
    revision: int | None = Field(
        default=None,
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )
    prompt: str | None = None
    target_duration: float | None = Field(default=None, gt=0)
    style: str | None = None
    use_fixture: bool = False


class ScriptSplitRequest(RevisionPayload):
    mode: Literal["replace", "append"] = "replace"
    prompt: str | None = None
    generate_first_frames: bool = True
    target_duration: float | None = Field(default=None, gt=0)
    use_fixture: bool = False


class ScriptLockRequest(RevisionPayload):
    pass


class SubshotCreate(APIModel):
    revision: int | None = Field(
        default=None,
        ge=1,
        validation_alias=AliasChoices("revision", "inputRevision", "expectedRevision"),
    )
    start: float | None = None
    end: float | None = None
    duration: float | None = Field(default=None, ge=0)
    description: str = ""
    dialogue_type: DialogueType = DialogueType.NONE
    dialogue: str = ""
    character_ids: list[str] | None = None
    shot_size: str | None = None
    camera_angle: str | None = None
    camera_move: str | None = None
    shot_type: str | None = None
    image_prompt: str = ""


class SubshotPatch(RevisionPayload):
    number: int | None = Field(default=None, ge=1)
    start: float | None = None
    end: float | None = None
    duration: float | None = Field(default=None, ge=0)
    description: str | None = None
    dialogue_type: DialogueType | None = None
    dialogue: str | None = None
    character_ids: list[str] | None = None
    shot_size: str | None = None
    camera_angle: str | None = None
    camera_move: str | None = None
    shot_type: str | None = None
    image_prompt: str | None = None


class SubshotReorder(RevisionPayload):
    subshot_ids: list[str] = Field(
        min_length=1,
        validation_alias=AliasChoices("subshotIds", "orderedIds", "ids"),
    )


class KeyframeGenerateRequest(RevisionPayload):
    is_first: bool = True
    prompt: str | None = None
    reference_ids: list[str] = Field(default_factory=list)
    # 允许直接从素材库选取本次生图的临时参考，不必先将其挂成关键帧。
    references: list[dict[str, Any]] = Field(default_factory=list)
    count: int = Field(default=1, ge=1, le=4)
    use_fixture: bool = False


class VideoGenerateRequest(RevisionPayload):
    prompt: str | None = None
    negative_prompt: str | None = None
    use_subshot_first_frames: bool = True
    reference_ids: list[str] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    target_duration: float | None = Field(default=None, gt=0)
    model: str | None = None
    resolution: str | None = None
    aspect_ratio: str | None = None
    seed: int | None = None
    use_fixture: bool = False


class ScriptOut(APIModel):
    id: str
    scene_id: str
    number: int
    sort_order: int
    content: str
    style: str | None
    lighting: str | None
    color_tone: str | None
    sound_effect: str | None
    negative_prompt: str | None
    target_duration: float | None
    total_duration: float
    character_ids: list[str]
    locked: bool
    locked_at: datetime | None
    current_video_version_id: str | None
    revision: int
    subshot_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    timeline_issues: list[TimelineIssueOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SubshotOut(APIModel):
    id: str
    script_id: str
    number: int
    sort_order: int
    start: float
    end: float
    duration: float
    description: str
    dialogue_type: DialogueType
    dialogue: str
    character_ids: list[str] | None
    shot_size: str | None
    camera_angle: str | None
    camera_move: str | None
    shot_type: str | None
    image_prompt: str
    revision: int
    warnings: list[str] = Field(default_factory=list)
    timeline_issues: list[TimelineIssueOut] = Field(default_factory=list)
    first_frame_id: str | None = None
    first_frame_version_id: str | None = None
    script_revision: int | None = None
    script_total_duration: float | None = None
    created_at: datetime
    updated_at: datetime


class GenerationRecordOut(APIModel):
    id: str
    project_id: str
    script_id: str | None
    subshot_id: str | None
    job_id: str | None
    task_type: str
    input_hash: str
    input_snapshot: dict[str, Any]
    effective_references: list[dict[str, Any]]
    params: dict[str, Any]
    warnings: list[str]
    estimated_points: int
    actual_points: int | None
    result: dict[str, Any]
    revision: int
    created_at: datetime
    updated_at: datetime
