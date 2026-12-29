from concurrent.futures import ThreadPoolExecutor


def create_project(client, name: str = "测试项目", **overrides):
    payload = {
        "name": name,
        "genre": "都市",
        "aspectRatio": "9:16",
        "stylePreset": "电影写实",
        "originalText": "原始小说文本",
    }
    payload.update(overrides)
    return client.post("/projects", json=payload)


def test_healthz_contains_request_id(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["data"] == {"status": "ok"}
    assert body["requestId"].startswith("req_")
    assert response.headers["x-request-id"] == body["requestId"]


def test_project_create_get_list_and_validation(client):
    response = create_project(client)
    assert response.status_code == 200
    created = response.json()["data"]
    assert created["name"] == "测试项目"
    assert created["aspectRatio"] == "9:16"
    assert created["originalText"] == "原始小说文本"
    assert created["revision"] == 1

    detail = client.get(f"/projects/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == created["id"]

    listing = client.get("/projects")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()["data"]] == [created["id"]]

    invalid = create_project(client, aspect_ratio="4:3")
    assert invalid.status_code == 422
    assert invalid.json()["data"]["code"] == "VALIDATION_ERROR"
    assert invalid.json()["requestId"]

    missing_name = client.post("/projects", json={})
    assert missing_name.status_code == 422


def test_project_revision_conflict_returns_current_resource(client):
    created = create_project(client).json()["data"]
    project_id = created["id"]

    stale = client.patch(
        f"/projects/{project_id}",
        json={"revision": 99, "name": "不会写入"},
    )
    assert stale.status_code == 409
    stale_body = stale.json()
    assert stale_body["data"]["code"] == "REVISION_CONFLICT"
    assert stale_body["data"]["current"]["id"] == project_id
    assert stale_body["data"]["current"]["revision"] == 1

    saved = client.patch(
        f"/projects/{project_id}",
        json={"revision": 1, "name": "第一次保存"},
    )
    assert saved.status_code == 200
    assert saved.json()["data"]["revision"] == 2

    stale_again = client.patch(
        f"/projects/{project_id}",
        json={"revision": 1, "name": "并发覆盖"},
    )
    assert stale_again.status_code == 409
    assert stale_again.json()["data"]["current"]["revision"] == 2

    missing_revision = client.patch(f"/projects/{project_id}", json={"name": "缺少版本"})
    assert missing_revision.status_code == 422
    assert missing_revision.json()["data"]["code"] == "VALIDATION_ERROR"


def test_concurrent_same_revision_only_one_patch_succeeds(client):
    created = create_project(client).json()["data"]
    project_id = created["id"]

    def patch(name: str):
        return client.patch(
            f"/projects/{project_id}",
            json={"revision": 1, "name": name},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(patch, ["并发 A", "并发 B"]))

    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["data"]["current"]["revision"] == 2


def test_scene_create_and_list(client):
    project = create_project(client).json()["data"]
    response = client.post(
        f"/projects/{project['id']}/scenes",
        json={
            "title": "雨夜重逢",
            "location": "街口",
            "characters": ["林夏", "陈默"],
            "conflict": "误会未解开",
            "summary": "两人在雨夜相遇。",
        },
    )
    assert response.status_code == 200
    scene = response.json()["data"]
    assert scene["number"] == 1
    assert scene["sortOrder"] == 0
    assert scene["confirmed"] is False
    assert scene["revision"] == 1

    second = client.post(
        f"/projects/{project['id']}/scenes", json={"title": "第二场"}
    ).json()["data"]
    assert second["number"] == 2
    assert second["sortOrder"] == 1

    listing = client.get(f"/projects/{project['id']}/scenes")
    assert [item["id"] for item in listing.json()["data"]] == [scene["id"], second["id"]]


def test_not_found_uses_stable_error(client):
    response = client.get("/projects/prj_missing")
    assert response.status_code == 404
    body = response.json()
    assert body["data"]["code"] == "NOT_FOUND"
    assert body["requestId"]


def test_cost_estimates_match_generation_tasks(client):
    response = client.get("/costs/estimates")
    assert response.status_code == 200
    estimates = response.json()["data"]
    assert estimates["scene.generate"] == 1
    assert estimates["portrait.generate"] == 4
    assert estimates["video.generate"] == 5
