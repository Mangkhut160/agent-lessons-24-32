import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.domain.errors import DomainError
from app.models.base import utcnow
from app.jobs.effects import apply_job_effects
from app.models.entities import Job
from app.models.enums import ErrorCode, JobState

logger = logging.getLogger(__name__)

TICK_INTERVAL_SECONDS = 0.25
PROGRESS_STAGES = (25, 50, 75, 100)

Executor = Callable[["JobContext"], Awaitable[Any]]
_EXECUTOR_REGISTRY: dict[str, Executor] = {}


class JobCanceled(Exception):
    """执行器主动响应取消时抛出的内部信号。"""


def register_executor(
    job_type: str, executor: Executor | None = None
) -> Executor | Callable[[Executor], Executor]:
    """注册任务执行器，支持直接调用和装饰器两种写法。

    Provider 层稍后只在此处注册，路由与任务运行器不依赖具体模型 SDK。
    """

    if not job_type:
        raise ValueError("job_type 不能为空")

    def decorator(fn: Executor) -> Executor:
        if not callable(fn):
            raise TypeError("执行器必须是 async callable")
        _EXECUTOR_REGISTRY[job_type] = fn
        return fn

    if executor is not None:
        return decorator(executor)
    return decorator


def get_executor(job_type: str) -> Executor | None:
    return _EXECUTOR_REGISTRY.get(job_type)


@dataclass
class JobContext:
    job_id: str
    job_type: str
    project_id: str | None
    payload: dict[str, Any]
    attempt: int
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    _progress: Callable[[int], Awaitable[None]] | None = None
    idempotency_key: str = ""
    settings: Settings | None = None
    estimated_points: int = 0

    @property
    def input_snapshot(self) -> dict[str, Any]:
        return self.payload

    @property
    def cancel_requested(self) -> bool:
        return self.cancel_event.is_set()

    def raise_if_cancel_requested(self) -> None:
        if self.cancel_requested:
            raise JobCanceled()

    async def report_progress(self, progress: int) -> None:
        if self._progress is None:
            return
        normalized = max(0, min(99, int(progress)))
        await self._progress(normalized)

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)


