"""显式引用与系统解析引用的应用服务。

系统解析行使用 ``ref_eff_`` 主键前缀区分，不新增来源字段。它们和显式引用一样
占用目标作用域内的稳定 ref_no；来源消失时只软删除，因此编号不会被复用。
"""

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.references import allocate_reference_alias, modality_for_asset_kind
from app.models.base import utcnow
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import ReferenceRole, ReferenceTargetType

SYSTEM_ID_PREFIX = "ref_eff_"


def is_system_reference(reference: Reference) -> bool:
    return reference.id.startswith(SYSTEM_ID_PREFIX)


def _base_system_id(key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return f"{SYSTEM_ID_PREFIX}{digest}"


@dataclass
class DesiredReference:
    key: str
    asset_version_id: str
    role: ReferenceRole
    character_id: str | None = None
    is_first: bool = False


def _usable_version(db: Session, version_id: str | None) -> AssetVersion | None:
    if not version_id:
        return None
    version = db.get(AssetVersion, version_id)
    if version is None or version.deleted_at is not None:
        return None
    asset = db.get(Asset, version.asset_id)
    if asset is None or asset.deleted_at is not None:
        return None
    return version


def _all_target_refs(
    db: Session, target_type: ReferenceTargetType, target_id: str
) -> list[Reference]:
    return list(
        db.scalars(
            select(Reference)
            .where(
                Reference.target_type == target_type,
                Reference.target_id == target_id,
            )
            .order_by(Reference.ref_no)
        ).all()
    )


def _sync_target(
    db: Session,
    *,
    target_type: ReferenceTargetType,
    target_id: str,
    desired: list[DesiredReference],
) -> None:
    refs = _all_target_refs(db, target_type, target_id)
    by_id = {ref.id: ref for ref in refs}

    def scoped_base_id(key: str) -> str:
        # 同一角色可能同时解析到脚本与子分镜，主键必须包含目标，避免跨目标撞 ID。
        return _base_system_id(f"{target_type.value}:{target_id}:{key}")

    desired_base_ids = {scoped_base_id(item.key) for item in desired}
    for item in desired:
        base_id = scoped_base_id(item.key)
        candidates = [
            ref
            for ref in refs
            if ref.id == base_id or ref.id.startswith(f"{base_id}_")
        ]
        active = [ref for ref in candidates if ref.deleted_at is None]
        version = _usable_version(db, item.asset_version_id)
        if version is None:
            continue
        asset = db.get(Asset, version.asset_id)
        if asset is None:
            continue
        modality_value = modality_for_asset_kind(asset.kind)
        role = item.role

        if active:
            ref = sorted(active, key=lambda row: row.ref_no)[-1]
            changed = (
                ref.asset_id != asset.id
                or ref.asset_version_id != version.id
                or ref.role != role
                or getattr(ref.modality, "value", ref.modality) != modality_value
                or ref.character_id != item.character_id
                or ref.is_first != item.is_first
            )
            if changed:
                ref.asset_id = asset.id
                ref.asset_version_id = version.id
                ref.role = role
                from app.models.enums import ReferenceModality

                ref.modality = ReferenceModality(modality_value)
                ref.character_id = item.character_id
                ref.is_first = item.is_first
                ref.revision += 1
                ref.updated_at = utcnow()
            continue

        # 同一来源曾经删除后再次出现时使用新的主键后缀和新编号，旧编号不复用。
        attempt = 1
        candidate_id = base_id
        while candidate_id in by_id:
            attempt += 1
            candidate_id = f"{base_id}_{attempt}"
        from app.models.enums import ReferenceModality

        # 项目引用同步可能在并发请求中同时发生。确定性主键与 ref_no 唯一约束冲突时，
        # 只回滚当前 SAVEPOINT 并重读最新编号，不破坏外层事务，也不复用已占用编号。
        inserted: Reference | None = None
        last_error: IntegrityError | None = None
        for attempt in range(6):
            existing_same_id = db.get(Reference, candidate_id)
            if existing_same_id is not None:
                inserted = existing_same_id
                break
            latest_refs = _all_target_refs(db, target_type, target_id)
            ref_no, alias = allocate_reference_alias(latest_refs, modality_value)
            candidate = Reference(
                id=candidate_id,
                target_type=target_type,
                target_id=target_id,
                asset_id=asset.id,
                asset_version_id=version.id,
                character_id=item.character_id,
                role=role,
                modality=ReferenceModality(modality_value),
                ref_no=ref_no,
                alias=alias,
                is_first=item.is_first,
                revision=1,
            )
            try:
                with db.begin_nested():
                    db.add(candidate)
                    db.flush()
                inserted = candidate
                break
            except IntegrityError as exc:
                last_error = exc
                if candidate in db:
                    db.expunge(candidate)
                db.expire_all()
                time.sleep(min(0.01 * (attempt + 1), 0.05))
        if inserted is None:
            if last_error is not None:
                raise last_error
            continue
        refs.append(inserted)
        by_id[inserted.id] = inserted

    # 来源已消失的系统行只做软删除，保留 alias/ref_no 墓碑。
    for ref in refs:
        if ref.deleted_at is not None or not is_system_reference(ref):
            continue
        base = next(
            (
                candidate
                for candidate in desired_base_ids
                if ref.id == candidate or ref.id.startswith(f"{candidate}_")
            ),
            None,
        )
        if base is None:
            ref.deleted_at = utcnow()
            ref.updated_at = ref.deleted_at
            ref.revision += 1

    # 项目关闭了 autoflush；同步后若立刻查询有效引用，必须先让新增行落库。
    db.flush()


def sync_script_references(db: Session, script: Script) -> None:
    desired: list[DesiredReference] = []
    characters = _characters(db, script.character_ids)
    explicit = [
        ref
        for ref in _all_target_refs(db, ReferenceTargetType.SCRIPT, script.id)
        if ref.deleted_at is None and not is_system_reference(ref)
    ]
    explicit_character_ids = {
        ref.character_id for ref in explicit if ref.role == ReferenceRole.CHARACTER
    }
    for character in characters:
        if character.id in explicit_character_ids:
            continue
        desired.append(
            DesiredReference(
                key=f"char:{character.id}",
                asset_version_id=character.current_version_id or "",
                role=ReferenceRole.CHARACTER,
                character_id=character.id,
            )
        )

    subshots = list(
        db.scalars(
            select(Subshot)
            .where(Subshot.script_id == script.id, Subshot.deleted_at.is_(None))
            .order_by(Subshot.sort_order, Subshot.number)
        ).all()
    )
    subshot_ids = [item.id for item in subshots]
    if subshot_ids:
        first_frames = db.scalars(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SUBSHOT,
                Reference.target_id.in_(subshot_ids),
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.is_first.is_(True),
                Reference.deleted_at.is_(None),
            )
        ).all()
        by_subshot = {ref.target_id: ref for ref in first_frames}
        for subshot in subshots:
            first = by_subshot.get(subshot.id)
            if first is not None:
                desired.append(
                    DesiredReference(
                        key=f"frame:{subshot.id}",
                        asset_version_id=first.asset_version_id,
                        role=ReferenceRole.KEYFRAME,
                    )
                )

        # 子分镜上的人物覆盖版本也进入脚本视频的有效参考编排。
        subshot_character_refs = db.scalars(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SUBSHOT,
                Reference.target_id.in_(subshot_ids),
                Reference.role == ReferenceRole.CHARACTER,
                Reference.deleted_at.is_(None),
            )
        ).all()
        for ref in subshot_character_refs:
            if not is_system_reference(ref):
                desired.append(
                    DesiredReference(
                        key=f"subchar:{ref.id}",
                        asset_version_id=ref.asset_version_id,
                        role=ReferenceRole.CHARACTER,
                        character_id=ref.character_id,
                    )
                )

    _sync_target(
        db,
        target_type=ReferenceTargetType.SCRIPT,
        target_id=script.id,
        desired=desired,
    )


