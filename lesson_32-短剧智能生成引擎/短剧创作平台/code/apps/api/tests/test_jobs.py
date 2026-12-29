import asyncio

import pytest
from fastapi import Depends, Request
from fastapi.testclient import TestClient
from pydantic import Field
from sqlalchemy import select

from app.api.deps import get_db
from app.api.serializers import job_data
from app.domain.errors import DomainError
from app.jobs.runner import JobRunner, register_executor
from app.jobs.service import cancel_job, create_job, get_or_create_job, hash_request_body
from app.models.entities import Job, Project
from app.models.enums import ErrorCode, JobState
from app.schemas.common import APIModel


class JobCreatePayload(APIModel):
    project_id: str | None = None
    job_type: str = "test.idempotency"
    payload: dict = Field(default_factory=dict)
    estimated_points: int = 0


def install_test_job_route(app):
    def create_test_job(
        body: JobCreatePayload,
        request: Request,
        db=Depends(get_db),
    ):
        key = request.headers.get("Idempotency-Key", "")
        job = create_job(
            db,
            job_type=body.job_type,
            payload=body.payload,
            idempotency_key=key,
            project_id=body.project_id,
            estimated_points=body.estimated_points,
            max_attempts=1,
        )
        return {"data": job_data(job), "message": "ok", "requestId": request.state.request_id}

    app.add_api_route("/__test__/jobs", create_test_job, methods=["POST"])


def install_retry_source(
    app,
    *,
    state: JobState,
    job_type: str = "test.manual.retry",
    estimated_points: int = 17,
):
    payload = {
        "prompt": "雨夜重逢",
        "params": {"seed": 7, "references": ["@图1", "@视频1"]},
    }
    with app.state.session_factory() as db:
        project = Project(name="重试项目", original_text="")
        db.add(project)
        db.flush()
        job = create_job(
            db,
            job_type=job_type,
            payload=payload,
            idempotency_key=f"idem_retry_source_{state.value}",
            project_id=project.id,
            estimated_points=estimated_points,
            max_attempts=2,
        )
        job.request_hash = hash_request_body(
            {"route": "test.jobs.retry", "objectId": job.id, "body": payload}
        )
        job.state = state
        job.progress = 40
        job.error_code = (
            ErrorCode.PROVIDER_ERROR.value if state == JobState.FAILED else None
        )
        job.error_message = "模拟生成失败" if state == JobState.FAILED else None
        job.result = {"preservedArtifactIds": ["asset_preserved"]}
        job.released_points = (
            estimated_points if state == JobState.CANCELED else 0
        )
        db.commit()
        return {
            "id": job.id,
            "project_id": job.project_id,
            "job_type": job.job_type,
            "payload": payload,
            "idempotency_key": job.idempotency_key,
            "request_hash": job.request_hash,
            "estimated_points": job.estimated_points,
            "released_points": job.released_points,
            "progress": job.progress,
            "revision": job.revision,
        }


