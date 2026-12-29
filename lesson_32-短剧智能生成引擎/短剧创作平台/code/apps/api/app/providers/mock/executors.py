"""把 Mock Provider 适配为固定 job type 的任务执行器。"""

import asyncio
import hashlib
from typing import Any

from app.config import get_settings
from app.domain.errors import DomainError
from app.jobs.runner import JobContext, register_executor
from app.models.enums import ErrorCode
from app.providers.base import (
    ImageRequest,
    TextTask,
    VideoRequest,
    get_image_provider,
    get_text_provider,
    get_video_provider,
)

TEXT_JOB_TYPES: dict[str, TextTask] = {
    "scene.generate": TextTask.scene_split,
    "character.sync": TextTask.character_sync,
    "script.generate": TextTask.script_generate,
    "script.split": TextTask.subshot_split,
}


def _settings(context: JobContext):
    return context.settings or get_settings()


def _params(context: JobContext) -> dict[str, Any]:
    raw_params = context.payload.get("params")
    params = dict(raw_params) if isinstance(raw_params, dict) else {}
    if context.estimated_points and "estimatedPoints" not in params:
        params["estimatedPoints"] = context.estimated_points
    return params


def _object_id(context: JobContext, *keys: str) -> str:
    for key in keys:
        value = context.payload.get(key)
        if value:
            return str(value)
    return context.job_id


def _nested(context: JobContext, key: str) -> dict[str, Any]:
    value = context.payload.get(key)
    return value if isinstance(value, dict) else {}


def _prompt(context: JobContext) -> str:
    payload = context.payload
    subshot = _nested(context, "subshot")
    scene = _nested(context, "scene")
    character = _nested(context, "character")
    base = "统一角色与写实质感的连续镜头"
    for value in (
        payload.get("prompt"),
        payload.get("imagePrompt"),
        payload.get("description"),
        payload.get("input"),
        subshot.get("imagePrompt"),
        subshot.get("description"),
        scene.get("summary"),
        character.get("description"),
        character.get("name"),
    ):
        if value:
            base = str(value)
            break
    if context.job_type == "portrait.generate":
        required = ("纯色背景", "无阴影", "光线均匀", "全身正面", "构图一致")
        missing = [item for item in required if item not in base]
        if missing:
            base = "，".join([base, *missing, "角色定妆照", "高清写实", "无文字水印"])
    return base


def _metadata(context: JobContext) -> dict[str, Any]:
    """只传递服务端已有快照，不让前端直接选择提供方模型或外部地址。"""

    payload = context.payload
    metadata: dict[str, Any] = {}
    allowed = (
        "fixturePaths",
        "sourcePaths",
        "fixturePath",
        "sourcePath",
        "sceneNumber",
        "subshotKey",
        "fixtureKey",
        "characterName",
        "useFixture",
        "mockFault",
    )
    for key in allowed:
        if key in payload:
            metadata[key] = payload[key]
    for nested_key in ("subshot", "scene", "character"):
        nested = payload.get(nested_key)
        if isinstance(nested, dict):
            metadata[nested_key] = nested
            for key in allowed:
                if key in nested and key not in metadata:
                    metadata[key] = nested[key]
    if "characterName" not in metadata:
        character_name = payload.get("characterName") or _nested(context, "character").get("name")
        if character_name:
            metadata["characterName"] = character_name
    return metadata


def _integer(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float) -> float:
    try:
        result = float(value)
        return result if result > 0 else default
    except (TypeError, ValueError):
        return default


async def _simulated_delay(context: JobContext) -> None:
    settings = _settings(context)
    if settings.generation_mode == "live":
        if context.estimated_points > settings.live_max_points_per_job:
            raise DomainError(
                ErrorCode.INSUFFICIENT_POINTS,
                "单次生成预估点数超过 live 模式预算门禁",
                details={
                    "estimatedPoints": context.estimated_points,
                    "maxPoints": settings.live_max_points_per_job,
                },
            )
        return
    delay = max(0, settings.mock_job_delay_ms) / 1000
    if delay:
        await asyncio.sleep(delay)
    context.raise_if_cancel_requested()


def _warnings(context: JobContext) -> list[str]:
    warnings = context.payload.get("warnings")
    if not isinstance(warnings, list):
        return []
    return [str(item) for item in warnings]


def _points(context: JobContext, artifact_count: int) -> tuple[int, int, int]:
    default_points = context.estimated_points or artifact_count
    raw = context.payload.get(
        "estimatedPoints", context.payload.get("points", default_points)
    )
    points = max(0, _integer(raw, artifact_count))
    return points, points, points


async def _run_text(context: JobContext, task: TextTask) -> dict[str, Any]:
    await _simulated_delay(context)
    settings = _settings(context)
    provider = get_text_provider(settings)
    result = await provider.run(
        task,
        context.payload,
        _params(context),
        idempotency_key=context.idempotency_key,
    )
    encoded = result.to_dict()
    encoded["jobType"] = context.job_type
    encoded["mode"] = settings.generation_mode
    return encoded


