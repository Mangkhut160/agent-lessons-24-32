"""导入全部模型，确保 Alembic 与 create_all 能看到完整元数据。"""

from app.models.base import Base, new_id, utcnow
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
from app.models.enums import (
    AspectRatio,
    AssetKind,
    CharacterStatus,
    DialogueType,
    ErrorCode,
    JobState,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)

__all__ = [
    "Base",
    "new_id",
    "utcnow",
    "Project",
    "Scene",
    "Character",
    "CharacterVariant",
    "Asset",
    "AssetVersion",
    "Script",
    "Subshot",
    "Reference",
    "GenerationRecord",
    "Job",
    "AspectRatio",
    "AssetKind",
    "CharacterStatus",
    "DialogueType",
    "ErrorCode",
    "JobState",
    "ReferenceModality",
    "ReferenceRole",
    "ReferenceTargetType",
]
