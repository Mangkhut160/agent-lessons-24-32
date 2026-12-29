import io
import json
import re
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.config import Settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import ImageRequest, TextTask, VideoRequest
from app.providers.volcengine.client import VolcengineClient, _signed_headers
from app.providers.volcengine.image import VolcengineImageProvider
from app.providers.volcengine.text import VolcengineTextProvider
from app.providers.volcengine.video import VolcengineVideoProvider


def live_settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "database_url": f"sqlite:///{tmp_path / 'live.db'}",
        "storage_dir": str(tmp_path / "storage"),
        "generation_mode": "live",
        "volc_ark_api_key": "test-ark-key",
        "volc_text_model": "ep-test-text",
        "volc_image_model": "ep-test-image",
        "volc_video_model": "ep-test-video",
        "volc_base_url": "https://ark.test.invalid/api/v3",
        "volc_timeout_seconds": 5,
        "volc_request_retries": 0,
        "live_max_points_per_job": 100,
    }
    values.update(overrides)
    return Settings(**values)


def json_response(status: int, payload: dict) -> httpx.Response:
    return httpx.Response(status, json=payload, headers={"x-request-id": "req-upstream"})


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 12), (24, 48, 72)).save(buffer, format="PNG")
    return buffer.getvalue()


async def test_volcengine_client_api_key_and_error_mapping(tmp_path):
    seen_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.update(request.headers)
        return json_response(
            400,
            {
                "error": {
                    "code": "InputTextSensitiveContentDetected",
                    "message": "content risk detected",
                }
            },
        )

    settings = live_settings(tmp_path)
    unknown_settings = live_settings(tmp_path, volc_request_retries=0)
    client = VolcengineClient(
        unknown_settings,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(DomainError) as caught:
        await client.request_json("POST", "/chat/completions", {"prompt": "test"})

    assert caught.value.code == ErrorCode.CONTENT_REJECTED
    assert caught.value.details["upstreamCode"] == "InputTextSensitiveContentDetected"
    assert seen_headers["authorization"] == "Bearer test-ark-key"
    assert "test-ark-key" not in json.dumps(caught.value.details)


def test_volcengine_aksk_signature_headers(tmp_path):
    settings = live_settings(
        tmp_path,
        volc_ark_api_key=None,
        volc_access_key="AKTEST",
        volc_secret_key="SKTEST",
    )
    body = json.dumps({"model": "ep", "prompt": "hello"}).encode("utf-8")
    headers = _signed_headers(
        settings,
        "POST",
        "https://ark.test.invalid/api/v3/images/generations",
        body,
    )

    assert headers["Authorization"].startswith("HMAC-SHA256 Credential=AKTEST/")
    assert re.search(r"/cn-beijing/ark/request, SignedHeaders=", headers["Authorization"])
    assert headers["X-Content-Sha256"]
    assert headers["X-Date"].endswith("Z")


async def test_volcengine_text_provider_contract_and_scene_normalization(tmp_path):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        content = json.dumps(
            {
                "scenes": [
                    {
                        "title": "冰封入口",
                        "location": "地下城入口",
                        "time": "警报响起后",
                        "characters": ["我", "加代子"],
                        "conflict": "人群争抢入口",
                        "summary": "入口即将关闭",
                        "body": "加代子从入口探出身形。",
                    }
                ]
            },
            ensure_ascii=False,
        )
        return json_response(
            200,
            {
                "id": "chatcmpl-1",
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            },
        )

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = live_settings(tmp_path)
    provider = VolcengineTextProvider(
        settings,
        client=VolcengineClient(settings, http_client=http_client),
    )
    result = await provider.run(
        TextTask.scene_split,
        {"input": "加代子从入口探出身形。"},
        {"estimatedPoints": 2},
        idempotency_key="text-key",
    )
    await http_client.aclose()

    assert captured["url"].endswith("/api/v3/chat/completions")
    assert captured["headers"]["authorization"] == "Bearer test-ark-key"
    assert captured["body"]["model"] == "ep-test-text"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert result.provider == "volcengine"
    assert result.items[0]["title"] == "冰封入口"
    assert result.items[0]["characters"] == ["我", "加代子"]
    assert result.actual_points == 2


async def test_volcengine_image_provider_submits_downloads_and_stores(tmp_path):
    image_data = png_bytes()
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, str(request.url)))
        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "ep-test-image"
            assert body["n"] == 2
            assert body["size"] == "1024x1024"
            return json_response(
                200,
                {
                    "id": "image-task-1",
                    "data": [
                        {"url": "https://cdn.test.invalid/1.png"},
                        {"url": "https://cdn.test.invalid/2.png"},
                    ],
                },
            )
        return httpx.Response(200, content=image_data, headers={"content-type": "image/png"})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = live_settings(tmp_path)
    provider = VolcengineImageProvider(
        settings,
        storage_dir=tmp_path / "storage",
        client=VolcengineClient(settings, http_client=http_client),
    )
    request = ImageRequest(
        prompt="雾中的冰城",
        target_id="subshot-1",
        count=2,
        idempotency_key="image-key",
    )
    handle = await provider.submit(request)
    status = await provider.poll(handle)
    artifacts = await provider.fetch(handle)
    await http_client.aclose()

    assert status.state == "succeeded"
    assert len(artifacts) == 2
    assert all(Path(item.storage_path).is_file() for item in artifacts)
    assert all(item.thumbnail_path and Path(item.thumbnail_path).is_file() for item in artifacts)
    assert [method for method, _url in requests] == ["POST", "GET", "GET"]


