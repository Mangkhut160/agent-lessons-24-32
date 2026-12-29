from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DATABASE_URL = (
    f"sqlite:///{(WORKSPACE_ROOT / 'runtime' / 'var' / 'app.db').as_posix()}"
)
DEFAULT_STORAGE_DIR = str(WORKSPACE_ROOT / "runtime" / "var" / "storage")


class Settings(BaseSettings):
    """运行配置；环境变量不区分大小写，测试可直接构造独立实例。"""

    database_url: str = DEFAULT_DATABASE_URL
    storage_dir: str = DEFAULT_STORAGE_DIR
    generation_mode: Literal["mock", "live"] = "mock"
    mock_job_delay_ms: int = 2500
    job_auto_retry: bool = True

    # 火山引擎方舟（Ark）真实适配器；默认留空，缺少凭据或模型时 live 模式显式失败。
    volc_ark_api_key: str | None = None
    volc_access_key: str | None = None
    volc_secret_key: str | None = None
    volc_region: str = "cn-beijing"
    volc_service: str = "ark"
    volc_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    volc_text_model: str | None = None
    volc_image_model: str | None = None
    volc_video_model: str | None = None
    volc_image_size: str = "1024x1024"
    volc_video_resolution: str = "720p"
    volc_timeout_seconds: float = 120.0
    volc_text_max_tokens: int = 8192
    volc_request_retries: int = 2
    live_max_points_per_job: int = 200

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    def ensure_storage_dir(self) -> Path:
        path = Path(self.storage_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
