from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.db import build_engine, build_session_factory
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    Project,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import AssetKind
from app.providers.fixtures import (
    MANIFEST_RELATIVE_PATH,
    repository_root,
    verify_data_manifest,
)
from app.seed import seed_project


def _revision_sums(db) -> dict[str, int]:
    result = {}
    for model in (Project, Scene, Character, Script, Subshot, Asset, AssetVersion):
        value = db.scalar(select(func.sum(model.revision)))
        result[model.__tablename__] = int(value or 0)
    return result


def test_seed_idempotent_complete_and_data_manifest_unchanged(settings):
    root = repository_root()
    manifest_path = root / MANIFEST_RELATIVE_PATH
    manifest_before = manifest_path.read_bytes()

    first = seed_project(settings)
    assert first["counts"] == {
        "projects": 1,
        "scenes": 3,
        "characters": 5,
        "scripts": 14,
        "subshots": 30,
        "assets": 21,
        "assetVersions": 39,
        "references": 9,
    }
    assert first["dataFilesChecked"] == 42

    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)
    try:
        with session_factory() as db:
            project = db.get(Project, first["projectId"])
            assert project.name == "流浪地球·逃逸时代"
            assert len(project.original_text) > 500
            assert all(scene.confirmed for scene in db.scalars(select(Scene)).all())

            characters = db.scalars(select(Character)).all()
            assets = db.scalars(select(Asset)).all()
            portrait_assets = [asset for asset in assets if "portrait" in asset.tags]
            assert len(portrait_assets) == 5
            for character in characters:
                portrait = next(
                    asset for asset in portrait_assets if character.name in asset.tags
                )
                assert len(portrait.versions) == 4
                assert character.current_version_id in {
                    version.id for version in portrait.versions
                }

            scene_one = db.scalar(select(Scene).where(Scene.number == 1))
            scene_two = db.scalar(select(Scene).where(Scene.number == 2))
            scene_three = db.scalar(select(Scene).where(Scene.number == 3))
            assert scene_one is not None
            assert scene_one.title == "地下城关闭与流星轰炸"
            assert scene_two is not None
            assert scene_two.title == "灰色世界的苏醒"
            assert scene_three is not None
            assert scene_three.title == "黑暗中的希望之光"

            scripts = db.scalars(
                select(Script)
                .where(Script.scene_id == scene_one.id)
                .order_by(Script.number.asc())
            ).all()
            assert len(scripts) == 5
            first_script = scripts[0]
            assert "分镜1：铁门关闭" in first_script.content
            assert first_script.character_ids
            assert first_script.current_video_version_id
            first_subshots = db.scalars(
                select(Subshot)
                .where(Subshot.script_id == first_script.id)
                .order_by(Subshot.sort_order.asc())
            ).all()
            assert len(first_subshots) == 3
            assert [item.duration for item in first_subshots] == [3.0, 3.0, 4.0]

            # 只有主分镜块、没有详细镜头块时，保留一个基于原文画面的兜底子分镜。
            fallback_script = scripts[3]
            fallback_subshots = db.scalars(
                select(Subshot).where(Subshot.script_id == fallback_script.id)
            ).all()
            assert len(fallback_subshots) == 1
            assert fallback_subshots[0].description

            for script in scripts:
                subshots = db.scalars(
                    select(Subshot)
                    .where(Subshot.script_id == script.id)
                    .order_by(Subshot.sort_order.asc())
                ).all()
                assert subshots
                cursor = 0.0
                for subshot in subshots:
                    assert subshot.start == pytest.approx(cursor)
                    assert subshot.end > subshot.start
                    assert subshot.duration == pytest.approx(subshot.end - subshot.start)
                    assert subshot.description and subshot.image_prompt
                    cursor = subshot.end
                assert 3 <= script.target_duration <= 30
                assert cursor == pytest.approx(script.target_duration)
                assert script.total_duration == pytest.approx(cursor)

            versions = db.scalars(select(AssetVersion)).all()
            for version in versions:
                stored = Path(settings.storage_dir) / version.storage_key
                assert stored.is_file()
                if version.asset.kind == AssetKind.IMAGE:
                    assert version.thumbnail_key
                    assert (Path(settings.storage_dir) / version.thumbnail_key).is_file()

            revisions_after_first = _revision_sums(db)

        second = seed_project(settings)
        assert second["counts"] == first["counts"]
        with session_factory() as db:
            assert _revision_sums(db) == revisions_after_first
    finally:
        engine.dispose()

    assert manifest_path.read_bytes() == manifest_before
    assert len(verify_data_manifest(root)) == 42
