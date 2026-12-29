"""幂等导入「流浪地球·逃逸时代」演示项目。

../materials/data/ 在整个过程中只读；二进制复制到 settings.storage_dir，数据库使用稳定 ID
与 (asset_id, version_no) 唯一约束，因此重复执行不会复制出多套业务记录。
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import build_engine, build_session_factory
from app.domain.storyboard_markdown import parse_storyboard_markdown
from app.models.base import Base
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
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
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)
from app.providers.fixtures import (
    DataManifestError,
    repository_root,
    verify_data_manifest,
    write_fixture_index,
)
from app.providers.storage import store_media

SCRIPT_STYLE = "写实、电影感、赛博朋克，9:16 竖幅构图"
SCRIPT_LIGHTING = "保留原画面的低照度环境光与冷暖对比"
SCRIPT_COLOR_TONE = "冷蓝灰色调，高细节，写实肤质"
SCRIPT_SOUND = "环境声、人群低语、机械震动与远处警报"
SCRIPT_NEGATIVE = "人物变形、面部漂移、多余手指、文字水印、画面闪烁"


def _stable_id(prefix: str, key: str) -> str:
    import hashlib

    return f"{prefix}_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]}"


def _ensure(
    db: Session, model: type, entity_id: str, values: dict[str, Any]
) -> Any:
    """按稳定 ID 新建或同步；只有字段实际变化时才增加 revision。"""

    entity = db.get(model, entity_id)
    if entity is None:
        entity = model(id=entity_id, revision=1, **values)
        db.add(entity)
        return entity

    changed = False
    for field, value in values.items():
        if getattr(entity, field) != value:
            setattr(entity, field, value)
            changed = True
    if entity.deleted_at is not None:
        entity.deleted_at = None
        changed = True
    if changed:
        entity.revision = (entity.revision or 1) + 1
    return entity


def _advance_pointer(entity: Any, field: str, version_id: str) -> None:
    if getattr(entity, field) != version_id:
        setattr(entity, field, version_id)
        entity.revision = (entity.revision or 1) + 1


class DemoSeeder:
    def __init__(
        self,
        db: Session,
        *,
        root: Path,
        storage_dir: Path,
        index: dict[str, Any],
    ) -> None:
        self.db = db
        self.root = root
        self.storage_dir = storage_dir
        self.index = index
        self.project: Project | None = None
        self.characters: dict[str, Character] = {}
        self.scenes: dict[int, Scene] = {}
        # 场景4只引用已有 Asset/AssetVersion，不复制或创建新素材版本。
        self.media: dict[tuple[int, str], dict[str, Any]] = {}

    def _project_values(self, raw_text: str) -> dict[str, Any]:
        project = self.index.get("project", {})
        aspect_ratio = (
            AspectRatio.RATIO_16_9
            if project.get("aspectRatio") == "16:9"
            else AspectRatio.RATIO_9_16
        )
        return {
            "name": project.get("name") or "流浪地球·逃逸时代",
            "genre": project.get("genre") or "科幻",
            "aspect_ratio": aspect_ratio,
            "style_preset": project.get("stylePreset") or "写实",
            "original_text": raw_text,
        }

    def seed_project(self) -> Project:
        raw_text_path = self.index.get("rawTextPath")
        if not raw_text_path:
            raise FileNotFoundError("夹具索引缺少 rawTextPath")
        raw_text = (self.root / raw_text_path).read_text(encoding="utf-8")
        values = self._project_values(raw_text)

        # 兼容首次导入时由业务层生成的随机 ID；已有同名项目直接复用。
        existing = self.db.scalar(
            select(Project)
            .where(Project.name == values["name"], Project.deleted_at.is_(None))
            .order_by(Project.created_at.asc(), Project.id.asc())
            .limit(1)
        )
        project_id = existing.id if existing else _stable_id("prj", values["name"])
        self.project = _ensure(self.db, Project, project_id, values)
        self.db.flush()
        return self.project

    def seed_characters(self) -> None:
        assert self.project is not None
        for character_data in self.index.get("characters", []):
            name = character_data["name"]
            character_id = _stable_id("chr", f"{self.project.id}:character:{name}")
            character = _ensure(
                self.db,
                Character,
                character_id,
                {
                    "project_id": self.project.id,
                    "name": name,
                    "aliases": list(character_data.get("aliases", [])),
                    "description": character_data.get("description") or f"{name}的定妆角色。",
                    "appearance_order": int(character_data.get("appearanceOrder", 0)),
                    "status": CharacterStatus.ACTIVE,
                },
            )
            self.characters[name] = character

            asset_id = _stable_id("ast", f"{self.project.id}:portrait:{name}")
            first_name = name
            portraits = character_data.get("portraits", [])
            if portraits:
                first_name = Path(portraits[0]["path"]).name
            asset = _ensure(
                self.db,
                Asset,
                asset_id,
                {
                    "project_id": self.project.id,
                    "kind": AssetKind.IMAGE,
                    "source": "fixture",
                    "original_name": first_name,
                    "description": f"{name}的四张定妆候选",
                    "tags": ["demo", "portrait", name],
                },
            )
            versions = self._seed_image_versions(
                asset,
                portraits,
                fixture_key=f"portrait:{name}",
            )
            self.db.flush()
            if versions:
                _advance_pointer(character, "current_version_id", versions[0].id)

    def _source_relative(self, source: Path) -> str:
        return Path(os.path.relpath(source.resolve(), self.root.resolve())).as_posix()

    def _seed_image_versions(
        self,
        asset: Asset,
        images: list[dict[str, Any]],
        *,
        fixture_key: str,
    ) -> list[AssetVersion]:
        versions: list[AssetVersion] = []
        for position, image_data in enumerate(images, start=1):
            source = self.root / image_data["path"]
            artifact = store_media(
                source,
                self.storage_dir,
                "image",
                original_name=source.name,
            )
            source_relative = self._source_relative(source)
            digest = f"mock-seed:{fixture_key}:{position}:{artifact.checksum}"
            version_id = _stable_id("avr", f"{asset.id}:{position}")
            version = _ensure(
                self.db,
                AssetVersion,
                version_id,
                {
                    "asset_id": asset.id,
                    "version_no": position,
                    "storage_key": artifact.storage_key,
                    "thumbnail_key": artifact.thumbnail_key,
                    "mime_type": artifact.mime_type,
                    "width": artifact.width,
                    "height": artifact.height,
                    "duration": None,
                    "size_bytes": artifact.size_bytes,
                    "checksum": artifact.checksum,
                    "provider_response_digest": digest,
                    "provider_metadata": {
                        "provider": "mock",
                        "source": "fixture",
                        "sourcePath": source_relative,
                        "fixtureKey": fixture_key,
                    },
                    "generation_record_id": None,
                },
            )
            versions.append(version)
        return versions

    def _seed_video_versions(
        self,
        asset: Asset,
        videos: list[dict[str, Any]],
        *,
        fixture_key: str,
        fallback_duration: float,
        thumbnail_source: Path | None,
    ) -> list[AssetVersion]:
        versions: list[AssetVersion] = []
        for position, video_data in enumerate(videos, start=1):
            source = self.root / video_data["path"]
            artifact = store_media(
                source,
                self.storage_dir,
                "video",
                thumbnail_source=thumbnail_source,
            )
            duration_source = "mp4_mvhd"
            if artifact.duration is None:
                artifact.duration = float(fallback_duration)
                duration_source = "subshot_interval_fallback"
            source_relative = self._source_relative(source)
            digest = f"mock-seed:{fixture_key}:video:{position}:{artifact.checksum}"
            version_id = _stable_id("avr", f"{asset.id}:{position}")
            version = _ensure(
                self.db,
                AssetVersion,
                version_id,
                {
                    "asset_id": asset.id,
                    "version_no": position,
                    "storage_key": artifact.storage_key,
                    "thumbnail_key": artifact.thumbnail_key,
                    "mime_type": artifact.mime_type,
                    "width": artifact.width,
                    "height": artifact.height,
                    "duration": artifact.duration,
                    "size_bytes": artifact.size_bytes,
                    "checksum": artifact.checksum,
                    "provider_response_digest": digest,
                    "provider_metadata": {
                        "provider": "mock",
                        "source": "fixture",
                        "sourcePath": source_relative,
                        "fixtureKey": fixture_key,
                        "durationSource": duration_source,
                    },
                    "generation_record_id": None,
                },
            )
            versions.append(version)
        return versions

    def _character_for_name(self, name: str) -> Character | None:
        normalized = name.strip()
        for character in self.characters.values():
            if normalized == character.name or normalized in (character.aliases or []):
                return character
        return None

    def _character_ids(self, names: list[str]) -> list[str]:
        result: list[str] = []
        for name in names:
            character = self._character_for_name(name)
            if character is not None and character.id not in result:
                result.append(character.id)
        return result

    def _seed_fixture_media(self) -> None:
        """导入素材目录中的图片与视频；分镜结构由 Markdown 决定。"""

        assert self.project is not None
        for scene_data in self.index.get("scenes", []):
            scene_number = int(scene_data["number"])
            for subshot_data in scene_data.get("subshots", []):
                fixture_key = f"scene:{scene_number}:{subshot_data['key']}"
                keyframe_asset_id = _stable_id(
                    "ast", f"{self.project.id}:keyframe:{fixture_key}"
                )
                keyframe_asset = _ensure(
                    self.db,
                    Asset,
                    keyframe_asset_id,
                    {
                        "project_id": self.project.id,
                        "kind": AssetKind.IMAGE,
                        "source": "fixture",
                        "original_name": Path(subshot_data["images"][0]["path"]).name
                        if subshot_data.get("images")
                        else None,
                        "description": (
                            f"{scene_data['title']} / "
                            f"{subshot_data.get('number', subshot_data['key'])} 关键帧"
                        ),
                        "tags": [
                            "demo",
                            "keyframe",
                            f"场景{scene_number}",
                            subshot_data["key"],
                        ],
                    },
                )
                image_versions = self._seed_image_versions(
                    keyframe_asset,
                    subshot_data.get("images", []),
                    fixture_key=fixture_key,
                )

                video_asset_id = _stable_id(
                    "ast", f"{self.project.id}:video:{fixture_key}"
                )
                video_asset = _ensure(
                    self.db,
                    Asset,
                    video_asset_id,
                    {
                        "project_id": self.project.id,
                        "kind": AssetKind.VIDEO,
                        "source": "fixture",
                        "original_name": Path(subshot_data["videos"][0]["path"]).name
                        if subshot_data.get("videos")
                        else None,
                        "description": (
                            f"{scene_data['title']} / "
                            f"{subshot_data.get('number', subshot_data['key'])} 视频素材"
                        ),
                        "tags": [
                            "demo",
                            "video",
                            f"场景{scene_number}",
                            subshot_data["key"],
                        ],
                    },
                )
                thumbnail_source = None
                if subshot_data.get("images"):
                    thumbnail_source = self.root / subshot_data["images"][0]["path"]
                video_versions = self._seed_video_versions(
                    video_asset,
                    subshot_data.get("videos", []),
                    fixture_key=fixture_key,
                    fallback_duration=float(subshot_data.get("duration") or 3.0),
                    thumbnail_source=thumbnail_source,
                )
                self.media[(scene_number, subshot_data["key"])] = {
                    "keyframe_asset": keyframe_asset,
                    "image_versions": image_versions,
                    "video_asset": video_asset,
                    "video_versions": video_versions,
                }
        self.db.flush()

    def seed_source_scenes(self) -> None:
        assert self.project is not None
        self._seed_fixture_media()
        markdown_path = self.index.get("storyboardMarkdownPath")
        if not markdown_path:
            raise FileNotFoundError("夹具索引缺少 storyboardMarkdownPath")
        storyboards = parse_storyboard_markdown(self.root / markdown_path)
        if not storyboards:
            raise ValueError("分镜 Markdown 未解析出任何场景")

        for scene_data in storyboards:
            number = int(scene_data["number"])
            scene_id = _stable_id("scn", f"{self.project.id}:scene:{number}")
            scene = _ensure(
                self.db,
                Scene,
                scene_id,
                {
                    "project_id": self.project.id,
                    "number": number,
                    "sort_order": number - 1,
                    "title": scene_data["title"],
                    "location": scene_data.get("location"),
                    "characters": [
                        character.name
                        if (character := self._character_for_name(name))
                        else name
                        for name in scene_data.get("characters", [])
                    ],
                    "conflict": scene_data.get("conflict") or "场冲突",
                    "summary": scene_data.get("summary") or "",
                    "confirmed": True,
                },
            )
            self.scenes[number] = scene

            for script_order, script_data in enumerate(scene_data.get("scripts", [])):
                script_number = int(script_data["number"])
                script_id = _stable_id(
                    "scr", f"{scene.id}:script:{script_number}"
                )
                character_ids = self._character_ids(
                    list(script_data.get("characters", []))
                )
                script = _ensure(
                    self.db,
                    Script,
                    script_id,
                    {
                        "scene_id": scene.id,
                        "number": script_number,
                        "sort_order": script_order,
                        "content": script_data["content"],
                        "style": SCRIPT_STYLE,
                        "lighting": SCRIPT_LIGHTING,
                        "color_tone": SCRIPT_COLOR_TONE,
                        "sound_effect": SCRIPT_SOUND,
                        "negative_prompt": SCRIPT_NEGATIVE,
                        "target_duration": float(script_data["target_duration"]),
                        "total_duration": float(script_data["total_duration"]),
                        "character_ids": character_ids,
                        "locked": False,
                        "locked_at": None,
                    },
                )

                media = self.media.get((number, f"s{script_number}"))
                for shot_order, shot_data in enumerate(script_data.get("shots", [])):
                    subshot_id = _stable_id(
                        "sub",
                        f"{script.id}:subshot:{shot_data['number']}",
                    )
                    dialogue_type = DialogueType(
                        str(shot_data.get("dialogue_type") or "none")
                    )
                    subshot = _ensure(
                        self.db,
                        Subshot,
                        subshot_id,
                        {
                            "script_id": script.id,
                            "number": int(shot_data["number"]),
                            "sort_order": shot_order,
                            "start": float(shot_data["start"]),
                            "end": float(shot_data["end"]),
                            "duration": float(shot_data["duration"]),
                            "description": shot_data["description"],
                            "dialogue_type": dialogue_type,
                            "dialogue": shot_data.get("dialogue") or "",
                            "character_ids": None,
                            "shot_size": shot_data.get("shot_size"),
                            "camera_angle": shot_data.get("camera_angle"),
                            "camera_move": shot_data.get("camera_move"),
                            "shot_type": shot_data.get("shot_type"),
                            "image_prompt": shot_data.get("image_prompt") or "",
                        },
                    )
                    if shot_order == 0 and media and media["image_versions"]:
                        self.db.flush()
                        for position, version in enumerate(
                            media["image_versions"], start=1
                        ):
                            self._ensure_reference(
                                target=subshot,
                                target_type=ReferenceTargetType.SUBSHOT,
                                asset=media["keyframe_asset"],
                                version=version,
                                ref_no=position,
                                is_first=position == 1,
                                character_id=None,
                            )

                if media and media["video_versions"]:
                    self.db.flush()
                    _advance_pointer(
                        script,
                        "current_video_version_id",
                        media["video_versions"][0].id,
                    )
        self.db.flush()

    def _ensure_reference(
        self,
        *,
        target: Any,
        target_type: ReferenceTargetType,
        asset: Asset,
        version: AssetVersion,
        ref_no: int,
        is_first: bool,
        character_id: str | None,
    ) -> Reference:
        reference_id = _stable_id(
            "ref", f"{target_type.value}:{target.id}:image:{ref_no}"
        )
        return _ensure(
            self.db,
            Reference,
            reference_id,
            {
                "target_type": target_type,
                "target_id": target.id,
                "asset_id": asset.id,
                "asset_version_id": version.id,
                "character_id": character_id,
                "role": ReferenceRole.KEYFRAME,
                "modality": ReferenceModality.IMAGE,
                "ref_no": ref_no,
                "alias": f"@图{ref_no}",
                "is_first": is_first,
            },
        )

    def counts(self) -> dict[str, int]:
        assert self.project is not None
        project_id = self.project.id
        scene_ids = select(Scene.id).where(Scene.project_id == project_id)
        script_ids = select(Script.id).where(Script.scene_id.in_(scene_ids))
        asset_ids = select(Asset.id).where(Asset.project_id == project_id)

        def count(model: type, *conditions: Any) -> int:
            value = self.db.scalar(
                select(func.count()).select_from(model).where(*conditions)
            )
            return int(value or 0)

        return {
            "projects": count(Project, Project.id == project_id),
            "scenes": count(
                Scene, Scene.project_id == project_id, Scene.deleted_at.is_(None)
            ),
            "characters": count(
                Character,
                Character.project_id == project_id,
                Character.deleted_at.is_(None),
            ),
            "scripts": count(
                Script, Script.scene_id.in_(scene_ids), Script.deleted_at.is_(None)
            ),
            "subshots": count(
                Subshot,
                Subshot.script_id.in_(script_ids),
                Subshot.deleted_at.is_(None),
            ),
            "assets": count(
                Asset, Asset.project_id == project_id, Asset.deleted_at.is_(None)
            ),
            "assetVersions": count(
                AssetVersion,
                AssetVersion.asset_id.in_(asset_ids),
                AssetVersion.deleted_at.is_(None),
            ),
            "references": count(
                Reference,
                Reference.asset_id.in_(asset_ids),
                Reference.deleted_at.is_(None),
            ),
        }


def seed_project(settings: Settings | None = None) -> dict[str, Any]:
    runtime = settings or get_settings()
    root = repository_root()

    # 第一次校验发生在任何数据库/存储写入之前，失败立即中止。
    before = verify_data_manifest(root)
    _index_path, index = write_fixture_index(root)
    runtime.ensure_storage_dir()
    engine = build_engine(runtime.database_url)
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)

    with session_factory() as db:
        seeder = DemoSeeder(
            db,
            root=root,
            storage_dir=Path(runtime.storage_dir),
            index=index,
        )
        project = seeder.seed_project()
        seeder.seed_characters()
        seeder.seed_source_scenes()
        db.flush()
        counts = seeder.counts()
        if (
            counts["scenes"] != 3
            or counts["characters"] != 5
            or counts["scripts"] != 14
            or counts["subshots"] != 30
        ):
            raise RuntimeError(f"seed 数量不符合验收预期: {counts}")

        # 所有复制和数据库变更已完成；提交前再确认原始素材未被修改。
        after = verify_data_manifest(root)
        if before != after:
            raise DataManifestError("seed 前后 manifest 条目不一致")
        db.commit()

    engine.dispose()
    return {
        "projectId": project.id,
        "counts": counts,
        "dataFilesChecked": len(after),
        "storageDir": str(Path(runtime.storage_dir).resolve()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="导入演示项目（幂等）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 摘要")
    args = parser.parse_args()
    try:
        summary = seed_project()
    except DataManifestError as exc:
        print(f"seed 中止：materials/data 校验失败：{exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        counts = summary["counts"]
        print(
            "seed 完成："
            f"项目 1、场景 {counts['scenes']}、角色 {counts['characters']}、"
            f"脚本 {counts['scripts']}、子分镜 {counts['subshots']}、"
            f"素材 {counts['assets']}、版本 {counts['assetVersions']}；"
            f"materials/data 校验 {summary['dataFilesChecked']} 个文件通过"
        )
        print(f"projectId={summary['projectId']}")


if __name__ == "__main__":
    main()
