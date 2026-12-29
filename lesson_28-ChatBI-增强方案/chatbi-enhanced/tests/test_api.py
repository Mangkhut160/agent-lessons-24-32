from fastapi.testclient import TestClient

from chatbi.interfaces import api
from chatbi.interfaces.api import app
from chatbi.pipeline import reset_engine


def test_query_endpoint(db_path, monkeypatch):
    monkeypatch.setenv("CHATBI_SQLITE_PATH", db_path)
    monkeypatch.setenv("CHATBI_DB_DIALECT", "sqlite")
    reset_engine()
    # 引擎在 app 里懒加载；这里直接调 pipeline 更稳，接口契约用 TestClient
    from chatbi.config import DB_CONFIG

    DB_CONFIG["sqlite_path"] = db_path
    DB_CONFIG["dialect"] = "sqlite"
    reset_engine()
    client = TestClient(app)
    resp = client.post("/query", json={"question": "上周华东手机类 GMV 是多少？"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "sql" in body
    assert "trace_id" in body
    assert float(list(body["data"][0].values())[0]) == 15000.0
    reset_engine()


def test_query_requires_configured_api_key(monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "secret")
    client = TestClient(app)
    response = client.post(
        "/query",
        json={"question": "上周华东手机类 GMV 是多少？"},
    )
    assert response.status_code == 401


def test_chart_hint_is_optional():
    chart = api._chart_hint(
        [
            {"category": "手机", "sales": 10.0},
            {"category": "平板", "sales": 8.0},
        ]
    )
    assert chart == {"type": "bar", "x": "category", "y": "sales"}
