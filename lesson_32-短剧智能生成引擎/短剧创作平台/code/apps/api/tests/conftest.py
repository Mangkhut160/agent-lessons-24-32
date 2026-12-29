import socket

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base

_PROVIDER_DOMAIN_MARKERS = (
    "volcengine.com",
    "volcengineapi.com",
    "volces.com",
    "byteplus.com",
    "byteplusapi.com",
)


@pytest.fixture(autouse=True)
def block_real_provider_domains(monkeypatch):
    """自动测试只允许 Mock；即使误接真实 SDK，也无法解析模型服务域名。"""

    original_getaddrinfo = socket.getaddrinfo

    def guarded_getaddrinfo(host, *args, **kwargs):
        normalized_host = str(host or "").lower()
        if any(marker in normalized_host for marker in _PROVIDER_DOMAIN_MARKERS):
            raise RuntimeError(f"自动测试禁止访问真实模型服务: {host}")
        return original_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=str(tmp_path / "storage"),
        generation_mode="mock",
        mock_job_delay_ms=20,
        job_auto_retry=False,
    )


@pytest.fixture
def app(settings: Settings):
    application = create_app(settings)
    Base.metadata.create_all(application.state.engine)
    try:
        yield application
    finally:
        application.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
