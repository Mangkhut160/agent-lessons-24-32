"""API contract tests at the transport boundary."""

from fastapi.testclient import TestClient

from clinical_agent.api.main import app
from clinical_agent.config.settings import get_settings
from clinical_agent.resources import load_consultation_case


def test_health_reports_missing_live_model_configuration(monkeypatch):
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    client = TestClient(app)

    health = client.get("/health")
    live = client.get("/health/live")
    ready = client.get("/health/ready")

    assert health.status_code == 200
    assert health.json()["llm_configured"] is False
    assert live.json() == {"status": "alive"}
    assert ready.status_code == 503
    assert ready.json()["reason"] == "missing_openai_api_key"


def test_analyze_without_model_returns_errors_not_fake_output(monkeypatch):
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    client = TestClient(app)
    case = load_consultation_case()

    response = client.post(
        "/api/v1/clinical/analyze",
        json={"patient_description": case["description"], "thread_id": "api-test"},
        headers={"X-Request-ID": "project-request-001"},
    )
    payload = response.json()

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "project-request-001"
    assert payload["request_id"] == "project-request-001"
    assert payload["patient_info"] is None
    assert payload["diagnosis"] is None
    assert payload["status"] == "failed"
    assert any("OPENAI_API_KEY is required" in error for error in payload["errors"])


def test_api_key_is_enforced_when_configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_key", "project-secret")
    client = TestClient(app)
    case = load_consultation_case()

    unauthorized = client.post(
        "/api/v1/clinical/analyze",
        json={"patient_description": case["description"], "thread_id": "api-auth"},
    )
    authorized = client.post(
        "/api/v1/clinical/analyze",
        json={"patient_description": case["description"], "thread_id": "api-auth"},
        headers={"X-API-Key": "project-secret"},
    )

    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