def sync_subshot_references(db: Session, subshot: Subshot) -> None:
    script = db.get(Script, subshot.script_id)
    if script is None:
        return
    desired: list[DesiredReference] = []
    parent_refs = [
        ref
        for ref in _all_target_refs(db, ReferenceTargetType.SCRIPT, script.id)
        if ref.deleted_at is None and not is_system_reference(ref)
    ]
    own_explicit = [
        ref
        for ref in _all_target_refs(db, ReferenceTargetType.SUBSHOT, subshot.id)
        if ref.deleted_at is None and not is_system_reference(ref)
    ]
    own_character_ids = {
        ref.character_id for ref in own_explicit if ref.role == ReferenceRole.CHARACTER
    }
    inherits_script_characters = subshot.character_ids is None
    for ref in parent_refs:
        if ref.role == ReferenceRole.CHARACTER:
            if not inherits_script_characters:
                continue
            if ref.character_id in own_character_ids:
                continue
        desired.append(
            DesiredReference(
                key=f"parent:{ref.id}",
                asset_version_id=ref.asset_version_id,
                role=ref.role,
                character_id=ref.character_id,
                is_first=False,
            )
        )

    character_ids = (
        subshot.character_ids
        if subshot.character_ids is not None
        else script.character_ids
    )
    for character in _characters(db, character_ids or []):
        if character.id in own_character_ids:
            continue
        if inherits_script_characters and any(
            ref.role == ReferenceRole.CHARACTER and ref.character_id == character.id
            for ref in parent_refs
        ):
            continue
        desired.append(
            DesiredReference(
                key=f"char:{character.id}",
                asset_version_id=character.current_version_id or "",
                role=ReferenceRole.CHARACTER,
                character_id=character.id,
            )
        )

    _sync_target(
        db,
        target_type=ReferenceTargetType.SUBSHOT,
        target_id=subshot.id,
        desired=desired,
    )


