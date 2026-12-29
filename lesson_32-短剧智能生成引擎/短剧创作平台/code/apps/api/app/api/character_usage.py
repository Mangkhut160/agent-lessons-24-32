"""按当前有效人物继承关系计算出场统计和换定妆影响范围。"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Character, Reference, Scene, Script, Subshot
from app.models.enums import ReferenceRole, ReferenceTargetType


class CharacterUsageIndex:
    def __init__(self, db: Session, project_id: str) -> None:
        self.db = db
        self.scenes = list(
            db.scalars(
                select(Scene)
                .where(Scene.project_id == project_id, Scene.deleted_at.is_(None))
                .order_by(Scene.sort_order, Scene.number)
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
        self.explicit_character_refs = list(
            db.scalars(
                select(Reference).where(
                    Reference.role == ReferenceRole.CHARACTER,
                    Reference.character_id.is_not(None),
                    Reference.deleted_at.is_(None),
                )
            ).all()
        )

    def _name_matches_scene(self, character: Character, scene: Scene) -> bool:
        names = {character.name, *(character.aliases or [])}
        return any(name in names for name in (scene.characters or []))

    def subshots_for(self, character: Character) -> list[Subshot]:
        result: list[Subshot] = []
        explicit_subshot_ids = {
            ref.target_id
            for ref in self.explicit_character_refs
            if ref.target_type == ReferenceTargetType.SUBSHOT
            and ref.character_id == character.id
        }
        explicit_script_ids = {
            ref.target_id
            for ref in self.explicit_character_refs
            if ref.target_type == ReferenceTargetType.SCRIPT
            and ref.character_id == character.id
        }
        for subshot in self.subshots:
            script = self.script_by_id.get(subshot.script_id)
            if script is None:
                continue
            if subshot.id in explicit_subshot_ids or script.id in explicit_script_ids:
                result.append(subshot)
                continue
            if subshot.character_ids is not None:
                matched = character.id in subshot.character_ids
            else:
                matched = character.id in (script.character_ids or [])
            if matched:
                result.append(subshot)
        return result

    def stats(self, character: Character) -> dict[str, Any]:
        subshots = self.subshots_for(character)
        subshot_ids = {item.id for item in subshots}
        script_ids = {item.script_id for item in subshots}
        scene_ids = {
            self.script_by_id[script_id].scene_id
            for script_id in script_ids
            if script_id in self.script_by_id
        }
        for scene in self.scenes:
            if self._name_matches_scene(character, scene):
                scene_ids.add(scene.id)

        appearances = []
        for scene in self.scenes:
            count = sum(
                1
                for item in subshots
                if item.script_id in self.script_by_id
                and self.script_by_id[item.script_id].scene_id == scene.id
            )
            if scene.id in scene_ids:
                appearances.append(
                    {
                        "sceneId": scene.id,
                        "sceneNumber": scene.number,
                        "sceneTitle": scene.title,
                        "subshotCount": count,
                    }
                )

        video_scripts = [
            self.script_by_id[script_id]
            for script_id in script_ids
            if script_id in self.script_by_id
            and self.script_by_id[script_id].current_video_version_id
        ]
        return {
            "sceneCount": len(scene_ids),
            "subshotCount": len(subshot_ids),
            "videoCount": len(video_scripts),
            "appearances": appearances,
        }

    def impact(self, character: Character) -> dict[str, Any]:
        subshots = self.subshots_for(character)
        script_ids = sorted({item.script_id for item in subshots})
        affected_subshots = []
        for item in subshots:
            script = self.script_by_id.get(item.script_id)
            if script is None:
                continue
            affected_subshots.append(
                {
                    "subshotId": item.id,
                    "scriptId": script.id,
                    "sceneId": script.scene_id,
                    "number": item.number,
                    "start": item.start,
                    "end": item.end,
                }
            )
        affected_scripts = []
        for script_id in script_ids:
            script = self.script_by_id.get(script_id)
            if script is None:
                continue
            affected_scripts.append(
                {
                    "scriptId": script.id,
                    "sceneId": script.scene_id,
                    "number": script.number,
                    "hasVideo": bool(script.current_video_version_id),
                    "currentVideoVersionId": script.current_video_version_id,
                }
            )
        return {
            "characterId": character.id,
            "subshotCount": len(subshots),
            "videoScriptCount": sum(1 for item in affected_scripts if item["hasVideo"]),
            "affectedSubshots": affected_subshots,
            "affectedScripts": affected_scripts,
        }

    def references_for_character(self, character_id: str) -> list[Reference]:
        return [
            ref
            for ref in self.explicit_character_refs
            if ref.character_id == character_id
        ]
