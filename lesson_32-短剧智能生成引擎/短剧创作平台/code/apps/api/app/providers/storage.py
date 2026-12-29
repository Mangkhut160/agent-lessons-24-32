"""受控媒体存储：内容寻址保存原件，并单独生成 320px WebP 缩略图。"""

import hashlib
import os
import shutil
from pathlib import Path

from PIL import Image, ImageOps

from app.providers.fixtures import read_video_duration, sha256_file
from app.providers.base import Artifact

THUMBNAIL_WIDTH = 320


def _mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".png":
        return "image/png"
    if suffix == ".webp":
        return "image/webp"
    if suffix in {".mp4", ".m4v"}:
        return "video/mp4"
    if suffix == ".mov":
        return "video/quicktime"
    if suffix == ".mp3":
        return "audio/mpeg"
    if suffix == ".wav":
        return "audio/wav"
    if suffix == ".m4a":
        return "audio/mp4"
    if suffix == ".aac":
        return "audio/aac"
    if suffix == ".flac":
        return "audio/flac"
    if suffix == ".ogg":
        return "audio/ogg"
    return "application/octet-stream"


def _storage_key(path: Path, storage_dir: Path) -> str:
    return path.resolve().relative_to(storage_dir.resolve()).as_posix()


def _atomic_copy(source: Path, destination: Path) -> None:
    if destination.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def store_bytes(data: bytes, suffix: str, storage_dir: Path, kind: str) -> Path:
    """保存 Mock 生成的图片字节，文件名由内容哈希确定，重抽同内容不新增文件。"""

    checksum = hashlib.sha256(data).hexdigest()
    directory = storage_dir / f"{kind}s"
    destination = directory / f"{checksum}{suffix}"
    if not destination.exists():
        directory.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.tmp")
        temporary.write_bytes(data)
        os.replace(temporary, destination)
    return destination


def create_image_thumbnail(
    source: Path, storage_dir: Path, *, source_checksum: str | None = None
) -> tuple[Path, int, int]:
    checksum = source_checksum or sha256_file(source)
    destination = storage_dir / "thumbnails" / f"{checksum}_w{THUMBNAIL_WIDTH}.webp"
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened)
        width, height = image.size
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            thumbnail = image.convert("RGB")
            target_height = max(1, round(height * THUMBNAIL_WIDTH / max(width, 1)))
            thumbnail.thumbnail((THUMBNAIL_WIDTH, target_height), Image.Resampling.LANCZOS)
            temporary = destination.with_name(f".{destination.name}.tmp")
            thumbnail.save(temporary, format="WEBP", quality=85)
            os.replace(temporary, destination)
    return destination, width, height


def store_media(
    source: Path,
    storage_dir: Path,
    kind: str,
    *,
    thumbnail_source: Path | None = None,
    original_name: str | None = None,
    duration: float | None = None,
    provider_response_digest: str = "",
    metadata: dict | None = None,
) -> Artifact:
    """复制不可变原件并返回可入库的存储键、校验和与媒体信息。"""

    storage_dir.mkdir(parents=True, exist_ok=True)
    checksum = sha256_file(source)
    suffix = source.suffix.lower() or ".bin"
    destination = storage_dir / f"{kind}s" / f"{checksum}{suffix}"
    if source.resolve() != destination.resolve():
        _atomic_copy(source, destination)

    width: int | None = None
    height: int | None = None
    thumbnail_path: Path | None = None
    if kind == "image":
        thumbnail_path, width, height = create_image_thumbnail(
            destination, storage_dir, source_checksum=checksum
        )
    elif thumbnail_source is not None:
        thumbnail_path, _width, _height = create_image_thumbnail(
            thumbnail_source, storage_dir
        )

    media_duration = duration
    if kind == "video" and media_duration is None:
        media_duration = read_video_duration(destination)

    return Artifact(
        kind=kind,
        storage_path=str(destination.resolve()),
        storage_key=_storage_key(destination, storage_dir),
        checksum=checksum,
        provider_response_digest=provider_response_digest,
        width=width,
        height=height,
        duration=media_duration,
        thumbnail_path=str(thumbnail_path.resolve()) if thumbnail_path else None,
        thumbnail_key=_storage_key(thumbnail_path, storage_dir)
        if thumbnail_path
        else None,
        mime_type=_mime_type(destination),
        size_bytes=destination.stat().st_size,
        original_name=original_name or source.name,
        metadata=metadata or {},
    )
