"""图片 Provider 的 Mock 实现：复用原始图片或生成确定性的占位画面。"""

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from app.domain.errors import DomainError
from app.models.enums import ErrorCode
from app.providers.base import (
    Artifact,
    ImageRequest,
    ProviderHandle,
    ProviderStatus,
)
from app.providers.fixtures import load_fixture_index
from app.providers.mock.faults import collect_fixture_paths, raise_for_fault, resolve_fault
from app.providers.mock.media import select_image_paths
from app.providers.storage import store_bytes, store_media


def _check_fault(request: ImageRequest) -> None:
    metadata = request.metadata
    fault = resolve_fault(
        object_id=request.target_id or "image",
        idempotency_key=request.idempotency_key,
        mock_fault=metadata.get("mockFault"),
        fixture_paths=collect_fixture_paths(metadata),
    )
    raise_for_fault(fault)


def _placeholder_png(request: ImageRequest, position: int) -> bytes:
    seed_material = (
        f"{request.target_id}:{request.idempotency_key}:{request.prompt}:{position}"
    ).encode("utf-8")
    seed = hashlib.sha256(seed_material).digest()
    width, height = 720, 1280
    top = (18 + seed[0] % 30, 28 + seed[1] % 35, 42 + seed[2] % 45)
    bottom = (8 + seed[3] % 20, 12 + seed[4] % 25, 20 + seed[5] % 30)
    image = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        color = tuple(
            round(top[channel] * (1 - ratio) + bottom[channel] * ratio)
            for channel in range(3)
        )
        draw.line((0, y, width, y), fill=color)

    # 无文字的几何构图只用于区分镜头，避免依赖本机中文字体。
    horizon = 760 + seed[6] % 180
    draw.rectangle((0, horizon, width, height), fill=(20, 24, 28))
    center_x = 260 + seed[7] % 200
    head_radius = 42 + seed[8] % 18
    draw.ellipse(
        (center_x - head_radius, 470, center_x + head_radius, 470 + head_radius * 2),
        fill=(92, 98, 105),
    )
    draw.rounded_rectangle(
        (center_x - 95, 570, center_x + 95, 930),
        radius=42,
        fill=(58, 66, 76),
    )
    draw.polygon(
        [(0, 1010), (180, 870), (330, 1000), (510, 840), (720, 990), (720, 1280), (0, 1280)],
        fill=(30, 38, 46),
    )
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _reference_png(
    request: ImageRequest, storage_dir: Path
) -> bytes | None:
    """参考图生图的 Mock：从受控存储取第一张参考图并输出新的 PNG 版本。"""

    storage_root = storage_dir.resolve()
    for reference in request.references:
        if not isinstance(reference, dict):
            continue
        storage_key = str(reference.get("storageKey") or "").strip()
        if not storage_key:
            continue
        candidate = (storage_root / storage_key).resolve()
        try:
            candidate.relative_to(storage_root)
        except ValueError:
            continue
        if not candidate.is_file():
            continue
        try:
            with Image.open(candidate) as opened:
                image = ImageOps.exif_transpose(opened).convert("RGB")
                image = ImageOps.fit(
                    image,
                    (720, 1280),
                    method=Image.Resampling.LANCZOS,
                )
                overlay = Image.new("RGB", image.size, (10, 18, 30))
                image = Image.blend(image, overlay, 0.04)
                output = io.BytesIO()
                image.save(output, format="PNG", optimize=True)
                return output.getvalue()
        except OSError:
            continue
    return None


class MockImageProvider:
    def __init__(self, storage_dir: str | Path, index: dict | None = None) -> None:
        self.storage_dir = Path(storage_dir)
        self._index = index
        self._requests: dict[str, ImageRequest] = {}
        self._canceled: set[str] = set()

    async def submit(self, req: ImageRequest) -> ProviderHandle:
        _check_fault(req)
        handle_id = "mock-img-" + hashlib.sha256(
            f"{req.target_id}:{req.idempotency_key}:{req.prompt}".encode("utf-8")
        ).hexdigest()[:24]
        self._requests[handle_id] = req
        return ProviderHandle(
            provider_task_id=handle_id,
            provider="mock",
            idempotency_key=req.idempotency_key,
            metadata={"count": req.count},
        )

    async def poll(self, handle: ProviderHandle) -> ProviderStatus:
        if handle.provider_task_id in self._canceled:
            return ProviderStatus(state="canceled", progress=0)
        if handle.provider_task_id not in self._requests:
            return ProviderStatus(
                state="failed",
                error_code=ErrorCode.PROVIDER_ERROR,
                error_message="Mock 图片任务不存在",
            )
        return ProviderStatus(state="succeeded", progress=100)

    async def cancel(self, handle: ProviderHandle) -> None:
        self._canceled.add(handle.provider_task_id)

    async def fetch(self, handle: ProviderHandle) -> list[Artifact]:
        request = self._requests.get(handle.provider_task_id)
        if request is None:
            raise DomainError(ErrorCode.PROVIDER_ERROR, "Mock 图片任务不存在")
        if handle.provider_task_id in self._canceled:
            return []

        index = self._index or load_fixture_index()
        reference_data = _reference_png(request, self.storage_dir)
        if reference_data is not None:
            source = store_bytes(reference_data, ".png", self.storage_dir, "image")
            artifact = store_media(
                source,
                self.storage_dir,
                "image",
                original_name=f"mock-reference-{handle.provider_task_id}.png",
                metadata={
                    "provider": "mock",
                    "source": "reference",
                    "referenceCount": len(request.references),
                },
            )
            artifact.provider_response_digest = hashlib.sha256(
                f"mock-reference-image:{handle.provider_task_id}:{artifact.checksum}".encode(
                    "utf-8"
                )
            ).hexdigest()
            return [artifact]
        source_paths = select_image_paths(request, index)
        artifacts: list[Artifact] = []
        try:
            if source_paths:
                for source in source_paths:
                    artifact = store_media(
                        source,
                        self.storage_dir,
                        "image",
                        original_name=source.name,
                        metadata={
                            "provider": "mock",
                            "source": "fixture",
                            "fixturePath": str(source),
                        },
                    )
                    artifact.provider_response_digest = hashlib.sha256(
                        f"mock-image:{artifact.checksum}".encode("utf-8")
                    ).hexdigest()
                    artifacts.append(artifact)
                return artifacts

            count = max(1, min(8, int(request.count or 1)))
            for position in range(count):
                data = _placeholder_png(request, position)
                source = store_bytes(data, ".png", self.storage_dir, "image")
                artifact = store_media(
                    source,
                    self.storage_dir,
                    "image",
                    original_name=f"mock-{handle.provider_task_id}-{position + 1}.png",
                    metadata={"provider": "mock", "source": "generated", "candidate": position + 1},
                )
                artifact.provider_response_digest = hashlib.sha256(
                    f"mock-image:{handle.provider_task_id}:{position}".encode("utf-8")
                ).hexdigest()
                artifacts.append(artifact)
            return artifacts
        except OSError as exc:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR, "Mock 图片写入受控存储失败"
            ) from exc
