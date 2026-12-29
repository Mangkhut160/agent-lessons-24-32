from fastapi.testclient import TestClient

from chatbi.interfaces import api


def test_health_endpoint():
    response = TestClient(api.app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_query_requires_configured_api_key(monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "secret")
    response = TestClient(api.app).post(
        "/query",
        json={"question": "how many customers"},
    )
    assert response.status_code == 401