class JobRunner:
    """进程内持久化队列：单工作循环、250ms tick、重启恢复。"""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self._loop_task: asyncio.Task | None = None
        self._current_task: asyncio.Task | None = None
        self._stopping = False

    def register_executor(self, job_type: str, executor: Executor) -> Executor:
        return register_executor(job_type, executor)  # type: ignore[return-value]

    def recover_interrupted(self) -> int:
        """启动时把遗留 running 放回队列，并按任务卡要求增加 attempt。"""

        with self.session_factory() as db:
            result = db.execute(
                update(Job)
                .where(Job.state == JobState.RUNNING)
                .values(
                    state=JobState.QUEUED,
                    progress=0,
                    attempt=Job.attempt + 1,
                    started_at=None,
                    finished_at=None,
                    updated_at=utcnow(),
                    revision=Job.revision + 1,
                )
            )
            db.commit()
            return int(result.rowcount or 0)

    async def start(self) -> None:
        if self._loop_task is not None and not self._loop_task.done():
            return
        self._stopping = False
        recovered = self.recover_interrupted()
        if recovered:
            logger.warning("已恢复 %s 个中断任务", recovered)
        self._loop_task = asyncio.create_task(self._loop(), name="job-runner-loop")

    async def stop(self) -> None:
        self._stopping = True
        if self._loop_task is not None:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
            self._loop_task = None
        if self._current_task is not None and not self._current_task.done():
            self._current_task.cancel()
            await asyncio.gather(self._current_task, return_exceptions=True)
        self._current_task = None

    async def _loop(self) -> None:
        while not self._stopping:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("任务队列 tick 异常")
            await asyncio.sleep(TICK_INTERVAL_SECONDS)

    async def tick(self) -> bool:
        """每个 tick 最多领取一个任务；已在执行时不重复领取。"""

        if self._current_task is not None and not self._current_task.done():
            return False
        if self._current_task is not None and self._current_task.done():
            self._current_task = None

        job_id = self._claim_next()
        if job_id is None:
            return False
        self._current_task = asyncio.create_task(
            self._execute_job(job_id), name=f"job-{job_id}"
        )
        return True

    async def process_next(self) -> bool:
        """同步执行下一个任务，供测试和一次性脚本确定性等待。"""

        job_id = self._claim_next()
        if job_id is None:
            return False
        await self._execute_job(job_id)
        return True

    async def drain(self, *, timeout: float = 10.0) -> None:
        """持续处理到队列空；失败自动重试时也会继续跑到终态。"""

        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if self._current_task is not None:
                await self._current_task
                self._current_task = None
                continue
            processed = await self.process_next()
            if not processed:
                return
        raise TimeoutError("任务队列在指定时间内未排空")

    def _claim_next(self) -> str | None:
        with self.session_factory() as db:
            job_id = db.scalar(
                select(Job.id)
                .where(Job.state == JobState.QUEUED)
                .order_by(Job.created_at.asc(), Job.id.asc())
                .limit(1)
            )
            if job_id is None:
                return None

            now = utcnow()
            result = db.execute(
                update(Job)
                .where(Job.id == job_id, Job.state == JobState.QUEUED)
                .values(
                    state=JobState.RUNNING,
                    progress=0,
                    attempt=Job.attempt + 1,
                    started_at=now,
                    finished_at=None,
                    error_code=None,
                    error_message=None,
                    updated_at=now,
                    revision=Job.revision + 1,
                )
            )
            db.commit()
            if result.rowcount != 1:
                return None
            return str(job_id)

    def _job_snapshot(
        self, job_id: str
    ) -> tuple[dict[str, Any], int, str | None, str, int] | None:
        with self.session_factory() as db:
            job = db.get(Job, job_id)
            if job is None:
                return None
            return (
                job.payload,
                job.attempt,
                job.project_id,
                job.idempotency_key or "",
                job.estimated_points or 0,
            )

    def _is_cancel_requested(self, job_id: str) -> bool:
        with self.session_factory() as db:
            return bool(
                db.scalar(select(Job.cancel_requested).where(Job.id == job_id))
            )

    async def _update_progress(self, job_id: str, progress: int) -> None:
        normalized = max(0, min(99, int(progress)))
        with self.session_factory() as db:
            db.execute(
                update(Job)
                .where(Job.id == job_id, Job.state == JobState.RUNNING)
                .values(
                    progress=normalized,
                    updated_at=utcnow(),
                    revision=Job.revision + 1,
                )
            )
            db.commit()

    async def _execute_job(self, job_id: str) -> None:
        snapshot = self._job_snapshot(job_id)
        if snapshot is None:
            return
        payload, attempt, project_id, idempotency_key, estimated_points = snapshot
        context = JobContext(
            job_id=job_id,
            job_type="",
            project_id=project_id,
            payload=payload,
            attempt=attempt,
            idempotency_key=idempotency_key,
            settings=self.settings,
            estimated_points=estimated_points,
        )

        with self.session_factory() as db:
            job = db.get(Job, job_id)
            job_type = job.job_type if job is not None else ""
        context.job_type = job_type
        context._progress = lambda value: self._update_progress(job_id, value)

        executor = get_executor(job_type)
        if executor is None:
            error = DomainError(
                ErrorCode.PROVIDER_ERROR,
                f"任务类型 {job_type} 尚未注册执行器",
            )
            await self._fail(job_id, error)
            return

        await self._update_progress(job_id, PROGRESS_STAGES[0])
        started_loop = asyncio.get_running_loop().time()
        last_progress = PROGRESS_STAGES[0]
        exec_task = asyncio.create_task(executor(context))

        try:
            while not exec_task.done():
                done, _pending = await asyncio.wait(
                    {exec_task}, timeout=TICK_INTERVAL_SECONDS
                )
                if done:
                    break

                if self._stopping:
                    exec_task.cancel()
                    await asyncio.gather(exec_task, return_exceptions=True)
                    raise asyncio.CancelledError()

                if self._is_cancel_requested(job_id):
                    context.cancel_event.set()
                    exec_task.cancel()
                    await asyncio.gather(exec_task, return_exceptions=True)
                    await self._mark_canceled(job_id)
                    return

                if self.settings.generation_mode == "mock":
                    elapsed = asyncio.get_running_loop().time() - started_loop
                    quarter_seconds = max(self.settings.mock_job_delay_ms / 1000 / 4, 0.05)
                    stage = min(2, int(elapsed / quarter_seconds))
                    target_progress = PROGRESS_STAGES[stage + 1]
                    if target_progress > last_progress:
                        last_progress = target_progress
                        await self._update_progress(job_id, target_progress)

            result = await exec_task
        except asyncio.CancelledError:
            if not exec_task.done():
                exec_task.cancel()
                await asyncio.gather(exec_task, return_exceptions=True)
            if self._stopping:
                # 进程停止时保留 running，下一次启动由 recover_interrupted 恢复。
                raise
            await self._mark_canceled(job_id)
            return
        except JobCanceled:
            await self._mark_canceled(job_id)
            return
        except Exception as exc:
            await self._fail(job_id, exc)
            return

        if context.cancel_requested and self._is_cancel_requested(job_id):
            # 执行器已正常返回时以实际结果为准；取消标记不删除已产生的结果。
            logger.info("任务在取消请求后完成，按执行结果落库 jobId=%s", job_id)
        try:
            await self._mark_succeeded(job_id, result)
        except Exception as exc:
            # 产物已生成但业务落库失败时不能让任务永远停在 running；由失败重试策略接管。
            logger.exception("任务成功结果落库失败 jobId=%s", job_id)
            await self._fail(job_id, exc)

    async def _mark_succeeded(self, job_id: str, result: Any) -> None:
        encoded = jsonable_encoder(result)
        if encoded is None:
            result_dict: dict[str, Any] = {}
        elif isinstance(encoded, dict):
            result_dict = encoded
        else:
            result_dict = {"value": encoded}

        with self.session_factory() as db:
            job = db.get(Job, job_id)
            if job is None or job.state != JobState.RUNNING:
                return
            job.progress = 100
            job.error_code = None
            job.error_message = None
            job.finished_at = utcnow()
            job.updated_at = utcnow()
            job.result = result_dict
            db.flush()

            # 素材版本、当前指针、首帧引用与生成记录必须和任务成功状态一起提交。
            additions = apply_job_effects(db, job, result_dict)
            if additions:
                job.result = {**result_dict, **additions}
            job.state = JobState.SUCCEEDED
            job.revision += 1
            db.commit()

    async def _mark_canceled(self, job_id: str) -> None:
        with self.session_factory() as db:
            db.execute(
                update(Job)
                .where(Job.id == job_id, Job.state == JobState.RUNNING)
                .values(
                    state=JobState.CANCELED,
                    finished_at=utcnow(),
                    updated_at=utcnow(),
                    revision=Job.revision + 1,
                )
            )
            db.commit()

    async def _fail(self, job_id: str, exc: Exception) -> None:
        if isinstance(exc, DomainError):
            code = exc.code
            message = exc.message
        else:
            raw_code = getattr(exc, "code", ErrorCode.PROVIDER_ERROR)
            try:
                code = raw_code if isinstance(raw_code, ErrorCode) else ErrorCode(raw_code)
            except ValueError:
                code = ErrorCode.PROVIDER_ERROR
            message = str(exc) or exc.__class__.__name__

        with self.session_factory() as db:
            job = db.get(Job, job_id)
            if job is None:
                return
            should_retry = (
                code == ErrorCode.PROVIDER_ERROR
                and self.settings.job_auto_retry
                and job.attempt < job.max_attempts
            )
            now = utcnow()
            if should_retry:
                job.state = JobState.QUEUED
                job.progress = 0
                job.started_at = None
                job.finished_at = None
                job.error_code = code.value
                job.error_message = message
                job.updated_at = now
                job.revision += 1
            else:
                job.state = JobState.FAILED
                job.error_code = code.value
                job.error_message = message
                job.finished_at = now
                job.updated_at = now
                job.revision += 1
            db.commit()
