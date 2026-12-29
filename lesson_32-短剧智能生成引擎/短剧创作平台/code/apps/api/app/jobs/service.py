import hashlib
import json
from copy import deepcopy
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.errors import DomainError, not_found, validation_error
from app.models.base import utcnow
from app.models.entities import Job
from app.models.enums import ErrorCode, JobState


def hash_request_body(payload: Any) -> str:
    try:
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except TypeError as exc:
        raise validation_error("请求体必须是可 JSON 序列化的数据") from exc
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_job(db: Session, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise not_found("任务", job_id)
    return job


def _same_request(job: Job, *, job_type: str, project_id: str | None, request_hash: str) -> bool:
    return (
        job.request_hash == request_hash
        and job.job_type == job_type
        and job.project_id == project_id
    )


def replay_existing_job(
    db: Session,
    *,
    idempotency_key: str,
    job_type: str,
    project_id: str | None,
    request_fingerprint: Any,
) -> Job | None:
    """CAS 校验前先处理同键重试，避免任务完成后资源 revision 已变化导致无法幂等返回。"""

    existing = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
    if existing is None:
        return None
    request_hash = hash_request_body(request_fingerprint)
    if not _same_request(
        existing,
        job_type=job_type,
        project_id=project_id,
        request_hash=request_hash,
    ):
        raise DomainError(
            ErrorCode.IDEMPOTENCY_CONFLICT,
            "同一 Idempotency-Key 不能用于不同请求",
            details={"jobId": existing.id},
        )
    return existing


def get_or_create_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    idempotency_key: str,
    project_id: str | None = None,
    estimated_points: int = 0,
    max_attempts: int = 2,
    request_fingerprint: Any | None = None,
    commit: bool = True,
) -> tuple[Job, bool]:
    """创建持久化任务并处理幂等；并发插入冲突时回读旧任务。"""

    key = (idempotency_key or "").strip()
    if not key:
        raise validation_error("生成接口必须携带 Idempotency-Key 请求头")
    if len(key) > 200:
        raise validation_error("Idempotency-Key 长度不能超过 200")
    if estimated_points < 0:
        raise validation_error("预估点数不能为负数")
    if not isinstance(payload, dict):
        raise validation_error("任务输入快照必须是对象")

    # 幂等指纹默认取完整任务快照；生成接口也可只取稳定的客户端请求，避免服务端
    # 在任务完成后回填快照导致同键重试被误判为不同请求。
    request_hash = (
        hash_request_body(request_fingerprint)
        if request_fingerprint is not None
        else hash_request_body(payload)
    )
    existing = db.scalar(select(Job).where(Job.idempotency_key == key))
    if existing is not None:
        if not _same_request(
            existing,
            job_type=job_type,
            project_id=project_id,
            request_hash=request_hash,
        ):
            raise DomainError(
                ErrorCode.IDEMPOTENCY_CONFLICT,
                "同一 Idempotency-Key 不能用于不同请求",
                details={"jobId": existing.id},
            )
        return existing, False

    job = Job(
        project_id=project_id,
        job_type=job_type,
        state=JobState.QUEUED,
        progress=0,
        idempotency_key=key,
        request_hash=request_hash,
        payload=payload,
        result={},
        estimated_points=estimated_points,
        released_points=0,
        attempt=0,
        max_attempts=max(1, max_attempts),
        cancel_requested=False,
    )
    db.add(job)
    if not commit:
        # 由调用方在同一事务里写 GenerationRecord 或资源状态后统一提交。
        db.flush()
        return job, True
    try:
        db.commit()
    except IntegrityError:
        # 唯一索引是最终防线：并发请求只有一个能插入，另一个回读并比较请求哈希。
        db.rollback()
        existing = db.scalar(select(Job).where(Job.idempotency_key == key))
        if existing is None:
            raise
        if not _same_request(
            existing,
            job_type=job_type,
            project_id=project_id,
            request_hash=request_hash,
        ):
            raise DomainError(
                ErrorCode.IDEMPOTENCY_CONFLICT,
                "同一 Idempotency-Key 不能用于不同请求",
                details={"jobId": existing.id},
            )
        return existing, False

    return job, True


def create_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    idempotency_key: str,
    project_id: str | None = None,
    estimated_points: int = 0,
    max_attempts: int = 2,
) -> Job:
    job, _created = get_or_create_job(
        db,
        job_type=job_type,
        payload=payload,
        idempotency_key=idempotency_key,
        project_id=project_id,
        estimated_points=estimated_points,
        max_attempts=max_attempts,
    )
    return job


def cancel_job(db: Session, job_id: str) -> Job:
    """排队任务立即取消并释放预占点数；运行中只置取消标记。"""

    job = get_job(db, job_id)
    now = utcnow()

    if job.state == JobState.QUEUED:
        job.state = JobState.CANCELED
        job.progress = 0
        job.released_points = job.estimated_points
        job.finished_at = now
        job.updated_at = now
        job.revision += 1
        db.commit()
        return job

    if job.state == JobState.RUNNING:
        if not job.cancel_requested:
            job.cancel_requested = True
            job.updated_at = now
            job.revision += 1
            db.commit()
        return job

    if job.state == JobState.CANCELED:
        return job

    raise validation_error(
        "任务已经结束，不能取消",
        jobId=job.id,
        state=job.state.value,
    )


def retry_job(db: Session, job_id: str) -> Job:
    """为失败或已取消任务创建一条新的持久化重试任务。"""

    source = get_job(db, job_id)
    if source.state not in {JobState.FAILED, JobState.CANCELED}:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "只有失败或已取消任务可以重试",
            details={"jobId": source.id, "state": source.state.value},
            status_code=409,
        )

    retried = Job(
        project_id=source.project_id,
        job_type=source.job_type,
        state=JobState.QUEUED,
        progress=0,
        idempotency_key=f"retry:{source.id}:{uuid4().hex}",
        request_hash=source.request_hash,
        payload=deepcopy(source.payload or {}),
        result={},
        estimated_points=source.estimated_points,
        released_points=0,
        attempt=0,
        max_attempts=max(1, source.max_attempts),
        cancel_requested=False,
    )
    db.add(retried)
    db.commit()
    return retried
