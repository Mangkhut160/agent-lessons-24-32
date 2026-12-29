from datetime import datetime
from typing import Any

from pydantic import Field, computed_field, model_validator

from app.models.enums import ErrorCode, JobState
from app.schemas.common import APIModel


class JobOut(APIModel):
    id: str
    project_id: str | None
    job_type: str
    state: JobState
    progress: int
    estimated_points: int
    released_points: int
    attempt: int
    max_attempts: int
    cancel_requested: bool
    error_code: ErrorCode | None
    error_message: str | None
    result: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    voided_subshot_count: int | None = None
    impact: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @model_validator(mode="before")
    @classmethod
    def ignore_serialized_job_id(cls, value: Any) -> Any:
        # job_data 已带 computed jobId；再次经过响应模型校验时忽略该只读输入。
        if isinstance(value, dict) and "jobId" in value:
            value = {key: item for key, item in value.items() if key != "jobId"}
        return value

    @computed_field(alias="jobId")
    @property
    def job_id(self) -> str:
        # 创建任务的响应契约使用 jobId，资源详情同时保留 id，方便前端统一缓存。
        return self.id
