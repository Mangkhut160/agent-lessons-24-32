import asyncio
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.jobs.runner import JobRunner
from app.models.entities import Job
from app.seed import seed_project


def drain_jobs(app) -> None:
    async def run() -> None:
        runner = JobRunner(app.state.session_factory, app.state.settings)
        await runner.drain(timeout=30)

    asyncio.run(run())


def create_project(client: TestClient, name: str = "M1 工作流") -> dict:
    response = client.post(
        "/projects",
        json={
            "name": name,
            "originalText": "林川走进地下城，加代子在入口等待。警报响起，人群涌向关闭的铁门。",
            "aspectRatio": "9:16",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def generate_first_scene(app, client: TestClient, project: dict, key: str) -> tuple[dict, dict]:
    response = client.post(
        "/scenes/generate",
        headers={"Idempotency-Key": key},
        json={"projectId": project["id"], "text": project["originalText"]},
    )
    assert response.status_code == 200, response.text
    job = response.json()["data"]
    drain_jobs(app)
    scenes_response = client.get(f"/projects/{project['id']}/scenes")
    assert scenes_response.status_code == 200
    scenes = scenes_response.json()["data"]
    assert len(scenes) >= 3
    assert all(scene["title"] and scene["conflict"] and scene["summary"] for scene in scenes)
    return job, scenes[0]


def confirm_scene(client: TestClient, scene: dict, key: str) -> dict:
    response = client.post(
        f"/scenes/{scene['id']}/confirm?revision={scene['revision']}",
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def generate_script(client: TestClient, scene: dict, key: str) -> dict:
    response = client.post(
        "/scripts/generate",
        headers={"Idempotency-Key": key},
        json={"sceneId": scene["id"], "revision": scene["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def fetch_script(client: TestClient, scene_id: str, script_id: str) -> dict:
    response = client.get(f"/scenes/{scene_id}/scripts")
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["data"] if item["id"] == script_id)


def split_script(client: TestClient, script: dict, key: str) -> dict:
    response = client.post(
        f"/scripts/{script['id']}/split",
        headers={"Idempotency-Key": key},
        json={
            "revision": script["revision"],
            "mode": "replace",
            "targetDuration": 9,
            "generateFirstFrames": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_scene_character_script_timeline_and_video_flow(app):
    client = TestClient(app)
    project = create_project(client)

    scene_job, scene = generate_first_scene(app, client, project, "m1-scene-generate")
    assert client.get(f"/jobs/{scene_job['jobId']}").json()["data"]["state"] == "succeeded"

    # 旧 revision 必须返回 409，并回传最新资源。
    stale = client.patch(
        f"/scenes/{scene['id']}",
        json={"revision": scene["revision"], "title": "旧版本修改"},
    )
    assert stale.status_code == 200, stale.text
    stale_again = client.patch(
        f"/scenes/{scene['id']}",
        json={"revision": scene["revision"], "title": "再次旧版本修改"},
    )
    assert stale_again.status_code == 409
    assert stale_again.json()["data"]["code"] == "REVISION_CONFLICT"
    assert stale_again.json()["data"]["current"]["revision"] == scene["revision"] + 1

    # 同键同体返回原任务；同键不同体返回幂等冲突。
    replay = client.post(
        "/scenes/generate",
        headers={"Idempotency-Key": "m1-scene-generate"},
        json={"projectId": project["id"], "text": project["originalText"]},
    )
    assert replay.status_code == 200
    assert replay.json()["data"]["jobId"] == scene_job["jobId"]
    idem_conflict = client.post(
        "/scenes/generate",
        headers={"Idempotency-Key": "m1-scene-generate"},
        json={"projectId": project["id"], "text": "完全不同的输入"},
    )
    assert idem_conflict.status_code == 409
    assert idem_conflict.json()["data"]["code"] == "IDEMPOTENCY_CONFLICT"

    latest_scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]
    patched = client.patch(
        f"/scenes/{latest_scene['id']}",
        json={
            "revision": latest_scene["revision"],
            "characters": ["加代子", "山彬加代子"],
        },
    )
    assert patched.status_code == 200, patched.text
    confirmed = confirm_scene(client, patched.json()["data"], "m1-character-sync")
    drain_jobs(app)
    assert confirmed["jobId"]

    characters = client.get(f"/projects/{project['id']}/characters").json()["data"]
    assert len(characters) == 1
    character = characters[0]
    assert character["name"] == "加代子"
    assert "山彬加代子" in character["aliases"]
    assert character["sceneCount"] >= 1

    portrait = client.post(
        f"/characters/{character['id']}/portraits",
        headers={"Idempotency-Key": "m1-portrait-generate"},
        json={"revision": character["revision"]},
    )
    assert portrait.status_code == 200, portrait.text
    assert portrait.json()["data"]["estimatedPoints"] >= 4
    drain_jobs(app)

    characters = client.get(f"/projects/{project['id']}/characters").json()["data"]
    character = characters[0]
    assert len(character["portraitVersions"]) == 4
    selected_version = character["portraitVersions"][1]["id"]
    selected = client.post(
        f"/characters/{character['id']}/current-portrait",
        json={
            "revision": character["revision"],
            "assetVersionId": selected_version,
            "replacementMode": "newOnly",
        },
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["data"]["currentVersionId"] == selected_version

    # 同一角色再次生成定妆候选时，应继续追加到同一素材版本栈，而非丢失旧批次。
    latest_character = selected.json()["data"]
    second_portrait = client.post(
        f"/characters/{character['id']}/portraits",
        headers={"Idempotency-Key": "m1-portrait-generate-2"},
        json={"revision": latest_character["revision"]},
    )
    assert second_portrait.status_code == 200, second_portrait.text
    drain_jobs(app)
    character = next(
        item
        for item in client.get(f"/projects/{project['id']}/characters").json()["data"]
        if item["id"] == character["id"]
    )
    assert len(character["portraitVersions"]) == 8
    assert character["currentVersionId"] == selected_version

    # 上传自有定妆图必须追加到同一角色版本栈，而不是另起一个孤立素材。
    image_buffer = BytesIO()
    Image.new("RGB", (64, 96), (20, 40, 60)).save(image_buffer, format="PNG")
    uploaded = client.post(
        "/assets/upload",
        data={"projectId": project["id"], "characterId": character["id"]},
        files={"file": ("custom-portrait.png", image_buffer.getvalue(), "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    uploaded_asset = uploaded.json()["data"]
    assert uploaded_asset["id"] == character["portraitAssetId"]
    assert uploaded_asset["versionCount"] == 9
    uploaded_version_id = uploaded_asset["versions"][0]["id"]
    selected_upload = client.post(
        f"/characters/{character['id']}/current-portrait",
        json={
            "revision": character["revision"],
            "assetVersionId": uploaded_version_id,
            "replacementMode": "newOnly",
        },
    )
    assert selected_upload.status_code == 200, selected_upload.text
    assert len(selected_upload.json()["data"]["portraitVersions"]) == 9

    scene = next(
        item
        for item in client.get(f"/projects/{project['id']}/scenes").json()["data"]
        if item["id"] == latest_scene["id"]
    )
    script_job = generate_script(client, scene, "m1-script-generate")
    drain_jobs(app)
    scripts = client.get(f"/scenes/{scene['id']}/scripts").json()["data"]
    assert len(scripts) == 1
    script = scripts[0]
    assert script["content"]
    assert script["characterIds"] == [character["id"]]

    split_job = split_script(client, script, "m1-script-split")
    drain_jobs(app)
    assert client.get(f"/jobs/{split_job['jobId']}").json()["data"]["state"] == "succeeded"
    script = fetch_script(client, scene["id"], script["id"])
    subshots = client.get(f"/scripts/{script['id']}/subshots").json()["data"]
    assert len(subshots) >= 3
    assert all(item["imagePrompt"] for item in subshots)
    assert all(item["firstFrameVersionId"] for item in subshots)
    for previous, current in zip(subshots, subshots[1:]):
        assert current["start"] == previous["end"]

    # 修改最后一段结束时间后，脚本总时长与 revision 同步更新。
    last = subshots[-1]
    old_total = script["totalDuration"]
    old_script_revision = script["revision"]
    patched_subshot = client.patch(
        f"/subshots/{last['id']}",
        json={"revision": last["revision"], "end": last["end"] + 3},
    )
    assert patched_subshot.status_code == 200, patched_subshot.text
    script = fetch_script(client, scene["id"], script["id"])
    assert script["totalDuration"] == old_total + 3
    assert script["revision"] > old_script_revision

    # 时间轴连续且引用有效时，视频任务只入队，完成后回挂当前版本并保存记录。
    video_response = client.post(
        f"/scripts/{script['id']}/video",
        headers={"Idempotency-Key": "m1-video-generate"},
        json={
            "revision": script["revision"],
            "targetDuration": script["totalDuration"],
        },
    )
    assert video_response.status_code == 200, video_response.text
    video_job = video_response.json()["data"]
    assert video_job["jobId"]
    assert video_job["state"] == "queued"
    drain_jobs(app)

    video_job = client.get(f"/jobs/{video_job['jobId']}").json()["data"]
    assert video_job["state"] == "succeeded", video_job
    assert video_job["result"]["assetVersionIds"]
    script = fetch_script(client, scene["id"], script["id"])
    assert script["currentVideoVersionId"] == video_job["result"]["currentVersionId"]

    records = client.get(f"/scripts/{script['id']}/generation-records").json()["data"]
    video_records = [item for item in records if item["taskType"] == "video.generate"]
    assert len(video_records) == 1
    assert video_records[0]["actualPoints"] == video_job["estimatedPoints"]
    assert video_records[0]["effectiveReferences"], video_records[0]

    project_detail = client.get(f"/projects/{project['id']}").json()["data"]
    assert project_detail["scriptDoneCount"] == 1
    assert project_detail["pointsSpent"] > 0

    # 断档时间轴在入队前阻断，不创建视频任务。
    before_jobs = len(client.get(f"/projects/{project['id']}/jobs").json()["data"])
    blocked = client.post(
        f"/scripts/{script['id']}/video",
        headers={"Idempotency-Key": "m1-video-gap"},
        json={
            "revision": script["revision"],
            "targetDuration": 3,
            "timeline": [
                {"subshotId": "a", "start": 0, "end": 1, "duration": 1},
                {"subshotId": "b", "start": 2, "end": 3, "duration": 1},
            ],
        },
    )
    assert blocked.status_code == 422, blocked.text
    assert blocked.json()["data"]["code"] == "TIMELINE_GAP"
    after_jobs = len(client.get(f"/projects/{project['id']}/jobs").json()["data"])
    assert after_jobs == before_jobs

    # 失效的 @图N 同样阻断提交。
    invalid_prompt = client.patch(
        f"/scripts/{script['id']}",
        json={"revision": script["revision"], "content": "使用 @图99 生成"},
    )
    assert invalid_prompt.status_code == 200, invalid_prompt.text
    script = invalid_prompt.json()["data"]
    invalid_ref = client.post(
        f"/scripts/{script['id']}/video",
        headers={"Idempotency-Key": "m1-video-invalid-ref"},
        json={"revision": script["revision"], "targetDuration": 12},
    )
    assert invalid_ref.status_code == 422, invalid_ref.text
    assert invalid_ref.json()["data"]["code"] == "REFERENCE_INVALID"


def test_cancel_queued_job_releases_estimated_points(app):
    client = TestClient(app)
    project = create_project(client)
    _job, scene = generate_first_scene(app, client, project, "m1-cancel-scene")
    scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]
    confirmed = confirm_scene(client, scene, "m1-cancel-confirm")
    drain_jobs(app)
    scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]

    queued = client.post(
        "/scripts/generate",
        headers={"Idempotency-Key": "m1-cancel-script"},
        json={"sceneId": scene["id"], "revision": scene["revision"]},
    )
    assert queued.status_code == 200, queued.text
    job = queued.json()["data"]
    canceled = client.delete(f"/jobs/{job['jobId']}")
    assert canceled.status_code == 200, canceled.text
    data = canceled.json()["data"]
    assert data["state"] == "canceled"
    assert data["releasedPoints"] == data["estimatedPoints"]
    assert data["releasedPoints"] > 0


def test_video_without_characters_or_first_frames_only_warns(app):
    client = TestClient(app)
    project = create_project(client)
    scene = client.post(
        f"/projects/{project['id']}/scenes",
        json={"title": "空参考场", "summary": "一个人站在空房间"},
    ).json()["data"]
    confirmed = client.post(
        f"/scenes/{scene['id']}/confirm?revision={scene['revision']}"
    )
    assert confirmed.status_code == 200, confirmed.text

    script = client.post(
        f"/scenes/{scene['id']}/scripts",
        json={"content": "固定镜头，空房间", "targetDuration": 3},
    )
    assert script.status_code == 200, script.text
    script_data = script.json()["data"]
    subshot = client.post(
        f"/scripts/{script_data['id']}/subshots",
        json={"start": 0, "end": 3, "description": "空房间", "imagePrompt": "空房间"},
    )
    assert subshot.status_code == 200, subshot.text
    script_data = fetch_script(client, scene["id"], script_data["id"])

    response = client.post(
        f"/scripts/{script_data['id']}/video",
        headers={"Idempotency-Key": "m1-video-missing-refs"},
        json={"revision": script_data["revision"]},
    )
    assert response.status_code == 200, response.text
    job_id = response.json()["data"]["jobId"]
    drain_jobs(app)
    job = client.get(f"/jobs/{job_id}").json()["data"]
    assert job["state"] == "succeeded", job
    records = client.get(
        f"/scripts/{script_data['id']}/generation-records"
    ).json()["data"]
    video_record = next(item for item in records if item["jobId"] == job_id)
    assert any("人物" in warning for warning in video_record["warnings"])
    assert any("首帧" in warning for warning in video_record["warnings"])


def test_project_reference_sync_is_safe_under_concurrent_reads(app):
    client = TestClient(app)
    project = create_project(client)
    _job, scene = generate_first_scene(app, client, project, "m1-sync-scene")
    confirm_scene(client, scene, "m1-sync-confirm")
    drain_jobs(app)
    scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]

    generate_script(client, scene, "m1-sync-script")
    drain_jobs(app)
    script = client.get(f"/scenes/{scene['id']}/scripts").json()["data"][0]
    split_script(client, script, "m1-sync-split")
    drain_jobs(app)
    subshots = client.get(f"/scripts/{script['id']}/subshots").json()["data"]
    assets = client.get(
        f"/projects/{project['id']}/assets", params={"group": "keyframe"}
    ).json()["data"]
    assert subshots and assets

    # 拖入素材替换首帧后，同时触发项目引用同步与素材引用计数刷新。
    attached = client.post(
        "/references",
        json={
            "targetType": "subshot",
            "targetId": subshots[0]["id"],
            "revision": subshots[0]["revision"],
            "assetId": assets[0]["id"],
            "assetVersionId": assets[0]["currentVersionId"],
            "role": "keyframe",
            "isFirst": True,
        },
    )
    assert attached.status_code == 200, attached.text

    paths = [
        f"/references?project_id={project['id']}",
        f"/projects/{project['id']}/assets",
    ] * 6
    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(client.get, paths))
    assert [response.status_code for response in responses] == [200] * len(paths)


def test_keyframe_generation_accepts_asset_library_reference(app):
    client = TestClient(app)
    seed_project(app.state.settings)
    project = client.get("/projects").json()["data"][0]
    scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]
    script = client.get(f"/scenes/{scene['id']}/scripts").json()["data"][0]
    subshots = client.get(f"/scripts/{script['id']}/subshots").json()["data"]
    target = subshots[1]
    assert target["firstFrameVersionId"] is None

    assets = client.get(
        f"/projects/{project['id']}/assets",
        params={"kind": "image"},
    ).json()["data"]
    portrait = next(asset for asset in assets if asset["group"] == "portrait")
    reference_version = portrait["currentVersionId"]

    response = client.post(
        f"/subshots/{target['id']}/keyframes",
        headers={"Idempotency-Key": "keyframe-with-library-reference"},
        json={
            "revision": target["revision"],
            "isFirst": True,
            "prompt": "保持人物形象，生成地下城入口关键帧",
            "references": [
                {
                    "assetId": portrait["id"],
                    "assetVersionId": reference_version,
                    "role": "character",
                }
            ],
            "count": 1,
        },
    )
    assert response.status_code == 200, response.text
    job_id = response.json()["data"]["jobId"]
    drain_jobs(app)
    job = client.get(f"/jobs/{job_id}").json()["data"]
    assert job["state"] == "succeeded"

    records = client.get(
        f"/subshots/{target['id']}/generation-records"
    ).json()["data"]
    record = next(item for item in records if item["jobId"] == job_id)
    assert record["effectiveReferences"][0]["assetVersionId"] == reference_version
    assert record["effectiveReferences"][0]["role"] == "character"
    assert record["effectiveReferences"][0]["storageKey"]
    assert record["params"]["mode"] == "reference"

    latest = client.get(f"/scripts/{script['id']}/subshots").json()["data"]
    updated = next(item for item in latest if item["id"] == target["id"])
    assert updated["firstFrameVersionId"]
    assert updated["firstFrameVersionId"] != reference_version


def test_text_model_jobs_include_project_style_and_character_catalog(app):
    client = TestClient(app)
    project = create_project(client)

    scene_job = generate_first_scene(app, client, project, "context-scene")[0]
    with app.state.session_factory() as db:
        job = db.get(Job, scene_job["jobId"])
        assert job is not None
        assert job.payload["projectContext"]["id"] == project["id"]

    scene = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]
    scene = confirm_scene(client, scene, "context-character-sync")
    with app.state.session_factory() as db:
        job = db.get(Job, scene["jobId"])
        assert job is not None
        assert job.payload["scenes"][0]["id"] == scene["scene"]["id"]
        assert isinstance(job.payload["existingCharacters"], list)
    drain_jobs(app)

    scene_data = client.get(f"/projects/{project['id']}/scenes").json()["data"][0]
    synced = client.post(
        f"/scenes/{scene_data['id']}/characters/sync",
        headers={"Idempotency-Key": "context-character-resync"},
        json={"revision": scene_data["revision"]},
    )
    assert synced.status_code == 200, synced.text
    drain_jobs(app)

    characters = client.get(f"/projects/{project['id']}/characters").json()["data"]
    assert characters
    character_ids = {item["id"] for item in characters}

    script_job = generate_script(client, scene_data, "context-script")
    with app.state.session_factory() as db:
        job = db.get(Job, script_job["jobId"])
        assert job is not None
        assert job.payload["projectContext"]["id"] == project["id"]
        payload_ids = {
            item["id"] for item in job.payload["availableCharacters"]
        }
        assert payload_ids == character_ids
    drain_jobs(app)

    scripts = client.get(
        f"/scenes/{scene_data['id']}/scripts"
    ).json()["data"]
    assert scripts
    script = scripts[-1]
    split_job = split_script(client, script, "context-split")
    with app.state.session_factory() as db:
        job = db.get(Job, split_job["jobId"])
        assert job is not None
        assert job.payload["projectContext"]["id"] == project["id"]
        assert {
            item["id"] for item in job.payload["availableCharacters"]
        } == character_ids
