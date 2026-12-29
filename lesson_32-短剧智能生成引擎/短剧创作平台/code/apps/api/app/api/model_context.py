"""模型任务的受控业务上下文，只暴露生成所需的稳定字段。"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Character, Project
from app.models.enums import CharacterStatus


def project_model_context(project: Project) -> dict[str, Any]:
    return {
        "id": project.id,
        "name": project.name,
        "genre": project.genre,
        "aspectRatio": (
            project.aspect_ratio.value if project.aspect_ratio is not None else None
        ),
        "stylePreset": project.style_preset,
    }


def character_model_context(
    db: Session, project_id: str
) -> list[dict[str, Any]]:
    """返回可用于称谓合并和 characterIds 白名单校验的角色目录。"""

    rows = db.scalars(
        select(Character)
        .where(
            Character.project_id == project_id,
            Character.deleted_at.is_(None),
            Character.status == CharacterStatus.ACTIVE,
        )
        .order_by(Character.appearance_order, Character.created_at, Character.id)
    ).all()
    return [
        {
            "id": character.id,
            "name": character.name,
            "aliases": list(character.aliases or []),
            "description": character.description,
        }
        for character in rows
    ]
