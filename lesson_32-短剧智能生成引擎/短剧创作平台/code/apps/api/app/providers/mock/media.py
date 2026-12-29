"""图片/视频 Mock 共用的夹具选择逻辑。"""

import hashlib
import re
from pathlib import Path
from typing import Any

from app.providers.fixtures import load_fixture_index, resolve_repo_path


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _metadata(request: Any) -> dict[str, Any]:
    return request.metadata if isinstance(request.metadata, dict) else {}


def explicit_paths(request: Any) -> list[Path]:
    metadata = _metadata(request)
    raw = metadata.get("fixturePaths") or metadata.get("sourcePaths")
    if raw is None:
        raw = metadata.get("fixturePath") or metadata.get("sourcePath")
    if isinstance(raw, (str, Path)):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    return [resolve_repo_path(str(item)) for item in raw if item]


def _find_subshot(index: dict[str, Any], request: Any) -> dict[str, Any] | None:
    metadata = _metadata(request)
    nested = metadata.get("subshot") if isinstance(metadata.get("subshot"), dict) else {}
    scene_number = _as_int(metadata.get("sceneNumber") or nested.get("sceneNumber"))
    subshot_key = metadata.get("subshotKey") or nested.get("key")
    fixture_key = metadata.get("fixtureKey") or nested.get("fixtureKey")

    if fixture_key and not subshot_key:
        normalized = str(fixture_key).replace("/", ":")
        match = re.search(r"(?:场景)?(\d+):(s\d+)$", normalized)
        if match:
            scene_number = scene_number or _as_int(match.group(1))
            subshot_key = match.group(2)
    if scene_number is None and not subshot_key:
        return None

    for scene in index.get("scenes", []):
        if scene_number is not None and scene.get("number") != scene_number:
            continue
        for subshot in scene.get("subshots", []):
            if subshot_key is None or subshot.get("key") == subshot_key:
                return {**subshot, "sceneNumber": scene.get("number")}
    return None


def portrait_paths(request: Any, index: dict[str, Any]) -> list[Path] | None:
    character_name = _metadata(request).get("characterName")
    if not character_name:
        return None
    for character in index.get("characters", []):
        if character.get("name") != character_name:
            continue
        return [
            resolve_repo_path(item["path"])
            for item in character.get("portraits", [])
            if item.get("path")
        ]
    return []


def subshot_image_paths(request: Any, index: dict[str, Any]) -> list[Path] | None:
    subshot = _find_subshot(index, request)
    if subshot is None:
        return None
    return [
        resolve_repo_path(item["path"])
        for item in subshot.get("images", [])
        if item.get("path")
    ]


def all_video_paths(index: dict[str, Any]) -> list[Path]:
    paths: list[Path] = []
    for scene in index.get("scenes", []):
        for subshot in scene.get("subshots", []):
            for video in subshot.get("videos", []):
                if video.get("path"):
                    paths.append(resolve_repo_path(video["path"]))
    return paths


def deterministic_offset(request: Any, size: int) -> int:
    seed = request.seed
    if seed is None:
        raw = f"{request.target_id}:{request.idempotency_key}:{request.prompt}"
        seed = int(hashlib.sha256(raw.encode("utf-8")).hexdigest(), 16)
    return int(seed) % size


def select_image_paths(request: Any, index: dict[str, Any] | None = None) -> list[Path]:
    explicit = explicit_paths(request)
    if explicit:
        return explicit
    catalog = index or load_fixture_index()
    portraits = portrait_paths(request, catalog)
    if portraits is not None:
        return portraits
    subshot_images = subshot_image_paths(request, catalog)
    if subshot_images is not None:
        return subshot_images
    if _metadata(request).get("useFixture") is True:
        all_images: list[Path] = []
        for scene in catalog.get("scenes", []):
            for subshot in scene.get("subshots", []):
                all_images.extend(
                    resolve_repo_path(item["path"])
                    for item in subshot.get("images", [])
                    if item.get("path")
                )
        if all_images:
            offset = deterministic_offset(request, len(all_images))
            return [all_images[offset]]
    return []


def select_video_paths(request: Any, index: dict[str, Any] | None = None) -> list[Path]:
    explicit = explicit_paths(request)
    if explicit:
        return explicit
    catalog = index or load_fixture_index()
    subshot = _find_subshot(catalog, request)
    if subshot is not None:
        paths = [
            resolve_repo_path(item["path"])
            for item in subshot.get("videos", [])
            if item.get("path")
        ]
        if paths:
            return paths

    videos = all_video_paths(catalog)
    if not videos:
        return []
    offset = deterministic_offset(request, len(videos))
    count = max(1, int(getattr(request, "count", 1) or 1))
    return [videos[(offset + position) % len(videos)] for position in range(count)]
