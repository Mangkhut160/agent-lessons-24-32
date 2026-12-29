"""视频 Provider 的 Mock 实现：只复制夹具并落盘，不返回外部视频地址。"""

import hashlib
from pathlib import Path

from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import (
    Artifact,
    ProviderHandle,
    ProviderStatus,
    VideoRequest,
)
from app.providers.fixtures import IMAGE_SUFFIXES, load_fixture_index
from app.providers.mock.faults import collect_fixture_paths, raise_for_fault, resolve_fault
from app.providers.mock.media import select_video_paths
from app.providers.storage import store_media


def _check_fault(request: VideoRequest) -> None:
    metadata = request.metadata
    fault = resolve_fault(
        object_id=request.target_id or "video",
        idempotency_key=request.idempotency_key,
        mock_fault=metadata.get("mockFault"),
        fixture_paths=collect_fixture_paths(metadata),
    )
    raise_for_fault(fault)


def _fallback_duration(request: VideoRequest) -> float:
    # 时间轴通常是从 0 开始的连续绝对区间，最大 end 才是脚本总时长；
    # 只有缺少 end 时才累加各段 duration，避免把多段误算成最长的一段。
    max_end = 0.0
    duration_sum = 0.0
    for segment in request.timeline:
        try:
            start = float(segment.get("start", 0) or 0)
            end = float(segment.get("end", 0) or 0)
            raw_duration = segment.get("duration")
            segment_duration = (
                float(raw_duration)
                if raw_duration is not None
                else max(0.0, end - start)
            )
        except (TypeError, ValueError):
            continue
        max_end = max(max_end, end)
        duration_sum += max(0.0, segment_duration)
    timeline_total = max_end or duration_sum
    duration = timeline_total or request.duration or 5.0
    return round(max(0.1, float(duration)), 3)


def _nearby_thumbnail(source: Path) -> Path | None:
    try:
        images = sorted(
            path
            for path in source.parent.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
    except OSError:
        return None
    return images[0] if images else None


class MockVideoProvider:
    def __init__(self, storage_dir: str | Path, index: dict | None = None) -> None:
        self.storage_dir = Path(storage_dir)
        self._index = index
        self._requests: dict[str, VideoRequest] = {}
        self._canceled: set[str] = set()

    async def submit(self, req: VideoRequest) -> ProviderHandle:
        _check_fault(req)
        handle_id = "mock-vid-" + hashlib.sha256(
            f"{req.target_id}:{req.idempotency_key}:{req.prompt}".encode("utf-8")
        ).hexdigest()[:24]
        self._requests[handle_id] = req
        return ProviderHandle(
            provider_task_id=handle_id,
            provider="mock",
            idempotency_key=req.idempotency_key,
            metadata={"duration": req.duration},
        )

    async def poll(self, handle: ProviderHandle) -> ProviderStatus:
        if handle.provider_task_id in self._canceled:
            return ProviderStatus(state="canceled", progress=0)
        if handle.provider_task_id not in self._requests:
            return ProviderStatus(
                state="failed",
                error_code=ErrorCode.PROVIDER_ERROR,
                error_message="Mock 视频任务不存在",
            )
        return ProviderStatus(state="succeeded", progress=100)

    async def cancel(self, handle: ProviderHandle) -> None:
        self._canceled.add(handle.provider_task_id)

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]:
        request = self._requests.get(handle.provider_task_id)
        if request is None:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "Mock 视频任务不存在")
        if handle.provider_task_id in self._canceled:
            return []

        source_paths = select_video_paths(request, self._index or load_fixture_index())
        if not source_paths:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "没有可用的 Mock 视频夹具")

        fallback_duration = _fallback_duration(request)
        artifacts: list[Artifact] = []
        try:
            for source in source_paths:
                artifact = store_media(
                    source,
                    self.storage_dir,
                    "video",
                    thumbnail_source=_nearby_thumbnail(source),
                    original_name=source.name,
                    metadata={
                        "provider": "mock",
                        "source": "fixture",
                        "fixturePath": str(source),
                    },
                )
                if artifact.duration is None:
                    # 与索引一致：读不到 MP4 时长时使用子分镜/时间轴区间总时长。
                    artifact.duration = fallback_duration
                    artifact.metadata["durationSource"] = "timeline_fallback"
                else:
                    artifact.metadata["durationSource"] = "mp4_mvhd"
                artifact.provider_response_digest = hashlib.sha256(
                    f"mock-video:{artifact.checksum}:{artifact.duration}".encode("utf-8")
                ).hexdigest()
                artifacts.append(artifact)
            return artifacts
        except OSError as exc:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR, "Mock 视频写入受控存储失败"
            ) from exc
