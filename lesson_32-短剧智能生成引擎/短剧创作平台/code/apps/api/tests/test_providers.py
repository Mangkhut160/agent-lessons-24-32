from pathlib import Path

import pytest
from PIL import Image

from app.config import Settings
from app.domain.errors import DomainError
from app.jobs.runner import JobRunner, get_executor
from app.jobs.service import create_job
from app.models.entities import Job
from app.models.enums import ErrorCode, JobState
from app.providers.base import TextTask, VideoRequest, get_text_provider
from app.providers.fixtures import build_fixture_index, repository_root
from app.providers.mock.executors import register_mock_executors
from app.providers.mock.faults import resolve_fault
from app.providers.mock.text import MockTextProvider
from app.providers.mock.video import MockVideoProvider
from app.providers.volcengine.text import VolcengineTextProvider

JOB_TYPES = (
    "scene.generate",
    "character.sync",
    "script.generate",
    "script.split",
    "keyframe.generate",
    "video.generate",
    "portrait.generate",
)


@pytest.fixture(autouse=True)
def clear_mock_fault_environment(monkeypatch):
    monkeypatch.delenv("MOCK_FAULT_RATE", raising=False)
    monkeypatch.delenv("MOCK_FAULT_TYPE", raising=False)


def test_fixture_index_is_complete_and_portable():
    index = build_fixture_index()
    assert [scene["number"] for scene in index["scenes"]] == [1, 2, 3]
    assert [character["name"] for character in index["characters"]] == [
        "我",
        "加代子",
        "小女孩",
        "演讲者",
        "最高执政官",
    ]
    assert sum(len(scene["subshots"]) for scene in index["scenes"]) == 8
    root = repository_root()

    for character in index["characters"]:
        assert len(character["portraits"]) == 4
        for portrait in character["portraits"]:
            assert (root / portrait["path"]).is_file()
            assert portrait["width"] and portrait["height"]

    for scene in index["scenes"]:
        assert all(
            scene[field]
            for field in ("title", "location", "time", "characters", "conflict", "summary", "body")
        )
        cursor = 0.0
        for subshot in scene["subshots"]:
            assert subshot["description"]
            assert subshot["duration"] > 0
            assert subshot["start"] == pytest.approx(cursor)
            assert subshot["end"] == pytest.approx(cursor + subshot["duration"])
            cursor = subshot["end"]
            assert subshot["images"], f"{subshot['key']} 缺少图片"
            assert subshot["videos"], f"{subshot['key']} 缺少视频"
            for media in [*subshot["images"], *subshot["videos"]]:
                assert (root / media["path"]).is_file()

    acceptance = index["acceptanceScene"]
    assert acceptance["scriptCount"] == 4
    assert acceptance["subshotsPerScript"] == 3
    assert acceptance["reuseExistingAssets"] is True


async def test_text_mock_arbitrary_short_and_long_input_is_deterministic():
    provider = MockTextProvider()
    required = ("title", "location", "time", "characters", "conflict", "summary", "body")

    short = await provider.run(
        TextTask.scene_split,
        {"input": "加代子说：我们必须前进。"},
        {},
        idempotency_key="short-key",
    )
    assert len(short.items) >= 3
    for scene in short.items:
        assert all(scene[field] for field in required)
        assert scene["characters"]

    long_text = (
        "警报响起，加代子与我穿过拥挤的地下城通道。"
        "最高执政官的广播从远处传来，演讲者的声音在墙壁间回响。"
    ) * 12
    assert len(long_text) >= 500
    first = await provider.run(
        TextTask.scene_split, {"input": long_text}, {}, idempotency_key="long-key"
    )
    second = await provider.run(
        TextTask.scene_split, {"input": long_text}, {}, idempotency_key="long-key"
    )
    assert len(first.items) >= 3
    assert first.to_dict() == second.to_dict()
    assert first.provider_response_digest
    assert first.estimated_points == first.actual_points == first.points


def test_fault_priority_hash_and_header_directory():
    assert (
        resolve_fault(
            object_id="object",
            idempotency_key="key",
            mock_fault="content_rejected",
            environ={"MOCK_FAULT_RATE": "1"},
        )
        == "content_rejected"
    )
    assert (
        resolve_fault(
            object_id="object",
            idempotency_key="key",
            environ={"MOCK_FAULT_RATE": "1"},
        )
        == "provider_error"
    )
    assert (
        resolve_fault(
            object_id="object",
            idempotency_key="key",
            headers={"X-Mock-Fault": "insufficient-points"},
            environ={"MOCK_FAULT_RATE": "0"},
        )
        == "insufficient_points"
    )
    assert (
        resolve_fault(
            object_id="object",
            idempotency_key="key",
            fixture_paths=["/tmp/fault-reference_invalid/s1"],
            environ={"MOCK_FAULT_RATE": "0"},
        )
        == "reference_invalid"
    )


