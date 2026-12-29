from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, RevisionMixin, SoftDeleteMixin, TimestampMixin, new_id
from app.models.enums import (
    AspectRatio,
    AssetKind,
    CharacterStatus,
    DialogueType,
    JobState,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)


class Project(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "project"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("prj"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    genre: Mapped[str | None] = mapped_column(String(100), nullable=True)
    aspect_ratio: Mapped[AspectRatio | None] = mapped_column(
        SQLEnum(AspectRatio, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=True,
    )
    style_preset: Mapped[str | None] = mapped_column(String(100), nullable=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False, default="")

    scenes: Mapped[list["Scene"]] = relationship(back_populates="project", lazy="select")


class Scene(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "scene"
    __table_args__ = (
        Index("ix_scene_project_order", "project_id", "sort_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("scn"))
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    characters: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    conflict: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    project: Mapped[Project] = relationship(back_populates="scenes")
    scripts: Mapped[list["Script"]] = relationship(back_populates="scene", lazy="select")


class Character(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "character"
    __table_args__ = (
        Index("ix_character_project_order", "project_id", "appearance_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("chr"))
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    appearance_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[CharacterStatus] = mapped_column(
        SQLEnum(CharacterStatus, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
        default=CharacterStatus.ACTIVE,
    )
    current_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("asset_version.id"), nullable=True
    )

    variants: Mapped[list["CharacterVariant"]] = relationship(
        back_populates="character", lazy="select"
    )


class CharacterVariant(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "character_variant"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("cvr"))
    character_id: Mapped[str] = mapped_column(
        ForeignKey("character.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("asset_version.id"), nullable=True
    )

    character: Mapped[Character] = relationship(back_populates="variants")


class Asset(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "asset"
    __table_args__ = (
        Index("ix_asset_project_kind", "project_id", "kind"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ast"))
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id"), nullable=False, index=True)
    kind: Mapped[AssetKind] = mapped_column(
        SQLEnum(AssetKind, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    original_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    versions: Mapped[list["AssetVersion"]] = relationship(
        back_populates="asset", lazy="select"
    )


class AssetVersion(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "asset_version"
    __table_args__ = (
        UniqueConstraint("asset_id", "version_no", name="uq_asset_version_asset_no"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("avr"))
    asset_id: Mapped[str] = mapped_column(ForeignKey("asset.id"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    storage_key: Mapped[str] = mapped_column(String(1000), nullable=False)
    thumbnail_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_response_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # 不建外键，避免脚本当前视频指针与生成记录之间形成循环依赖；由领域事务保证有效。
    generation_record_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    asset: Mapped[Asset] = relationship(back_populates="versions")


class Script(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "script"
    __table_args__ = (
        Index("ix_script_scene_order", "scene_id", "sort_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("scr"))
    scene_id: Mapped[str] = mapped_column(ForeignKey("scene.id"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    style: Mapped[str | None] = mapped_column(Text, nullable=True)
    lighting: Mapped[str | None] = mapped_column(Text, nullable=True)
    color_tone: Mapped[str | None] = mapped_column(Text, nullable=True)
    sound_effect: Mapped[str | None] = mapped_column(Text, nullable=True)
    negative_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_duration: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    character_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_video_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("asset_version.id"), nullable=True
    )

    scene: Mapped[Scene] = relationship(back_populates="scripts")
    subshots: Mapped[list["Subshot"]] = relationship(back_populates="script", lazy="select")


class Subshot(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "subshot"
    __table_args__ = (
        CheckConstraint("start >= 0", name="start_nonnegative"),
        CheckConstraint("end > start", name="end_after_start"),
        CheckConstraint("duration >= 0", name="duration_nonnegative"),
        Index("ix_subshot_script_order", "script_id", "sort_order"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("sub"))
    script_id: Mapped[str] = mapped_column(ForeignKey("script.id"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start: Mapped[float] = mapped_column(Float, nullable=False)
    end: Mapped[float] = mapped_column(Float, nullable=False)
    duration: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dialogue_type: Mapped[DialogueType] = mapped_column(
        SQLEnum(DialogueType, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
        default=DialogueType.NONE,
    )
    dialogue: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # NULL 表示继承脚本默认人物；空列表表示显式覆盖为无人物。
    character_ids: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    shot_size: Mapped[str | None] = mapped_column(String(32), nullable=True)
    camera_angle: Mapped[str | None] = mapped_column(String(32), nullable=True)
    camera_move: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shot_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    image_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")

    script: Mapped[Script] = relationship(back_populates="subshots")


class Reference(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "reference"
    __table_args__ = (
        UniqueConstraint(
            "target_type", "target_id", "modality", "ref_no",
            name="uq_reference_target_modality_no",
        ),
        UniqueConstraint(
            "target_type", "target_id", "alias",
            name="uq_reference_target_alias",
        ),
        Index("ix_reference_asset_version", "asset_version_id"),
        Index("ix_reference_target", "target_type", "target_id"),
        Index(
            "uq_reference_one_first_frame",
            "target_type",
            "target_id",
            unique=True,
            sqlite_where=text("role = 'keyframe' AND is_first = 1 AND deleted_at IS NULL"),
            postgresql_where=text("role = 'keyframe' AND is_first = true AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("ref"))
    target_type: Mapped[ReferenceTargetType] = mapped_column(
        SQLEnum(ReferenceTargetType, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
    )
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_id: Mapped[str] = mapped_column(ForeignKey("asset.id"), nullable=False, index=True)
    asset_version_id: Mapped[str] = mapped_column(
        ForeignKey("asset_version.id"), nullable=False
    )
    character_id: Mapped[str | None] = mapped_column(
        ForeignKey("character.id"), nullable=True
    )
    role: Mapped[ReferenceRole] = mapped_column(
        SQLEnum(ReferenceRole, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
    )
    modality: Mapped[ReferenceModality] = mapped_column(
        SQLEnum(ReferenceModality, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
    )
    ref_no: Mapped[int] = mapped_column(Integer, nullable=False)
    alias: Mapped[str] = mapped_column(String(32), nullable=False)
    is_first: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class GenerationRecord(RevisionMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "generation_record"
    __table_args__ = (
        Index("ix_generation_record_script", "script_id", "created_at"),
        Index("ix_generation_record_subshot", "subshot_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("gen"))
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id"), nullable=False, index=True)
    script_id: Mapped[str | None] = mapped_column(ForeignKey("script.id"), nullable=True)
    subshot_id: Mapped[str | None] = mapped_column(ForeignKey("subshot.id"), nullable=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("job.id"), nullable=True, index=True)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    input_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    effective_references: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    estimated_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actual_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Job(TimestampMixin, RevisionMixin, Base):
    __tablename__ = "job"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_job_idempotency_key"),
        CheckConstraint("progress >= 0 AND progress <= 100", name="progress_range"),
        Index("ix_job_state_created", "state", "created_at"),
        Index("ix_job_project_created", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("job"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("project.id"), nullable=True)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[JobState] = mapped_column(
        SQLEnum(JobState, values_callable=lambda items: [item.value for item in items], native_enum=False, length=16),
        nullable=False,
        default=JobState.QUEUED,
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    estimated_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    released_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