def test_idempotency_same_body_and_conflicting_body(app):
    install_test_job_route(app)
    client = TestClient(app)  # 不进入 lifespan，避免后台 runner 消费测试任务。
    headers = {"Idempotency-Key": "idem_test_001"}
    body = {"jobType": "test.idempotency", "payload": {"prompt": "同一请求"}}

    first = client.post("/__test__/jobs", json=body, headers=headers)
    second = client.post("/__test__/jobs", json=body, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["data"]["jobId"] == second.json()["data"]["jobId"]

    conflict = client.post(
        "/__test__/jobs",
        json={"jobType": "test.idempotency", "payload": {"prompt": "不同请求"}},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["data"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert conflict.json()["requestId"]


async def test_job_lifecycle_success_and_result(app):
    job_type = "test.lifecycle.success"

    async def executor(context):
        await context.report_progress(50)
        return {"assetVersionId": "av_test_1", "actualPoints": 7}

    register_executor(job_type, executor)

    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type=job_type,
            payload={"prompt": "生成一个镜头"},
            idempotency_key="idem_lifecycle_success",
            estimated_points=12,
            max_attempts=1,
        )
        job_id = job.id

    runner = JobRunner(app.state.session_factory, app.state.settings)
    processed = await runner.process_next()
    assert processed is True

    with app.state.session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished.state == JobState.SUCCEEDED
        assert finished.progress == 100
        assert finished.result["assetVersionId"] == "av_test_1"
        assert finished.result["actualPoints"] == 7
        assert finished.attempt == 1
        assert finished.started_at is not None
        assert finished.finished_at is not None


def test_duplicate_key_returns_same_job_and_direct_conflict(app):
    with app.state.session_factory() as db:
        first, created = get_or_create_job(
            db,
            job_type="test.direct.idem",
            payload={"a": 1},
            idempotency_key="idem_direct_001",
        )
        assert created is True
        second, created_again = get_or_create_job(
            db,
            job_type="test.direct.idem",
            payload={"a": 1},
            idempotency_key="idem_direct_001",
        )
        assert created_again is False
        assert second.id == first.id

        try:
            get_or_create_job(
                db,
                job_type="test.direct.idem",
                payload={"a": 2},
                idempotency_key="idem_direct_001",
            )
        except DomainError as exc:
            assert exc.code == ErrorCode.IDEMPOTENCY_CONFLICT
            assert exc.status_code == 409
        else:
            raise AssertionError("同键不同体必须冲突")


def test_cancel_queued_releases_estimated_points(app):
    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type="test.cancel.queued",
            payload={},
            idempotency_key="idem_cancel_queued",
            estimated_points=23,
        )
        canceled = cancel_job(db, job.id)
        assert canceled.state == JobState.CANCELED
        assert canceled.released_points == 23
        assert canceled.finished_at is not None

        # 重复取消已取消任务保持幂等。
        again = cancel_job(db, job.id)
        assert again.state == JobState.CANCELED


async def test_cancel_running_job_sets_flag_and_final_state(app):
    job_type = "test.cancel.running"
    started = asyncio.Event()

    async def executor(context):
        started.set()
        # 模拟尚未结束的 Provider 调用，等待 runner 的取消检查。
        await asyncio.sleep(30)

    register_executor(job_type, executor)
    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type=job_type,
            payload={},
            idempotency_key="idem_cancel_running",
            estimated_points=11,
            max_attempts=1,
        )
        job_id = job.id

    runner = JobRunner(app.state.session_factory, app.state.settings)
    processing = asyncio.create_task(runner.process_next())
    await asyncio.wait_for(started.wait(), timeout=1)

    with app.state.session_factory() as db:
        cancel_job(db, job_id)
        running = db.get(Job, job_id)
        assert running.cancel_requested is True
        assert running.state == JobState.RUNNING

    await asyncio.wait_for(processing, timeout=3)
    with app.state.session_factory() as db:
        canceled = db.get(Job, job_id)
        assert canceled.state == JobState.CANCELED
        assert canceled.finished_at is not None
        # 运行中取消不回退已产生的预估消耗。
        assert canceled.released_points == 0


def test_recover_running_job_increments_attempt(app):
    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type="test.recover",
            payload={},
            idempotency_key="idem_recover",
        )
        job.state = JobState.RUNNING
        job.attempt = 2
        db.commit()
        job_id = job.id

    runner = JobRunner(app.state.session_factory, app.state.settings)
    recovered = runner.recover_interrupted()
    assert recovered == 1

    with app.state.session_factory() as db:
        restored = db.get(Job, job_id)
        assert restored.state == JobState.QUEUED
        assert restored.attempt == 3


async def test_unregistered_executor_fails_with_clear_error(app):
    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type="test.not.registered",
            payload={},
            idempotency_key="idem_not_registered",
            max_attempts=1,
        )
        job_id = job.id

    runner = JobRunner(app.state.session_factory, app.state.settings)
    await runner.process_next()

    with app.state.session_factory() as db:
        failed = db.get(Job, job_id)
        assert failed.state == JobState.FAILED
        assert failed.error_code == ErrorCode.PROVIDER_ERROR.value
        assert "尚未注册执行器" in failed.error_message


async def test_failed_job_retries_once_when_enabled(app):
    app.state.settings.job_auto_retry = True
    job_type = "test.retry.once"
    calls = {"count": 0}

    async def failing_executor(context):
        calls["count"] += 1
        raise RuntimeError("模拟 Provider 失败")

    register_executor(job_type, failing_executor)
    with app.state.session_factory() as db:
        job = create_job(
            db,
            job_type=job_type,
            payload={},
            idempotency_key="idem_retry_once",
            max_attempts=2,
        )
        job_id = job.id

    runner = JobRunner(app.state.session_factory, app.state.settings)
    await runner.process_next()
    with app.state.session_factory() as db:
        assert db.get(Job, job_id).state == JobState.QUEUED

    await runner.process_next()
    with app.state.session_factory() as db:
        failed = db.get(Job, job_id)
        assert failed.state == JobState.FAILED
        assert failed.attempt == 2
    assert calls["count"] == 2


