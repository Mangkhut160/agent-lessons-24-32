"""模型接入层的统一数据契约。

业务层只依赖本文件的 Protocol 与结果对象；真实适配器后续也必须返回相同结构，
不得把提供方专有响应或外部临时 URL 直接暴露给任务层。
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from app.config import Settings, get_settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode


class TextTask(str, Enum):
    scene_split = "scene_split"
    character_sync = "character_sync"
    script_generate = "script_generate"
    subshot_split = "subshot_split"
    prompt_write = "prompt_write"
    script_rewrite = "script_rewrite"


@dataclass
class Artifact:
    """已经落入受控存储的产物；视频使用 duration，图片使用 width/height。"""

    kind: str
    storage_path: str
    storage_key: str = ""
    checksum: str = ""
    provider_response_digest: str = ""
    width: int | None = None
    height: int | None = None
    duration: float | None = None
    thumbnail_path: str | None = None
    thumbnail_key: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    original_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "storagePath": self.storage_path,
            "storageKey": self.storage_key,
            "checksum": self.checksum,
            "providerResponseDigest": self.provider_response_digest,
            "width": self.width,
            "height": self.height,
            "duration": self.duration,
            "thumbnailPath": self.thumbnail_path,
            "thumbnailKey": self.thumbnail_key,
            "mimeType": self.mime_type,
            "sizeBytes": self.size_bytes,
            "originalName": self.original_name,
            "metadata": self.metadata,
        }


@dataclass
class TextResult:
    task: TextTask
    items: list[dict[str, Any]]
    artifacts: list[Artifact] = field(default_factory=list)
    points: int = 0
    estimated_points: int = 0
    actual_points: int = 0
    warnings: list[str] = field(default_factory=list)
    provider: str = "mock"
    provider_response_digest: str = ""
    raw_response_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task.value,
            "items": self.items,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "points": self.points,
            "estimatedPoints": self.estimated_points,
            "actualPoints": self.actual_points,
            "warnings": self.warnings,
            "provider": self.provider,
            "providerResponseDigest": self.provider_response_digest,
            "rawResponseSummary": self.raw_response_summary,
        }


@dataclass
class ImageRequest:
    prompt: str
    target_id: str = ""
    count: int = 1
    references: list[dict[str, Any]] = field(default_factory=list)
    aspect_ratio: str = "9:16"
    style: str = "写实"
    tier: str = "standard"
    idempotency_key: str = ""
    seed: int | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VideoRequest:
    prompt: str
    negative_prompt: str = ""
    target_id: str = ""
    duration: float = 5.0
    timeline: list[dict[str, Any]] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)
    aspect_ratio: str = "9:16"
    style: str = "写实"
    tier: str = "standard"
    idempotency_key: str = ""
    seed: int | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderHandle:
    provider_task_id: str
    provider: str = "mock"
    idempotency_key: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderStatus:
    state: str
    progress: int = 0
    error_code: ErrorCode | None = None
    error_message: str | None = None
    warnings: list[str] = field(default_factory=list)
    provider_response_digest: str = ""


class TextProvider(Protocol):
    async def run(
        self,
        task: TextTask,
        payload: dict[str, Any],
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> TextResult: ...


class ImageProvider(Protocol):
    async def submit(self, req: ImageRequest) -> ProviderHandle: ...

    async def poll(self, handle: ProviderHandle) -> ProviderStatus: ...

    async def cancel(self, handle: ProviderHandle) -> None: ...

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]: ...


class VideoProvider(Protocol):
    async def submit(self, req: VideoRequest) -> ProviderHandle: ...

    async def poll(self, handle: ProviderHandle) -> ProviderStatus: ...

    async def cancel(self, handle: ProviderHandle) -> None: ...

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]: ...


def _runtime_settings(settings: Settings | None) -> Settings:
    return settings or get_settings()


def _ensure_mock(settings: Settings) -> None:
    if settings.generation_mode != "mock":
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "Provider 模式配置异常",
            details={"generationMode": settings.generation_mode},
        )


def _live_credentials_error(settings: Settings) -> DomainError:
    has_api_key = bool((settings.volc_ark_api_key or "").strip())
    has_ak_sk = bool(
        (settings.volc_access_key or "").strip()
        and (settings.volc_secret_key or "").strip()
    )
    if not (has_api_key or has_ak_sk):
        return DomainError(
            ErrorCode.PROVIDER_ERROR,
            "live 模式缺少火山引擎凭据，请配置 VOLC_ARK_API_KEY 或 VOLC_ACCESS_KEY + VOLC_SECRET_KEY",
            details={"missing": ["VOLC_ARK_API_KEY", "VOLC_ACCESS_KEY", "VOLC_SECRET_KEY"]},
        )
    return DomainError(
        ErrorCode.PROVIDER_ERROR,
        "live 模式配置不完整",
    )


def _ensure_live(settings: Settings, model_name: str | None) -> None:
    has_api_key = bool((settings.volc_ark_api_key or "").strip())
    has_ak_sk = bool(
        (settings.volc_access_key or "").strip()
        and (settings.volc_secret_key or "").strip()
    )
    if not (has_api_key or has_ak_sk):
        raise _live_credentials_error(settings)
    if not (settings.volc_base_url or "").strip():
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "live 模式缺少 VOLC_BASE_URL",
        )
    if not (model_name or "").strip():
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "live 模式缺少对应模型配置，请设置火山引擎模型或推理接入点 ID",
        )
    if settings.live_max_points_per_job <= 0:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "live 模式预算门禁未启用，LIVE_MAX_POINTS_PER_JOB 必须大于 0",
        )


def get_text_provider(settings: Settings | None = None) -> TextProvider:
    runtime = _runtime_settings(settings)
    if runtime.generation_mode == "live":
        _ensure_live(runtime, runtime.volc_text_model)
        from app.providers.volcengine.text import VolcengineTextProvider

        return VolcengineTextProvider(runtime)
    _ensure_mock(runtime)
    from app.providers.mock.text import MockTextProvider

    return MockTextProvider()


def get_image_provider(settings: Settings | None = None) -> ImageProvider:
    runtime = _runtime_settings(settings)
    if runtime.generation_mode == "live":
        _ensure_live(runtime, runtime.volc_image_model)
        from app.providers.volcengine.image import VolcengineImageProvider

        return VolcengineImageProvider(runtime, storage_dir=Path(runtime.storage_dir))
    _ensure_mock(runtime)
    from app.providers.mock.image import MockImageProvider

    return MockImageProvider(storage_dir=Path(runtime.storage_dir))


def get_video_provider(settings: Settings | None = None) -> VideoProvider:
    runtime = _runtime_settings(settings)
    if runtime.generation_mode == "live":
        _ensure_live(runtime, runtime.volc_video_model)
        from app.providers.volcengine.video import VolcengineVideoProvider

        return VolcengineVideoProvider(runtime, storage_dir=Path(runtime.storage_dir))
    _ensure_mock(runtime)
    from app.providers.mock.video import MockVideoProvider

    return MockVideoProvider(storage_dir=Path(runtime.storage_dir))


def get_provider(kind: str, settings: Settings | None = None) -> Any:
    """供任务执行器按模态获取适配器，kind 支持 text/image/video。"""

    normalized = kind.strip().lower()
    factories = {
        "text": get_text_provider,
        "image": get_image_provider,
        "video": get_video_provider,
    }
    if normalized not in factories:
        raise ValueError(f"未知 Provider 类型: {kind}")
    return factories[normalized](settings)


def get_providers(
    settings: Settings | None = None,
) -> tuple[TextProvider, ImageProvider, VideoProvider]:
    return (
        get_text_provider(settings),
        get_image_provider(settings),
        get_video_provider(settings),
    )