def test_live_factory_requires_credentials_and_selects_volcengine_adapter():
    with pytest.raises(DomainError) as caught:
        get_text_provider(
            Settings(generation_mode="live", volc_access_key=None, volc_secret_key=None)
        )
    assert caught.value.code == ErrorCode.PROVIDER_ERROR
    assert "缺少火山引擎凭据" in caught.value.message

    provider = get_text_provider(
        Settings(
            generation_mode="live",
            volc_ark_api_key="test-key",
            volc_text_model="ep-test-text",
        )
    )
    assert isinstance(provider, VolcengineTextProvider)


async def test_keyframe_job_is_persisted_then_stored_and_thumbnail_created(app, settings):
    register_mock_executors()
    assert all(get_executor(job_type) is not None for job_type in JOB_TYPES)
    session_factory = app.state.session_factory

    with session_factory() as db:
        job = create_job(
            db,
            job_type="keyframe.generate",
            payload={"prompt": "地下城入口，加代子回头", "targetId": "subshot_test"},
            idempotency_key="keyframe-job-1",
            estimated_points=3,
            max_attempts=1,
        )
        job_id = job.id
        assert job.state == JobState.QUEUED

    runner = JobRunner(session_factory, settings)
    assert await runner.process_next() is True

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished.state == JobState.SUCCEEDED
        assert finished.progress == 100
        assert finished.result["artifacts"]
        assert finished.result["actualPoints"] == 3
        artifact = finished.result["artifacts"][0]
        original = Path(artifact["storagePath"])
        thumbnail = Path(artifact["thumbnailPath"])
        assert original.is_file()
        assert thumbnail.is_file()
        with Image.open(thumbnail) as image:
            assert image.width == 320
        assert artifact["checksum"]
        assert artifact["providerResponseDigest"]


async def test_scene_generate_job_uses_registered_text_executor(app, settings):
    register_mock_executors()
    session_factory = app.state.session_factory
    with session_factory() as db:
        job = create_job(
            db,
            job_type="scene.generate",
            payload={"input": "第一段剧情。\n\n第二段剧情。\n\n第三段剧情。"},
            idempotency_key="scene-job-1",
            max_attempts=1,
        )
        job_id = job.id

    runner = JobRunner(session_factory, settings)
    await runner.process_next()
    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished.state == JobState.SUCCEEDED
        assert len(finished.result["items"]) >= 3
        assert finished.result["provider"] == "mock"


async def test_video_job_runs_through_runner_and_persists_artifact(app, settings, tmp_path):
    register_mock_executors()
    source = tmp_path / "runner-fixture.mp4"
    source.write_bytes(b"mock-mp4-without-readable-mvhd")
    session_factory = app.state.session_factory
    with session_factory() as db:
        job = create_job(
            db,
            job_type="video.generate",
            payload={
                "prompt": "视频任务测试",
                "scriptId": "script_test",
                "targetDuration": 4.5,
                "timeline": [{"start": 0, "end": 4.5}],
                "fixturePaths": [str(source)],
            },
            idempotency_key="video-job-1",
            estimated_points=5,
            max_attempts=1,
        )
        job_id = job.id
        assert job.state == JobState.QUEUED

    runner = JobRunner(session_factory, settings)
    assert await runner.process_next() is True
    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished.state == JobState.SUCCEEDED
        assert finished.result["actualPoints"] == 5
        artifact = finished.result["artifacts"][0]
        assert artifact["kind"] == "video"
        assert artifact["duration"] == 4.5
        assert Path(artifact["storagePath"]).is_file()


async def test_video_provider_copies_and_uses_timeline_duration_fallback(tmp_path):
    source = tmp_path / "fixture.mp4"
    source.write_bytes(b"mock-mp4-without-readable-mvhd")
    storage = tmp_path / "storage"
    provider = MockVideoProvider(storage, index={"scenes": []})
    request = VideoRequest(
        prompt="视频测试",
        target_id="script_test",
        duration=4.5,
        timeline=[{"start": 0, "end": 4.5}],
        idempotency_key="video-key",
        metadata={"fixturePaths": [str(source)]},
    )
    handle = await provider.submit(request)
    artifacts = await provider.fetch(handle)
    assert len(artifacts) == 1
    assert artifacts[0].duration == 4.5
    assert Path(artifacts[0].storage_path).is_file()
    assert artifacts[0].metadata["durationSource"] == "timeline_fallback"

    request = VideoRequest(
        prompt="多段时间轴",
        target_id="script_timeline",
        duration=9.0,
        timeline=[
            {"start": 0, "end": 3, "duration": 3},
            {"start": 3, "end": 6, "duration": 3},
        ],
        idempotency_key="video-timeline-key",
        metadata={"fixturePaths": [str(source)]},
    )
    handle = await provider.submit(request)
    artifacts = await provider.fetch(handle)
    assert artifacts[0].duration == 6.0