@pytest.mark.parametrize("state", [JobState.FAILED, JobState.CANCELED])
def test_retry_creates_new_persistent_job_and_preserves_source(app, state):
    source = install_retry_source(app, state=state)
    client = TestClient(app)  # 不进入 lifespan，避免后台 runner 抢先消费新任务。

    response = client.post(f"/jobs/{source['id']}/retry")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["message"] == "重试任务已入队"
    assert body["requestId"]
    retried_data = body["data"]
    assert retried_data["id"] == retried_data["jobId"]
    assert retried_data["id"] != source["id"]
    assert retried_data["state"] == "queued"
    assert retried_data["estimatedPoints"] == source["estimated_points"]
    assert retried_data["releasedPoints"] == 0

    with app.state.session_factory() as db:
        original = db.get(Job, source["id"])
        retried = db.get(Job, retried_data["id"])
        assert original is not None
        assert retried is not None

        assert original.state == state
        assert original.progress == source["progress"]
        assert original.revision == source["revision"]
        assert original.request_hash == source["request_hash"]
        assert original.estimated_points == source["estimated_points"]
        assert original.released_points == source["released_points"]
        assert original.result == {"preservedArtifactIds": ["asset_preserved"]}

        assert retried.state == JobState.QUEUED
        assert retried.job_type == source["job_type"]
        assert retried.project_id == source["project_id"]
        assert retried.payload == source["payload"]
        assert retried.request_hash == source["request_hash"]
        assert retried.estimated_points == source["estimated_points"]
        assert retried.released_points == 0
        assert retried.idempotency_key != source["idempotency_key"]
        assert retried.result == {}
        assert retried.attempt == 0
        assert retried.max_attempts == 2
        assert retried.cancel_requested is False
        assert retried.error_code is None
        assert retried.error_message is None


@pytest.mark.parametrize(
    "state", [JobState.QUEUED, JobState.RUNNING, JobState.SUCCEEDED]
)
def test_retry_rejects_non_retryable_job_state(app, state):
    source = install_retry_source(app, state=state)
    client = TestClient(app)

    response = client.post(f"/jobs/{source['id']}/retry")

    assert response.status_code == 409
    body = response.json()
    assert body["data"]["code"] == "VALIDATION_ERROR"
    assert body["data"]["details"]["jobId"] == source["id"]
    assert body["data"]["details"]["state"] == state.value
    assert body["requestId"]
    with app.state.session_factory() as db:
        assert len(db.scalars(select(Job)).all()) == 1
        assert db.get(Job, source["id"]).state == state


def test_retry_missing_job_returns_not_found(app):
    client = TestClient(app)

    response = client.post("/jobs/job_missing/retry")

    assert response.status_code == 404
    body = response.json()
    assert body["data"]["code"] == "NOT_FOUND"
    assert body["requestId"]


def test_repeated_retry_never_reuses_job_id(app):
    source = install_retry_source(app, state=JobState.FAILED)
    client = TestClient(app)

    first = client.post(f"/jobs/{source['id']}/retry")
    second = client.post(f"/jobs/{source['id']}/retry")

    assert first.status_code == 200
    assert second.status_code == 200
    first_id = first.json()["data"]["id"]
    second_id = second.json()["data"]["id"]
    assert first_id not in {source["id"], second_id}
    assert second_id != source["id"]

    with app.state.session_factory() as db:
        jobs = db.scalars(select(Job)).all()
        assert len(jobs) == 3
        assert len({job.id for job in jobs}) == 3
        assert len({job.idempotency_key for job in jobs}) == 3
        assert db.get(Job, source["id"]).state == JobState.FAILED


async def test_retried_job_can_be_consumed_by_runner(app):
    job_type = "test.manual.retry.runner"

    async def executor(context):
        return {"actualPoints": 6, "retried": True}

    register_executor(job_type, executor)
    source = install_retry_source(app, state=JobState.FAILED, job_type=job_type)
    response = TestClient(app).post(f"/jobs/{source['id']}/retry")
    assert response.status_code == 200
    retried_id = response.json()["data"]["jobId"]

    runner = JobRunner(app.state.session_factory, app.state.settings)
    assert await runner.process_next() is True

    with app.state.session_factory() as db:
        original = db.get(Job, source["id"])
        retried = db.get(Job, retried_id)
        assert original.state == JobState.FAILED
        assert original.revision == source["revision"]
        assert retried.state == JobState.SUCCEEDED
        assert retried.attempt == 1
        assert retried.result["actualPoints"] == 6