def _characters(db: Session, character_ids: list[str]) -> list[Character]:
    if not character_ids:
        return []
    rows = db.scalars(
        select(Character).where(
            Character.id.in_(character_ids),
            Character.deleted_at.is_(None),
        )
    ).all()
    by_id = {character.id: character for character in rows}
    return [by_id[item] for item in character_ids if item in by_id]


def sync_project_references(db: Session, project_id: str) -> None:
    scene_ids = list(
        db.scalars(
            select(Scene.id).where(
                Scene.project_id == project_id, Scene.deleted_at.is_(None)
            )
        ).all()
    )
    if not scene_ids:
        return
    scripts = list(
        db.scalars(
            select(Script).where(
                Script.scene_id.in_(scene_ids), Script.deleted_at.is_(None)
            )
        ).all()
    )
    for script in scripts:
        sync_script_references(db, script)
    subshots = list(
        db.scalars(
            select(Subshot).where(
                Subshot.script_id.in_([script.id for script in scripts]),
                Subshot.deleted_at.is_(None),
            )
        ).all()
    )
    for subshot in subshots:
        sync_subshot_references(db, subshot)


def target_references(
    db: Session, target_type: ReferenceTargetType, target_id: str
) -> tuple[list[Reference], list[Reference]]:
    refs = _all_target_refs(db, target_type, target_id)
    active = [ref for ref in refs if ref.deleted_at is None]
    explicit = [ref for ref in active if not is_system_reference(ref)]
    return explicit, active


def project_target_ids(db: Session, project_id: str) -> tuple[list[str], list[str], list[str]]:
    """返回项目内 script/subshot/scene id，供素材影响范围定位。"""

    scene_ids = list(
        db.scalars(
            select(Scene.id).where(
                Scene.project_id == project_id, Scene.deleted_at.is_(None)
            )
        ).all()
    )
    scripts = list(
        db.scalars(
            select(Script).where(
                Script.scene_id.in_(scene_ids) if scene_ids else False,
                Script.deleted_at.is_(None),
            )
        ).all()
    )
    script_ids = [script.id for script in scripts]
    subshot_ids = (
        list(
            db.scalars(
                select(Subshot.id).where(
                    Subshot.script_id.in_(script_ids),
                    Subshot.deleted_at.is_(None),
                )
            ).all()
        )
        if script_ids
        else []
    )
    return script_ids, subshot_ids, scene_ids
