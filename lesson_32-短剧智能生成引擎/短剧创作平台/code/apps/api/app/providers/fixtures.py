"""只读扫描 ../materials/data/ 并生成可移植的 Mock 夹具索引。

索引只保存相对工程根的路径、镜头文本和媒体元数据；二进制仍保留在
../materials/data/，seed 或 Mock 生成时才复制到 ../runtime/var/storage。
"""

import argparse
import hashlib
import json
import os
import re
import struct
from pathlib import Path
from typing import Any, BinaryIO

from PIL import Image

DATASET_NAME = "流浪地球-第二章-逃逸时代"
DATA_RELATIVE_PATH = Path("../materials/data")
INDEX_RELATIVE_PATH = Path("harness/fixtures/index.json")
PROFILE_RELATIVE_PATH = Path("harness/fixtures/scene_profiles.json")
MANIFEST_RELATIVE_PATH = Path("harness/data-manifest.sha256")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v"}
DEFAULT_SHOT_DURATION = 3.0


class DataManifestError(RuntimeError):
    """原始素材清单缺失或哈希不一致时中止导入。"""


def repository_root() -> Path:
    # code/apps/api/app/providers/fixtures.py 向上四级为工程根 code/。
    return Path(__file__).resolve().parents[4]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_data_manifest(root: Path | None = None) -> list[str]:
    """逐项核对 manifest；任何缺失、路径异常或哈希变化都立即抛错。"""

    base = root or repository_root()
    data_root = (base / DATA_RELATIVE_PATH).resolve()
    manifest = base / MANIFEST_RELATIVE_PATH
    if not manifest.is_file():
        raise DataManifestError(f"找不到原始素材校验清单: {manifest}")

    checked: list[str] = []
    for line_number, raw_line in enumerate(
        manifest.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise DataManifestError(f"manifest 第 {line_number} 行格式无效")
        expected, raw_path = parts
        relative = raw_path.strip().lstrip("*")
        path = (base / relative).resolve()
        try:
            path.relative_to(data_root)
        except ValueError as exc:
            raise DataManifestError(f"manifest 路径越出 materials/data/: {relative}") from exc
        if not path.is_file():
            raise DataManifestError(f"原始素材缺失: {relative}")
        actual = sha256_file(path)
        if actual.lower() != expected.lower():
            raise DataManifestError(
                f"原始素材哈希变化: {relative}\nexpected={expected}\nactual={actual}"
            )
        checked.append(relative)

    if not checked:
        raise DataManifestError("manifest 没有任何有效条目")
    return checked


def _natural_key(value: str) -> tuple[Any, ...]:
    return tuple(
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", value)
    )


def _relative(path: Path, root: Path) -> str:
    return Path(os.path.relpath(path.resolve(), root.resolve())).as_posix()


def _image_metadata(path: Path) -> tuple[int | None, int | None]:
    try:
        with Image.open(path) as image:
            return image.width, image.height
    except (OSError, ValueError):
        return None, None


def _box_header(
    file_obj: BinaryIO, start: int, end: int
) -> tuple[str, int, int] | None:
    file_obj.seek(start)
    header = file_obj.read(8)
    if len(header) < 8:
        return None
    size32 = struct.unpack(">I", header[:4])[0]
    box_type = header[4:8].decode("ascii", errors="ignore")
    header_size = 8
    if size32 == 1:
        extended = file_obj.read(8)
        if len(extended) != 8:
            return None
        size = struct.unpack(">Q", extended)[0]
        header_size = 16
    elif size32 == 0:
        size = end - start
    else:
        size = size32
    box_end = start + size
    if size < header_size or box_end > end or not box_type:
        return None
    return box_type, start + header_size, box_end


def _find_mvhd_duration(file_obj: BinaryIO, start: int, end: int) -> float | None:
    """读取 MP4 mvhd，避免为获取时长额外依赖 ffprobe。"""

    containers = {"moov", "trak", "mdia", "minf", "stbl"}
    position = start
    while position + 8 <= end:
        header = _box_header(file_obj, position, end)
        if header is None:
            return None
        box_type, content_start, box_end = header
        if box_type == "mvhd":
            file_obj.seek(content_start)
            data = file_obj.read(32)
            if len(data) < 20:
                return None
            version = data[0]
            if version == 0:
                timescale = struct.unpack(">I", data[12:16])[0]
                duration = struct.unpack(">I", data[16:20])[0]
            elif version == 1 and len(data) >= 32:
                timescale = struct.unpack(">I", data[20:24])[0]
                duration = struct.unpack(">Q", data[24:32])[0]
            else:
                return None
            if timescale > 0:
                return round(duration / timescale, 3)
            return None
        if box_type in containers:
            found = _find_mvhd_duration(file_obj, content_start, box_end)
            if found is not None:
                return found
        position = box_end
    return None


def read_video_duration(path: Path) -> float | None:
    try:
        file_size = path.stat().st_size
        with path.open("rb") as file_obj:
            return _find_mvhd_duration(file_obj, 0, file_size)
    except (OSError, struct.error, ValueError):
        return None


def description_from_filename(path: Path) -> str:
    stem = path.stem
    stem = re.sub(r"^jimeng-\d{4}-\d{2}-\d{2}-\d+-", "", stem, flags=re.I)
    stem = re.sub(r"[.．。\s]+$", "", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem or "未命名镜头"


def extract_shot_language(description: str) -> dict[str, str | None]:
    shot_match = re.search(
        r"(大远景|中近景|远景|全景|中景|近景|特写)", description
    )
    angle_match = re.search(
        r"(正面镜头|侧面镜头|背面镜头|平视|俯视|仰视|侧视)", description
    )
    move_match = re.search(
        r"(静止镜头|镜头上移|镜头下移|推进|推镜|拉镜|摇镜|移镜|跟拍|上移|下移)",
        description,
    )
    return {
        "shotSize": shot_match.group(1) if shot_match else None,
        "cameraAngle": angle_match.group(1) if angle_match else None,
        "cameraMove": move_match.group(1) if move_match else None,
        "shotType": None,
    }


def _load_profiles(root: Path) -> dict[str, Any]:
    path = root / PROFILE_RELATIVE_PATH
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_fixture_index(
    root: Path | None = None, dataset_dir: Path | None = None
) -> dict[str, Any]:
    base = (root or repository_root()).resolve()
    dataset = dataset_dir or (base / DATA_RELATIVE_PATH / DATASET_NAME)
    if not dataset.is_dir():
        raise FileNotFoundError(f"找不到演示素材目录: {dataset}")
    profiles = _load_profiles(base)

    scenes: list[dict[str, Any]] = []
    scene_directories = sorted(
        (
            path
            for path in dataset.iterdir()
            if path.is_dir() and re.fullmatch(r"场景\d+", path.name)
        ),
        key=lambda path: int(path.name[2:]),
    )

    for scene_dir in scene_directories:
        scene_number = int(scene_dir.name[2:])
        profile = profiles.get("scenes", {}).get(str(scene_number), {})
        subshots: list[dict[str, Any]] = []
        scene_cursor = 0.0
        subshot_directories = sorted(
            (
                path
                for path in scene_dir.iterdir()
                if path.is_dir() and re.fullmatch(r"s\d+", path.name)
            ),
            key=lambda path: int(path.name[1:]),
        )

        for subshot_dir in subshot_directories:
            image_paths = sorted(
                (
                    path
                    for path in subshot_dir.iterdir()
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
                ),
                key=lambda path: _natural_key(path.name),
            )
            video_paths = sorted(
                (
                    path
                    for path in subshot_dir.iterdir()
                    if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES
                ),
                key=lambda path: _natural_key(path.name),
            )
            images = []
            for image_path in image_paths:
                width, height = _image_metadata(image_path)
                images.append(
                    {
                        "path": _relative(image_path, base),
                        "description": description_from_filename(image_path),
                        "width": width,
                        "height": height,
                        "mimeType": f"image/{image_path.suffix.lower().lstrip('.').replace('jpg', 'jpeg')}",
                    }
                )
            videos = []
            for video_path in video_paths:
                videos.append(
                    {
                        "path": _relative(video_path, base),
                        "duration": read_video_duration(video_path),
                        "mimeType": "video/mp4",
                    }
                )

            description = (
                images[0]["description"]
                if images
                else description_from_filename(video_paths[0])
                if video_paths
                else f"{scene_dir.name}/{subshot_dir.name} 画面"
            )
            explicit_duration = re.search(r"(\d+(?:\.\d+)?)\s*s\b", description, re.I)
            duration = next(
                (
                    video["duration"]
                    for video in videos
                    if isinstance(video["duration"], (int, float))
                    and video["duration"] > 0
                ),
                float(explicit_duration.group(1))
                if explicit_duration
                else DEFAULT_SHOT_DURATION,
            )
            duration = round(float(duration), 3)
            start = round(scene_cursor, 3)
            end = round(start + duration, 3)
            scene_cursor = end
            shot_language = extract_shot_language(description)
            subshots.append(
                {
                    "key": subshot_dir.name,
                    "number": int(subshot_dir.name[1:]),
                    "path": _relative(subshot_dir, base),
                    "start": start,
                    "end": end,
                    "duration": duration,
                    "description": description,
                    **shot_language,
                    "dialogueType": "none",
                    "dialogue": "",
                    "images": images,
                    "videos": videos,
                }
            )

        first_description = (
            subshots[0]["description"] if subshots else f"第 {scene_number} 场"
        )
        scenes.append(
            {
                "number": scene_number,
                "key": scene_dir.name,
                "path": _relative(scene_dir, base),
                "title": profile.get("title") or f"第 {scene_number} 场",
                "location": profile.get("location") or "未明确地点",
                "time": profile.get("time") or "未明确时间",
                "characters": profile.get("characters") or ["我"],
                "conflict": profile.get("conflict") or f"第 {scene_number} 场的冲突正在展开。",
                "summary": profile.get("summary") or first_description,
                "body": profile.get("body") or first_description,
                "subshots": subshots,
            }
        )

    characters: list[dict[str, Any]] = []
    portrait_root = dataset / "形象图"
    character_profiles = profiles.get("characters", {})
    for order, (name, profile) in enumerate(character_profiles.items()):
        portrait_dir = portrait_root / name
        portraits = []
        if portrait_dir.is_dir():
            for portrait_path in sorted(
                portrait_dir.glob("*.jpg"), key=lambda path: _natural_key(path.name)
            ):
                width, height = _image_metadata(portrait_path)
                portraits.append(
                    {
                        "path": _relative(portrait_path, base),
                        "width": width,
                        "height": height,
                        "description": f"{name}定妆候选 {portrait_path.stem}",
                    }
                )
        characters.append(
            {
                "name": name,
                "aliases": profile.get("aliases", []),
                "description": profile.get("description", f"{name}的角色设定。"),
                "appearanceOrder": order,
                "portraits": portraits,
            }
        )

    raw_text = dataset / "流浪地球-第一章-逃逸时代.txt"
    raw_part_text = dataset / "流浪地球-第一章-逃逸时代-part.txt"
    storyboard_markdown = dataset / "流浪地球第一章-逃逸时代.md"
    acceptance = dict(profiles.get("acceptanceScene", {}))
    if acceptance:
        acceptance["reuseExistingAssets"] = True

    return {
        "schemaVersion": 1,
        "dataset": DATASET_NAME,
        "datasetPath": _relative(dataset, base),
        "rawTextPath": _relative(raw_text, base) if raw_text.is_file() else None,
        "rawPartTextPath": _relative(raw_part_text, base)
        if raw_part_text.is_file()
        else None,
        "storyboardMarkdownPath": _relative(storyboard_markdown, base)
        if storyboard_markdown.is_file()
        else None,
        "project": profiles.get(
            "project",
            {"name": "流浪地球·逃逸时代", "stylePreset": "写实", "aspectRatio": "9:16"},
        ),
        "scenes": scenes,
        "characters": characters,
        "acceptanceScene": acceptance,
    }


def write_fixture_index(
    root: Path | None = None, dataset_dir: Path | None = None
) -> tuple[Path, dict[str, Any]]:
    base = root or repository_root()
    index = build_fixture_index(base, dataset_dir)
    output = base / INDEX_RELATIVE_PATH
    output.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    if not output.is_file() or output.read_text(encoding="utf-8") != serialized:
        output.write_text(serialized, encoding="utf-8")
    return output, index


def load_fixture_index(root: Path | None = None) -> dict[str, Any]:
    base = root or repository_root()
    path = base / INDEX_RELATIVE_PATH
    if not path.is_file():
        _output, index = write_fixture_index(base)
        return index
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_repo_path(relative_or_absolute: str, root: Path | None = None) -> Path:
    path = Path(relative_or_absolute)
    if path.is_absolute():
        return path
    return (root or repository_root()) / path


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 Mock 夹具索引")
    parser.add_argument("--root", type=Path, default=None, help="仓库根目录")
    args = parser.parse_args()
    output, index = write_fixture_index(args.root)
    subshot_count = sum(len(scene["subshots"]) for scene in index["scenes"])
    print(
        f"已生成 {output}: {len(index['scenes'])} 场, "
        f"{subshot_count} 个原始子分镜, {len(index['characters'])} 个角色"
    )


if __name__ == "__main__":
    main()
