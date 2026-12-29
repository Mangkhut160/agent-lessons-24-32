"""场次/脚本软删除时同步隐藏子资源与挂载引用，素材本体保留在素材库。"""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.entities import Reference, Script, Subshot
from app.models.enums import ReferenceTargetType


def soft_delete_script_descendants(db: Session, script_id: str, now: datetime) -> list[str]:
    subshot_ids = list(
        db.scalars(
            select(Subshot.id).where(
                Subshot.script_id == script_id, Subshot.deleted_at.is_(None)
            )
        ).all()
    )
    target_ids = [script_id, *subshot_ids]
    if target_ids:
        db.execute(
            update(Reference)
            .where(
                Reference.target_id.in_(target_ids),
                Reference.deleted_at.is_(None),
            )
            .values(deleted_at=now, updated_at=now, revision=Reference.revision + 1)
        )
    if subshot_ids:
        db.execute(
            update(Subshot)
            .where(Subshot.id.in_(subshot_ids), Subshot.deleted_at.is_(None))
            .values(deleted_at=now, updated_at=now, revision=Subshot.revision + 1)
        )
    return subshot_ids


def soft_delete_scene_descendants(db: Session, scene_id: str, now: datetime) -> None:
    script_ids = list(
        db.scalars(
            select(Script.id).where(
                Script.scene_id == scene_id, Script.deleted_at.is_(None)
            )
        ).all()
    )
    for script_id in script_ids:
        soft_delete_script_descendants(db, script_id, now)
    if script_ids:
        db.execute(
            update(Script)
            .where(Script.id.in_(script_ids), Script.deleted_at.is_(None))
            .values(deleted_at=now, updated_at=now, revision=Script.revision + 1)
        )
