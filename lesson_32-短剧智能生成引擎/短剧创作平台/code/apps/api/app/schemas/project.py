from datetime import datetime

from pydantic import Field, field_validator

from app.models.enums import AspectRatio
from app.schemas.common import APIModel


class ProjectCreate(APIModel):
    name: str = Field(min_length=1, max_length=200)
    genre: str | None = Field(default=None, max_length=100)
    aspect_ratio: AspectRatio | None = None
    style_preset: str | None = Field(default=None, max_length=100)
    original_text: str = Field(
        default="",
        max_length=30000,
    )


class ProjectUpdate(APIModel):
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    genre: str | None = Field(default=None, max_length=100)
    aspect_ratio: AspectRatio | None = None
    style_preset: str | None = Field(default=None, max_length=100)
    original_text: str | None = Field(
        default=None,
        max_length=30000,
    )

    @field_validator("name", "original_text")
    @classmethod
    def required_text_cannot_be_null(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("该字段不能为 null")
        return value


class ProjectOut(APIModel):
    id: str
    name: str
    genre: str | None
    aspect_ratio: AspectRatio | None
    style_preset: str | None
    original_text: str
    revision: int
    scene_count: int = 0
    script_count: int = 0
    script_done_count: int = 0
    points_spent: int = 0
    cover_asset_version_id: str | None = None
    created_at: datetime
    updated_at: datetime
