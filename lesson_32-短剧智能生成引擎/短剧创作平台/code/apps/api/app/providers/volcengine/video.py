"""火山引擎视频 Provider：异步任务提交、轮询、取消与产物转存。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.config import Settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import (
    Artifact,
    ProviderHandle,
    ProviderStatus,
    VideoRequest,
)
from app.providers.storage import store_bytes, store_media
from app.providers.volcengine.client import VolcengineClient, response_digest
from app.providers.volcengine.media import reference_url


def _video_text_prompt(request: VideoRequest) -> str:
    """把脚本提示词、连续时间轴、负向约束和参考编号组织成视频指令。"""

    sections = [request.prompt.strip()]
    timeline_lines: list[str] = []
    for index, item in enumerate(request.timeline, start=1):
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        description = str(
            item.get("description") or item.get("imagePrompt") or "连续画面"
        ).strip()
        details: list[str] = []
        for key, label in (
            ("shotSize", "景别"),
            ("cameraAngle", "机位"),
            ("cameraMove", "运镜"),
            ("shotType", "镜头类型"),
        ):
            value = item.get(key)
            if value:
                details.append(f"{label}{value}")
        dialogue = str(item.get("dialogue") or "").strip()
        if dialogue:
            dialogue_type = str(item.get("dialogueType") or "dialogue")
            details.append(("旁白：" if dialogue_type == "narration" else "台词：") + dialogue)
        suffix = f"；{'，'.join(details)}" if details else ""
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            timeline_lines.append(
                f"{float(start):g}-{float(end):g}s：{description}{suffix}"
            )
        else:
            timeline_lines.append(f"镜头{index}：{description}{suffix}")
    if timeline_lines:
        sections.append(
            "严格按以下连续时间轴生成，不得跳段、倒序或改变关键动作：\n"
            + "\n".join(timeline_lines)
        )
    if request.negative_prompt.strip():
        sections.append(f"避免出现：{request.negative_prompt.strip()}")
    reference_lines: list[str] = []
    for reference in request.references:
        if not isinstance(reference, dict):
            continue
        alias = str(reference.get("alias") or "").strip()
        role = str(reference.get("role") or "").strip()
        modality = str(reference.get("modality") or "").strip()
        if alias:
            reference_lines.append(
                f"{alias}：{role or '参考'}，{modality or 'image'}"
            )
    if reference_lines:
        sections.append(
            "参考素材按提交顺序生效，提示词中的编号只指代对应素材：\n"
            + "\n".join(reference_lines)
        )
    return "\n\n".join(section for section in sections if section)


def _content_parts(request: VideoRequest, storage_dir: Path) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = [
        {"type": "text", "text": _video_text_prompt(request)}
    ]
    for reference in request.references:
        if not isinstance(reference, dict):
            continue
        url = reference_url(reference, storage_dir)
        if not url:
            continue
        modality = str(
            reference.get("modality")
            or reference.get("kind")
            or reference.get("role")
            or "image"
        ).lower()
        if modality == "video" or modality == "motion":
            parts.append({"type": "video_url", "video_url": {"url": url}})
        elif modality == "audio":
            parts.append({"type": "audio_url", "audio_url": {"url": url}})
        else:
            parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def _video_url(payload: dict[str, Any]) -> str:
    content = payload.get("content")
    if isinstance(content, dict):
        for key in ("video_url", "url"):
            value = content.get(key)
            if isinstance(value, dict):
                value = value.get("url")
            if value:
                return str(value)
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            value = item.get("video_url") or item.get("url")
            if isinstance(value, dict):
                value = value.get("url")
            if value:
                return str(value)
    result = payload.get("result")
    if isinstance(result, dict):
        for key in ("video_url", "url"):
            if result.get(key):
                return str(result[key])
    return ""


def _status_value(payload: dict[str, Any]) -> str:
    raw = str(
        payload.get("status")
        or payload.get("state")
        or (payload.get("result") or {}).get("status")
        or ""
    ).lower()
    if raw in {"queued", "pending", "submitted", "waiting"}:
        return "queued"
    if raw in {"running", "processing", "generating", "in_progress"}:
        return "running"
    if raw in {"succeeded", "success", "completed", "done"}:
        return "succeeded"
    if raw in {"canceled", "cancelled"}:
        return "canceled"
    return "failed"


def _error_detail(payload: dict[str, Any]) -> tuple[str, str]:
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    return (
        str(error.get("code") or payload.get("error_code") or "PROVIDER_ERROR"),
        str(error.get("message") or payload.get("error_message") or "视频任务失败"),
    )


class VolcengineVideoProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        storage_dir: str | Path,
        client: VolcengineClient | None = None,
    ) -> None:
        self.settings = settings
        self.storage_dir = Path(storage_dir)
        self.client = client or VolcengineClient(settings)
        self._requests: dict[str, VideoRequest] = {}
        self._canceled: set[str] = set()

    def _request_body(self, request: VideoRequest) -> dict[str, Any]:
        model = (self.settings.volc_video_model or "").strip()
        raw_params = request.parameters or {}
        body: dict[str, Any] = {
            "model": model,
            "content": _content_parts(request, self.storage_dir),
            "ratio": request.aspect_ratio or "9:16",
            "duration": round(max(1.0, float(request.duration or 5.0)), 3),
            "resolution": str(
                raw_params.get("resolution") or self.settings.volc_video_resolution
            ),
            "watermark": False,
        }
        if request.seed is not None:
            body["seed"] = request.seed
        camera_fixed = raw_params.get("camera_fixed")
        if isinstance(camera_fixed, bool):
            body["camera_fixed"] = camera_fixed
        return body

    async def submit(self, req: VideoRequest) -> ProviderHandle:
        response = await self.client.request_json(
            "POST",
            "/contents/generations/tasks",
            self._request_body(req),
        )
        task_id = str(response.get("id") or response.get("task_id") or "")
        if not task_id:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎视频任务未返回任务 ID")
        self._requests[task_id] = req
        return ProviderHandle(
            provider_task_id=task_id,
            provider="volcengine",
            idempotency_key=req.idempotency_key,
            metadata={"submitResponse": response, "duration": req.duration},
        )

    async def poll(self, handle: ProviderHandle) -> ProviderStatus:
        if handle.provider_task_id in self._canceled:
            return ProviderStatus(state="canceled", progress=0)
        response = await self.client.request_json(
            "GET",
            f"/contents/generations/tasks/{handle.provider_task_id}",
        )
        handle.metadata["lastResponse"] = response
        state = _status_value(response)
        progress = response.get("progress")
        try:
            progress_value = int(progress)
        except (TypeError, ValueError):
            progress_value = {"queued": 5, "running": 55, "succeeded": 100}.get(state, 0)
        if state == "failed":
            code, message = _error_detail(response)
            error_code = (
                ErrorCode.CONTENT_REJECTED
                if any(marker in f"{code} {message}".lower() for marker in ("sensitive", "moderation", "审核", "违规"))
                else ErrorCode.PROVIDER_ERROR
            )
            return ProviderStatus(
                state="failed",
                progress=progress_value,
                error_code=error_code,
                error_message=message,
                provider_response_digest=response_digest(response),
            )
        if state == "succeeded" and not _video_url(response):
            return ProviderStatus(
                state="failed",
                progress=100,
                error_code=ErrorCode.PROVIDER_ERROR,
                error_message="视频任务完成但未返回视频地址",
                provider_response_digest=response_digest(response),
            )
        return ProviderStatus(
            state=state,
            progress=min(100, max(0, progress_value)),
            provider_response_digest=response_digest(response),
        )

    async def cancel(self, handle: ProviderHandle) -> None:
        self._canceled.add(handle.provider_task_id)
        try:
            await self.client.request_json(
                "DELETE",
                f"/contents/generations/tasks/{handle.provider_task_id}",
            )
        except DomainError:
            # 任务若已结束或提供方不支持取消，保留本地取消状态，不删除已有产物。
            return

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]:
        if handle.provider_task_id in self._canceled:
            return []
        response = handle.metadata.get("lastResponse")
        if not isinstance(response, dict):
            response = await self.client.request_json(
                "GET",
                f"/contents/generations/tasks/{handle.provider_task_id}",
            )
        url = _video_url(response)
        if not url:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎视频任务未返回视频地址")
        media_bytes, _mime = await self.client.download_bytes(url)
        if not media_bytes:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎视频产物下载为空")
        stored = store_bytes(media_bytes, ".mp4", self.storage_dir, "video")
        artifact = store_media(
            stored,
            self.storage_dir,
            "video",
            original_name=f"{handle.provider_task_id}.mp4",
            provider_response_digest=response_digest(response),
            metadata={
                "provider": "volcengine",
                "model": self.settings.volc_video_model,
                "taskId": handle.provider_task_id,
            },
        )
        if artifact.duration is None:
            request = self._requests.get(handle.provider_task_id)
            artifact.duration = request.duration if request is not None else None
            artifact.metadata["durationSource"] = "request_fallback"
        return [artifact]
