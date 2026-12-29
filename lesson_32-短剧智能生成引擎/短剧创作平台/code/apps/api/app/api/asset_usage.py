"""素材有效引用索引：按 target_type + target_id + asset_id 去重。"""

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.reference_resolution import is_system_reference
from app.models.entities import (
    AssetVersion,
    Character,
    CharacterVariant,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import ReferenceTargetType


class AssetUsageIndex:
    def __init__(self, db: Session, project_id: str) -> None:
        self.db = db
        self.project_id = project_id
        self.scenes = list(
            db.scalars(
                select(Scene).where(
                    Scene.project_id == project_id, Scene.deleted_at.is_(None)
                )
            ).all()
        )
        self.scene_by_id = {scene.id: scene for scene in self.scenes}
        self.scripts = list(
            db.scalars(
                select(Script).where(
                    Script.scene_id.in_(list(self.scene_by_id))
                    if self.scene_by_id
                    else False,
                    Script.deleted_at.is_(None),
                )
            ).all()
        )
        self.script_by_id = {script.id: script for script in self.scripts}
        self.subshots = list(
            db.scalars(
                select(Subshot).where(
                    Subshot.script_id.in_(list(self.script_by_id))
                    if self.script_by_id
                    else False,
                    Subshot.deleted_at.is_(None),
                )
            ).all()
        )
        self.subshot_by_id = {item.id: item for item in self.subshots}
        script_ids = list(self.script_by_id)
        subshot_ids = list(self.subshot_by_id)
        self.references: list[Reference] = []
        if script_ids or subshot_ids:
            conditions = []
            if script_ids:
                conditions.append(
                    (Reference.target_type == ReferenceTargetType.SCRIPT)
                    & Reference.target_id.in_(script_ids)
                )
            if subshot_ids:
                conditions.append(
                    (Reference.target_type == ReferenceTargetType.SUBSHOT)
                    & Reference.target_id.in_(subshot_ids)
                )
            from sqlalchemy import or_

            self.references = list(
                db.scalars(
                    select(Reference).where(
                        or_(*conditions), Reference.deleted_at.is_(None)
                    )
                ).all()
            )

        self._items: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._keys: dict[str, set[tuple[str, str]]] = defaultdict(set)
        self._build_reference_items()
        self._build_pointer_items()

    def _location(self, target_type: str, target_id: str) -> dict[str, Any]:
        scene = None
        script = None
        subshot = None
        if target_type == ReferenceTargetType.SCRIPT.value:
            script = self.script_by_id.get(target_id)
            if script:
                scene = self.scene_by_id.get(script.scene_id)
        elif target_type == ReferenceTargetType.SUBSHOT.value:
            subshot = self.subshot_by_id.get(target_id)
            if subshot:
                script = self.script_by_id.get(subshot.script_id)
                if script:
                    scene = self.scene_by_id.get(script.scene_id)
        scene_number = scene.number if scene else ""
        script_number = script.number if script else ""
        subshot_number = subshot.number if subshot else ""
        target_name = ""
        if script:
            target_name = f"第{scene_number}场 脚本{script_number}"
        if subshot:
            target_name += f" 子分镜{subshot_number}"
        return {
            "sceneId": scene.id if scene else None,
            "sceneTitle": scene.title if scene else "",
            "scriptId": script.id if script else None,
            "subshotId": subshot.id if subshot else None,
            "targetName": target_name,
        }

    def _add(
        self,
        *,
        asset_id: str,
        target_type: str,
        target_id: str,
        asset_version_id: str,
        source: str,
        reference_id: str | None = None,
        character_id: str | None = None,
        role: str | None = None,
        alias: str | None = None,
    ) -> None:
        key = (target_type, target_id)
        if key in self._keys[asset_id]:
            for item in self._items[asset_id]:
                if (
                    item["targetType"] == target_type
                    and item["targetId"] == target_id
                ):
                    if alias and alias not in item.setdefault("aliases", []):
                        item["aliases"].append(alias)
                    if source == "explicit":
                        item["source"] = "explicit"
                    break
            return
        self._keys[asset_id].add(key)
        location = self._location(target_type, target_id)
        item = {
            "referenceId": reference_id,
            "targetType": target_type,
            "targetId": target_id,
            **location,
            "characterId": character_id,
            "role": role,
            "alias": alias,
            "aliases": [alias] if alias else [],
            "source": source,
            "assetId": asset_id,
            "assetVersionId": asset_version_id,
        }
        self._items[asset_id].append(item)

    def _build_reference_items(self) -> None:
        for ref in self.references:
            self._add(
                asset_id=ref.asset_id,
                target_type=ref.target_type.value,
                target_id=ref.target_id,
                asset_version_id=ref.asset_version_id,
                source="resolved" if is_system_reference(ref) else "explicit",
                reference_id=ref.id,
                character_id=ref.character_id,
                role=ref.role.value,
                alias=ref.alias,
            )

    def _build_pointer_items(self) -> None:
        characters = list(
            self.db.scalars(
                select(Character).where(
                    Character.project_id == self.project_id,
                    Character.deleted_at.is_(None),
                    Character.current_version_id.is_not(None),
                )
            ).all()
        )
        variants = list(
            self.db.scalars(
                select(CharacterVariant)
                .join(Character, Character.id == CharacterVariant.character_id)
                .where(
                    Character.project_id == self.project_id,
                    CharacterVariant.deleted_at.is_(None),
                    CharacterVariant.current_version_id.is_not(None),
                )
            ).all()
        )
        version_ids = {
            character.current_version_id for character in characters
        } | {variant.current_version_id for variant in variants}
        version_ids |= {
            script.current_video_version_id
            for script in self.scripts
            if script.current_video_version_id
        }
        versions = {
            version.id: version
            for version in self.db.scalars(
                select(AssetVersion).where(AssetVersion.id.in_(version_ids))
            ).all()
        } if version_ids else {}

        for character in characters:
            version = versions.get(character.current_version_id)
            if version:
                self._add(
                    asset_id=version.asset_id,
                    target_type="character",
                    target_id=character.id,
                    asset_version_id=version.id,
                    source="current-portrait",
                    character_id=character.id,
                    role="character",
                    alias=character.name,
                )
        for variant in variants:
            version = versions.get(variant.current_version_id)
            if version:
                self._add(
                    asset_id=version.asset_id,
                    target_type="character_variant",
                    target_id=variant.id,
                    asset_version_id=version.id,
                    source="current-variant",
                    character_id=variant.character_id,
                    role="character",
                    alias=variant.name,
                )
        for script in self.scripts:
            if not script.current_video_version_id:
                continue
            version = versions.get(script.current_video_version_id)
            if version:
                self._add(
                    asset_id=version.asset_id,
                    target_type="script",
                    target_id=script.id,
                    asset_version_id=version.id,
                    source="current-video",
                    role="motion",
                )

    def count(self, asset_id: str) -> int:
        return len(self._items.get(asset_id, []))

    def references(self, asset_id: str) -> list[dict[str, Any]]:
        return self._items.get(asset_id, [])

    def all_items(self) -> dict[str, list[dict[str, Any]]]:
        return dict(self._items)