async def test_volcengine_video_provider_lifecycle_cancel_and_transfer(tmp_path):
    video_data = b"mock-live-mp4-without-mvhd"
    poll_count = {"value": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "ep-test-video"
            assert body["duration"] == 5.0
            content = body["content"]
            assert content[0] == {"type": "text", "text": "冰面上的人物"}
            assert any(item["type"] == "image_url" for item in content)
            assert any(item["type"] == "video_url" for item in content)
            return json_response(200, {"id": "video-task-1"})
        if request.method == "GET" and "cdn.test.invalid" in str(request.url):
            return httpx.Response(200, content=video_data, headers={"content-type": "video/mp4"})
        if request.method == "GET":
            poll_count["value"] += 1
            if poll_count["value"] == 1:
                return json_response(200, {"id": "video-task-1", "status": "running"})
            return json_response(
                200,
                {
                    "id": "video-task-1",
                    "status": "succeeded",
                    "content": {"video_url": "https://cdn.test.invalid/1.mp4"},
                },
            )
        if request.method == "DELETE":
            return json_response(200, {"id": "video-task-1", "status": "canceled"})
        return json_response(404, {"error": {"message": "not found"}})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = live_settings(tmp_path)
    provider = VolcengineVideoProvider(
        settings,
        storage_dir=tmp_path / "storage",
        client=VolcengineClient(settings, http_client=http_client),
    )
    request = VideoRequest(
        prompt="冰面上的人物",
        target_id="script-1",
        duration=5,
        aspect_ratio="9:16",
        idempotency_key="video-key",
        references=[
            {"modality": "image", "url": "https://cdn.test.invalid/frame.png"},
            {"modality": "video", "url": "https://cdn.test.invalid/motion.mp4"},
        ],
    )
    handle = await provider.submit(request)
    running = await provider.poll(handle)
    succeeded = await provider.poll(handle)
    artifacts = await provider.fetch(handle)

    assert running.state == "running"
    assert succeeded.state == "succeeded"
    assert len(artifacts) == 1
    assert Path(artifacts[0].storage_path).read_bytes() == video_data

    canceled_handle = await provider.submit(request)
    await provider.cancel(canceled_handle)
    canceled = await provider.poll(canceled_handle)
    assert canceled.state == "canceled"
    assert await provider.fetch(canceled_handle) == []
    await http_client.aclose()
