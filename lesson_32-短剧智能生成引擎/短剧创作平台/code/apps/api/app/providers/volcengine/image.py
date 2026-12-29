"""火山引擎图片 Provider：调用方舟图片接口并转存到受控存储。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.config import Settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import (
    Artifact,
    ImageRequest,
    ProviderHandle,
    ProviderStatus,
)
from app.providers.storage import store_bytes, store_media
from app.providers.volcengine.client import VolcengineClient, response_digest
from app.providers.volcengine.media import reference_url


def _suffix_for_mime(mime: str | None, data: bytes) -> str:
    normalized = (mime or "").split(";", 1)[0].strip().lower()
    if normalized == "image/jpeg":
        return ".jpg"
    if normalized == "image/webp":
        return ".webp"
    if normalized == "image/png":
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


class VolcengineImageProvider:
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
        self._canceled: set[str] = set()

    def _request_body(self, request: ImageRequest) -> dict[str, Any]:
        model = (self.settings.volc_image_model or "").strip()
        raw_params = request.parameters or {}
        allowed_params = {
            key: raw_params[key]
            for key in (
                "guidance_scale",
                "cfg_scale",
                "steps",
                "style",
                "sequential_image_generation",
                "optimize_prompt_options",
                "response_format",
            )
            if key in raw_params
        }
        body: dict[str, Any] = {
            "model": model,
            "prompt": request.prompt,
            "response_format": str(raw_params.get("response_format") or "url"),
            "size": str(raw_params.get("size") or self.settings.volc_image_size),
            "n": max(1, int(request.count or 1)),
            "watermark": False,
            **allowed_params,
        }
        if request.seed is not None:
            body["seed"] = request.seed
        images = [
            reference_url(item, self.storage_dir)
            for item in request.references
            if isinstance(item, dict)
        ]
        images = [item for item in images if item]
        if images:
            body["image"] = images
        return body

    async def submit(self, req: ImageRequest) -> ProviderHandle:
        response = await self.client.request_json(
            "POST",
            "/images/generations",
            self._request_body(req),
        )
        provider_task_id = str(
            response.get("id")
            or response.get("request_id")
            or f"img-{hashlib.sha256(req.idempotency_key.encode()).hexdigest()[:20]}"
        )
        return ProviderHandle(
            provider_task_id=provider_task_id,
            provider="volcengine",
            idempotency_key=req.idempotency_key,
            metadata={
                "response": response,
                "durationHint": None,
            },
        )

    async def poll(self, handle: ProviderHandle) -> ProviderStatus:
        if handle.provider_task_id in self._canceled:
            return ProviderStatus(state="canceled", progress=0)
        response = handle.metadata.get("response")
        if not isinstance(response, dict):
            return ProviderStatus(
                state="failed",
                error_code=ErrorCode.PROVIDER_ERROR,
                error_message="图片任务响应缺失",
            )
        data = response.get("data")
        if isinstance(data, list) and data:
            return ProviderStatus(
                state="succeeded",
                progress=100,
                provider_response_digest=response_digest(response),
            )
        error = response.get("error") if isinstance(response.get("error"), dict) else {}
        return ProviderStatus(
            state="failed",
            error_code=ErrorCode.CONTENT_REJECTED
            if error.get("code")
            else ErrorCode.PROVIDER_ERROR,
            error_message=str(error.get("message") or "图片任务未返回产物"),
            provider_response_digest=response_digest(response),
        )

    async def cancel(self, handle: ProviderHandle) -> None:
        # 方舟同步图片接口没有任务取消端点，标记本地取消以避免后续 fetch 转存。
        self._canceled.add(handle.provider_task_id)

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]:
        if handle.provider_task_id in self._canceled:
            return []
        response = handle.metadata.get("response")
        if not isinstance(response, dict):
            raise DomainError(ErrorCode.PROVIDER_ERROR, "图片任务响应缺失")
        data = response.get("data")
        if not isinstance(data, list) or not data:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎图片任务没有返回图片")

        digest = response_digest(response)
        artifacts: list[Artifact] = []
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                continue
            if item.get("b64_json"):
                media_bytes, mime = await self.client.download_bytes(
                    f"data:image/png;base64,{item['b64_json']}"
                )
            else:
                url = str(item.get("url") or item.get("image_url") or "")
                if not url:
                    continue
                media_bytes, mime = await self.client.download_bytes(url)
            if not media_bytes:
                continue
            suffix = _suffix_for_mime(mime, media_bytes)
            stored = store_bytes(media_bytes, suffix, self.storage_dir, "image")
            artifact = store_media(
                stored,
                self.storage_dir,
                "image",
                original_name=f"{handle.provider_task_id}-{index + 1}{suffix}",
                provider_response_digest=digest,
                metadata={
                    "provider": "volcengine",
                    "model": self.settings.volc_image_model,
                    "candidate": index + 1,
                },
            )
            artifacts.append(artifact)
        if not artifacts:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎图片产物下载为空")
        return artifacts