async def _run_image(context: JobContext) -> dict[str, Any]:
    await _simulated_delay(context)
    settings = _settings(context)
    provider = get_image_provider(settings)
    provider_name = str(getattr(provider, "provider_name", "mock" if settings.generation_mode == "mock" else "volcengine"))
    is_portrait = context.job_type == "portrait.generate"
    default_count = 4 if is_portrait else 1
    count = _integer(
        context.payload.get("candidateCount", context.payload.get("count")),
        default_count,
    )
    if is_portrait:
        count = 4
    request = ImageRequest(
        prompt=_prompt(context),
        target_id=_object_id(context, "subshotId", "characterId", "sceneId", "targetId", "objectId"),
        count=max(1, count),
        references=context.payload.get("references")
        if isinstance(context.payload.get("references"), list)
        else [],
        aspect_ratio=str(context.payload.get("aspectRatio") or "9:16"),
        style=str(context.payload.get("style") or "写实"),
        tier=str(context.payload.get("tier") or "standard"),
        idempotency_key=context.idempotency_key,
        seed=context.payload.get("seed"),
        parameters=_params(context),
        metadata=_metadata(context),
    )
    handle = await provider.submit(request)
    await provider.poll(handle)
    artifacts = await provider.fetch(handle)
    artifact_dicts = [artifact.to_dict() for artifact in artifacts]
    points, estimated, actual = _points(context, len(artifacts))
    digest = hashlib.sha256(
        "".join(
            artifact.provider_response_digest or artifact.checksum
            for artifact in artifacts
        ).encode("utf-8")
    ).hexdigest()
    return {
        "jobType": context.job_type,
        "provider": provider_name,
        "mode": settings.generation_mode,
        "artifacts": artifact_dicts,
        "points": points,
        "estimatedPoints": estimated,
        "actualPoints": actual,
        "warnings": _warnings(context),
        "providerResponseDigest": digest,
        "rawResponseSummary": {
            "id": handle.provider_task_id,
            "status": "succeeded",
            "artifactCount": len(artifacts),
            "model": (
                "mock-image-v1"
                if settings.generation_mode == "mock"
                else settings.volc_image_model
            ),
        },
    }


async def _run_video(context: JobContext) -> dict[str, Any]:
    await _simulated_delay(context)
    settings = _settings(context)
    provider = get_video_provider(settings)
    provider_name = str(getattr(provider, "provider_name", "mock" if settings.generation_mode == "mock" else "volcengine"))
    payload = context.payload
    script = _nested(context, "script")
    timeline = payload.get("timeline")
    if not isinstance(timeline, list):
        timeline = payload.get("subshots") if isinstance(payload.get("subshots"), list) else []
    duration = _float(
        payload.get("targetDuration")
        or payload.get("duration")
        or script.get("targetDuration"),
        5.0,
    )
    request = VideoRequest(
        prompt=_prompt(context),
        negative_prompt=str(payload.get("negativePrompt") or ""),
        target_id=_object_id(context, "scriptId", "subshotId", "sceneId", "targetId", "objectId"),
        duration=duration,
        timeline=[item for item in timeline if isinstance(item, dict)],
        references=payload.get("references") if isinstance(payload.get("references"), list) else [],
        aspect_ratio=str(payload.get("aspectRatio") or "9:16"),
        style=str(payload.get("style") or "写实"),
        tier=str(payload.get("tier") or "standard"),
        idempotency_key=context.idempotency_key,
        seed=payload.get("seed"),
        parameters=_params(context),
        metadata=_metadata(context),
    )
    handle = await provider.submit(request)
    await provider.poll(handle)
    artifacts = await provider.fetch(handle)
    artifact_dicts = [artifact.to_dict() for artifact in artifacts]
    points, estimated, actual = _points(context, len(artifacts))
    digest = hashlib.sha256(
        "".join(
            artifact.provider_response_digest or artifact.checksum
            for artifact in artifacts
        ).encode("utf-8")
    ).hexdigest()
    return {
        "jobType": context.job_type,
        "provider": provider_name,
        "mode": settings.generation_mode,
        "artifacts": artifact_dicts,
        "points": points,
        "estimatedPoints": estimated,
        "actualPoints": actual,
        "warnings": _warnings(context),
        "providerResponseDigest": digest,
        "rawResponseSummary": {
            "id": handle.provider_task_id,
            "status": "succeeded",
            "artifactCount": len(artifacts),
            "model": (
                "mock-video-v1"
                if settings.generation_mode == "mock"
                else settings.volc_video_model
            ),
        },
    }


def register_mock_executors() -> None:
    """注册全部固定类型；重复调用只覆盖为同一实现，便于应用启动和测试。"""

    for job_type, task in TEXT_JOB_TYPES.items():
        async def text_executor(context: JobContext, task: TextTask = task):
            return await _run_text(context, task)

        register_executor(job_type, text_executor)

    register_executor("keyframe.generate", _run_image)
    register_executor("portrait.generate", _run_image)
    register_executor("video.generate", _run_video)
