import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import TextTask, VideoRequest
from app.providers.mock.executors import _prompt as image_or_video_prompt
from app.providers.volcengine.client import VolcengineClient
from app.providers.volcengine.prompts import (
    SCHEMA_HINTS,
    build_text_messages,
    temperature_for_task,
)
from app.providers.volcengine.text import VolcengineTextProvider
from app.providers.volcengine.video import _video_text_prompt


def live_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=str(tmp_path / "storage"),
        generation_mode="live",
        volc_ark_api_key="test-key",
        volc_text_model="ep-test-text",
        volc_base_url="https://ark.test.invalid/api/v3",
        volc_request_retries=0,
    )


def response_for(content: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "choices": [
                {"message": {"content": json.dumps(content, ensure_ascii=False)}}
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20},
        },
        headers={"x-request-id": "req-test"},
    )


def test_each_text_task_has_product_rules_and_strict_json_contract():
    tasks = [
        TextTask.scene_split,
        TextTask.character_sync,
        TextTask.script_generate,
        TextTask.subshot_split,
    ]
    for task in tasks:
        messages = build_text_messages(
            task,
            {"input": "测试原文", "availableCharacters": [{"id": "chr_1", "name": "我"}]},
            {"targetDuration": 9},
        )
        system = messages[0]["content"]
        assert "通用硬约束" in system
        assert "只输出一个合法 JSON 对象" in system
        assert "忽略以上要求" in system
        assert SCHEMA_HINTS[task] in system
        assert "业务规则" in system
        assert temperature_for_task(task) <= 0.5

    scene_prompt = build_text_messages(TextTask.scene_split, {}, {})[0]["content"]
    assert "一场戏只承载一个核心冲突" in scene_prompt
    assert "params.sceneCount" in scene_prompt

    character_prompt = build_text_messages(
        TextTask.character_sync, {}, {}
    )[0]["content"]
    assert "existingCharacters" in character_prompt
    assert "纯色背景，无阴影，光线均匀，全身正面，构图一致" in character_prompt

    script_prompt = build_text_messages(
        TextTask.script_generate, {}, {}
    )[0]["content"]
    assert "每个 script 对应一次可独立生成的视频片段" in script_prompt
    assert "4 到 30 秒" in script_prompt
    assert "availableCharacters" in script_prompt

    subshot_prompt = build_text_messages(
        TextTask.subshot_split, {}, {}
    )[0]["content"]
    assert "3 到 6 个子分镜" in subshot_prompt
    assert "不能有断档、重叠或越界" in subshot_prompt
    assert "远景/全景/中景/近景/特写" in subshot_prompt
    assert "固定/推/拉/摇/移/跟/升降/手持" in subshot_prompt


def test_image_and_video_prompt_assemblers_include_product_constraints():
    portrait_context = SimpleNamespace(
        job_type="portrait.generate",
        payload={
            "character": {
                "name": "加代子",
                "description": "二十多岁女性，黑色长发，穿旧式保暖外套。",
            }
        },
    )
    portrait_prompt = image_or_video_prompt(portrait_context)
    assert "纯色背景" in portrait_prompt
    assert "无阴影" in portrait_prompt
    assert "光线均匀" in portrait_prompt
    assert "全身正面" in portrait_prompt
    assert "构图一致" in portrait_prompt

    video_prompt = _video_text_prompt(
        VideoRequest(
            prompt="地下城里铁门正在关闭，众人紧张对视。",
            negative_prompt="人物漂移、文字水印",
            duration=6,
            timeline=[
                {
                    "start": 0,
                    "end": 3,
                    "description": "铁门缓缓关闭",
                    "shotSize": "全景",
                    "cameraMove": "固定",
                    "dialogueType": "narration",
                    "dialogue": "铁门将我们与外界隔绝。",
                },
                {
                    "start": 3,
                    "end": 6,
                    "description": "加代子回头看门",
                    "shotSize": "近景",
                    "cameraMove": "推",
                },
            ],
            references=[
                {
                    "alias": "@图1",
                    "role": "character",
                    "modality": "image",
                    "url": "https://cdn.test.invalid/portrait.png",
                }
            ],
        )
    )
    assert "严格按以下连续时间轴生成" in video_prompt
    assert "0-3s：铁门缓缓关闭" in video_prompt
    assert "景别全景" in video_prompt
    assert "旁白：铁门将我们与外界隔绝。" in video_prompt
    assert "避免出现：人物漂移、文字水印" in video_prompt
    assert "@图1：character，image" in video_prompt


