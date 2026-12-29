from pathlib import Path

from app.domain.storyboard_markdown import parse_storyboard_markdown
from app.providers.fixtures import repository_root


MARKDOWN = (
    repository_root()
    / "../materials/data/流浪地球-第二章-逃逸时代/"
    "流浪地球第一章-逃逸时代.md"
).resolve()


def test_storyboard_markdown_preserves_scene_script_and_shot_hierarchy():
    scenes = parse_storyboard_markdown(MARKDOWN)

    assert [scene["number"] for scene in scenes] == [1, 2, 3]
    assert [scene["title"] for scene in scenes] == [
        "地下城关闭与流星轰炸",
        "灰色世界的苏醒",
        "黑暗中的希望之光",
    ]
    assert [len(scene["scripts"]) for scene in scenes] == [5, 4, 5]
    assert [
        sum(len(script["shots"]) for script in scene["scripts"])
        for scene in scenes
    ] == [11, 8, 11]

    first_script = scenes[0]["scripts"][0]
    assert first_script["title"] == "铁门关闭"
    assert first_script["total_duration"] == 10.0
    assert [shot["number"] for shot in first_script["shots"]] == [1, 2, 3]
    assert [shot["duration"] for shot in first_script["shots"]] == [3.0, 3.0, 4.0]
    assert first_script["shots"][0]["shot_size"] == "全景"
    assert first_script["shots"][0]["camera_move"] == "固定"
    assert first_script["shots"][0]["dialogue_type"] == "narration"
    assert "铁门隆隆关闭" in first_script["shots"][0]["dialogue"]

    # 场景2分镜1有两组镜头方案，只采用第一组，不能把一个分镜误拆成六个子分镜。
    second_scene_first = scenes[1]["scripts"][0]
    assert len(second_scene_first["shots"]) == 3
    assert second_scene_first["shots"][0]["description"].startswith("主角和加代子")

    # 没有详细镜头块的原文分镜仍保留一个可编辑子分镜，避免整行无内容可操作。
    fallback = scenes[0]["scripts"][3]
    assert fallback["title"] == "流星的震动"
    assert len(fallback["shots"]) == 1
    assert fallback["shots"][0]["description"]
    assert fallback["shots"][0]["dialogue"]
