"""Provider 包边界：业务代码只依赖本包接口，不直接导入模型 SDK。"""

from app.providers.base import (
    Artifact,
    ImageProvider,
    ImageRequest,
    ProviderHandle,
    ProviderStatus,
    TextProvider,
    TextResult,
    TextTask,
    VideoProvider,
    VideoRequest,
    get_image_provider,
    get_text_provider,
    get_video_provider,
    get_providers,
)
from app.providers.mock.executors import register_mock_executors

__all__ = [
    "Artifact",
    "TextTask",
    "TextResult",
    "ImageRequest",
    "VideoRequest",
    "ProviderHandle",
    "ProviderStatus",
    "TextProvider",
    "ImageProvider",
    "VideoProvider",
    "get_text_provider",
    "get_image_provider",
    "get_video_provider",
    "get_providers",
    "register_mock_executors",
]