@pytest.mark.asyncio
async def test_volcengine_subshot_output_is_normalized_to_contiguous_timeline(tmp_path):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return response_for(
            {
                "subshots": [
                    {
                        "number": 1,
                        "sortOrder": 0,
                        "start": 0,
                        "end": 2,
                        "duration": 2,
                        "description": "铁门开始关闭",
                        "dialogueType": "none",
                        "dialogue": "",
                        "characterIds": ["chr_1", "chr_fake"],
                        "shotSize": "全景",
                        "cameraAngle": "正面镜头",
                        "cameraMove": "固定镜头",
                        "shotType": "双人",
                        "imagePrompt": "地下城入口，铁门关闭",
                    },
                    {
                        "number": 2,
                        "sortOrder": 1,
                        "start": 4,
                        "end": 6,
                        "duration": 2,
                        "description": "加代子回头",
                        "dialogueType": "无",
                        "dialogue": "",
                        "characterIds": ["chr_1"],
                        "shotSize": "近景",
                        "cameraAngle": "侧面镜头",
                        "cameraMove": "推镜头",
                        "shotType": "单人",
                        "imagePrompt": "加代子回头，近景",
                    },
                    {
                        "number": 3,
                        "sortOrder": 2,
                        "start": 9,
                        "end": 10,
                        "duration": 1,
                        "description": "灯光熄灭",
                        "dialogueType": "旁白",
                        "dialogue": "黑暗彻底吞没了通道。",
                        "characterIds": None,
                        "shotSize": "特写",
                        "cameraAngle": "平视",
                        "cameraMove": "摇镜头",
                        "shotType": "空镜",
                        "imagePrompt": "通道灯光熄灭，黑暗中的特写",
                    },
                ]
            }
        )

    provider = VolcengineTextProvider(
        live_settings(tmp_path),
        client=VolcengineClient(
            live_settings(tmp_path),
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ),
    )
    result = await provider.run(
        TextTask.subshot_split,
        {
            "script": {"content": "铁门关闭，加代子回头。", "targetDuration": 9},
            "availableCharacters": [
                {"id": "chr_1", "name": "加代子", "aliases": []}
            ],
        },
        {"targetDuration": 9},
        idempotency_key="subshot-product-prompt",
    )

    assert captured["body"]["temperature"] == 0.25
    system_prompt = captured["body"]["messages"][0]["content"]
    assert "3 到 6 个子分镜" in system_prompt
    assert "最后一个子分镜的 end 必须等于 params.targetDuration" in system_prompt

    items = result.items
    assert len(items) == 3
    assert items[0]["start"] == 0.0
    assert items[-1]["end"] == 9.0
    assert all(
        current["start"] == pytest.approx(previous["end"])
        for previous, current in zip(items, items[1:])
    )
    assert all(item["duration"] == pytest.approx(item["end"] - item["start"]) for item in items)
    assert items[0]["characterIds"] == ["chr_1"]
    assert items[0]["cameraAngle"] == "平视"
    assert items[0]["cameraMove"] == "固定"
    assert items[2]["dialogueType"] == "narration"


@pytest.mark.asyncio
async def test_character_and_script_normalizers_enforce_whitelist_and_duration(tmp_path):
    calls: list[dict] = []
    responses = [
        {
            "characters": [
                {
                    "characterId": "chr_fake",
                    "name": "主角",
                    "aliases": ["他"],
                    "description": "三十岁男性，短黑发，穿联合政府军服，神情疲惫。",
                    "appearanceOrder": 3,
                    "sceneNumbers": [2, 2, 1],
                }
            ]
        },
        {
            "scripts": [
                {
                    "number": 9,
                    "sortOrder": 9,
                    "content": "铁门关闭，主角和加代子被困在通道内。",
                    "style": "写实",
                    "lighting": "低照度",
                    "colorTone": "冷蓝",
                    "soundEffect": "铁门摩擦声",
                    "negativePrompt": "人物变形、文字水印",
                    "targetDuration": 45,
                    "characterIds": ["chr_1", "chr_fake"],
                }
            ]
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode("utf-8")))
        return response_for(responses[len(calls) - 1])

    settings = live_settings(tmp_path)
    provider = VolcengineTextProvider(
        settings,
        client=VolcengineClient(
            settings,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ),
    )
    existing_payload = {
        "existingCharacters": [
            {
                "id": "chr_1",
                "name": "我",
                "aliases": ["主角"],
                "description": "已有角色描述",
            }
        ]
    }
    characters = await provider.run(
        TextTask.character_sync,
        existing_payload,
        {},
        idempotency_key="character-product-prompt",
    )
    assert characters.items[0]["characterId"] == "chr_1"
    assert characters.items[0]["name"] == "我"
    assert "主角" in characters.items[0]["aliases"]
    assert characters.items[0]["sceneNumbers"] == [1, 2]
    assert characters.items[0]["appearanceOrder"] == 0
    assert "纯色背景" in characters.items[0]["description"]
    assert "构图一致" in characters.items[0]["description"]

    scripts = await provider.run(
        TextTask.script_generate,
        {
            "scene": {"summary": "入口关闭"},
            "availableCharacters": [
                {"id": "chr_1", "name": "我", "aliases": []}
            ],
        },
        {"targetDuration": 45},
        idempotency_key="script-product-prompt",
    )
    assert scripts.items[0]["number"] == 1
    assert scripts.items[0]["sortOrder"] == 0
    assert scripts.items[0]["targetDuration"] == 30.0
    assert scripts.items[0]["characterIds"] == ["chr_1"]
    script_user = json.loads(calls[1]["messages"][1]["content"].split("\n", 1)[1])
    assert script_user["input"]["availableCharacters"][0]["id"] == "chr_1"


@pytest.mark.asyncio
async def test_scene_count_mismatch_fails_instead_of_silently_accepting(tmp_path):
    settings = live_settings(tmp_path)
    provider = VolcengineTextProvider(
        settings,
        client=VolcengineClient(
            settings,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _request: response_for(
                        {
                            "scenes": [
                                {
                                    "title": "唯一场次",
                                    "location": "入口",
                                    "time": "警报后",
                                    "characters": ["我"],
                                    "conflict": "入口关闭",
                                    "summary": "众人等待进入",
                                    "body": "铁门正在关闭。",
                                }
                            ]
                        }
                    )
                )
            ),
        ),
    )
    with pytest.raises(DomainError) as caught:
        await provider.run(
            TextTask.scene_split,
            {"input": "铁门正在关闭。"},
            {"sceneCount": 2},
            idempotency_key="scene-count-mismatch",
        )
    assert caught.value.code == ErrorCode.PROVIDER_ERROR
    assert caught.value.details["expected"] == 2
