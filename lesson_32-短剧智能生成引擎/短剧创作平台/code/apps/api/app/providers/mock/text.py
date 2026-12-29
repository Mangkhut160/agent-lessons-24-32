"""确定性文本 Mock：固定语料走夹具，任意输入也有完整三场兜底。"""

import hashlib
import json
import math
import re
from typing import Any

from app.providers.base import TextResult, TextTask
from app.providers.mock.faults import (
    collect_fixture_paths,
    raise_for_fault,
    resolve_fault,
)
from app.providers.fixtures import load_fixture_index, repository_root

SCENE_FIELDS = ("title", "location", "time", "characters", "conflict", "summary", "body")
STOP_NAMES = {
    "他们",
    "她们",
    "我们",
    "你们",
    "众人",
    "人们",
    "有人",
    "老人",
    "男人",
    "女人",
    "孩子",
    "小孩",
    "士兵",
    "乘客",
    "声音",
}
TITLE_PATTERN = re.compile(
    r"([\u4e00-\u9fa5]{2,8}(?:老师|博士|船长|将军|医生|演讲者|执政官))"
)
DIALOGUE_SPEAKER_PATTERN = re.compile(
    r"[“\"][^”\"]{0,160}[”\"]\s*"
    r"([\u4e00-\u9fa5]{2,4})(?:低声|大声|轻声|平静|激动|冷冷)?(?:说|问|喊|回答)"
)
LOCATION_PATTERN = re.compile(
    r"(?:在|来到|进入|走进|停在)([\u4e00-\u9fa5]{2,14}?"
    r"(?:地下城|入口|街道|机舱|房间|广场|通道|海边|城市|基地|办公室))"
)
TIME_PATTERN = re.compile(
    r"(那天|第二天|第三天|后来|此时|此刻|夜幕降临|天快亮时|警报响起后|"
    r"逃逸时代|近日点|远日点|岩浆渗入时|穿越小行星带期间)"
)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def input_text(payload: dict[str, Any]) -> str:
    for key in ("input", "text", "rawText", "originalText", "content", "prompt"):
        value = _as_text(payload.get(key))
        if value:
            return value
    scene = payload.get("scene")
    if isinstance(scene, dict):
        for key in ("body", "summary", "conflict", "title"):
            value = _as_text(scene.get(key))
            if value:
                return value
    return ""


def _character_definitions(index: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item["name"]): item
        for item in index.get("characters", [])
        if isinstance(item, dict) and item.get("name")
    }


def extract_characters(text: str, index: dict[str, Any] | None = None) -> list[str]:
    """按已知称谓、头衔和对话说话人抽取人物，并按首次出现顺序去重。"""

    definitions = _character_definitions(index or {})
    aliases: dict[str, str] = {}
    for name, definition in definitions.items():
        aliases[name] = name
        for alias in definition.get("aliases", []):
            aliases[str(alias)] = name
    # 即使索引暂不可用，也要保留任务要求的五个核心人物称谓。
    for name, values in {
        "我": ["我", "主角"],
        "加代子": ["加代子", "山彬加代子"],
        "小女孩": ["小女孩"],
        "演讲者": ["演讲者"],
        "最高执政官": ["最高执政官", "执政官"],
    }.items():
        for alias in values:
            aliases.setdefault(alias, name)

    positions: dict[str, int] = {}
    searchable = text.replace("我们", "  ")
    for alias, canonical in aliases.items():
        start = 0
        while True:
            position = searchable.find(alias, start)
            if position < 0:
                break
            if canonical not in positions or position < positions[canonical]:
                positions[canonical] = position
            start = position + len(alias)

    for pattern in (TITLE_PATTERN, DIALOGUE_SPEAKER_PATTERN):
        for match in pattern.finditer(text):
            name = match.group(1).strip()
            if name and name not in STOP_NAMES:
                positions.setdefault(name, match.start(1))

    ordered = sorted(positions, key=lambda name: (positions[name], name))
    return ordered or ["叙述者"]


def _balanced_chunks(text: str, count: int) -> list[str]:
    """按字符位置切分，并尽量在标点附近断开，保证短文也能稳定生成多场。"""

    length = len(text)
    count = max(1, min(count, length))
    chunks: list[str] = []
    start = 0
    for index in range(count):
        remaining = count - index
        target = round(length * (index + 1) / count)
        if index == count - 1:
            end = length
        else:
            window_start = max(start + 1, target - 12)
            window_end = min(length, target + 12)
            punctuation = [
                position + 1
                for position in range(window_start, window_end)
                if text[position - 1] in "。！？!?；;\n"
            ]
            end = punctuation[0] if punctuation else target
        if end <= start:
            end = min(length, start + max(1, (length - start) // remaining))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end
    return chunks


def _scene_text_chunks(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n+", text) if part.strip()]
    if len(paragraphs) >= 3:
        scene_count = min(6, len(paragraphs))
        return _balanced_chunks("\n".join(paragraphs), scene_count)

    sentences = [
        part.strip()
        for part in re.split(r"(?<=[。！？!?；;])", text)
        if part.strip()
    ]
    if len(sentences) >= 3:
        return _balanced_chunks("".join(sentences), min(6, len(sentences)))
    if len(text) >= 3:
        return _balanced_chunks(text, 3)

    # 极短输入也不能产生空字段；保留原文并给出三个不同的叙事功能摘要。
    original = text or "故事从这里开始"
    return [
        original,
        f"{original}，人物之间的分歧逐渐显现。",
        f"{original}，冲突在连续镜头中推向新的阶段。",
    ]


def _location_for(text: str) -> str:
    match = LOCATION_PATTERN.search(text)
    return match.group(1).strip() if match else "未明确地点"


def _time_for(text: str) -> str:
    match = TIME_PATTERN.search(text)
    return match.group(1).strip() if match else "未明确时间"


def _generic_scenes(text: str, index: dict[str, Any]) -> list[dict[str, Any]]:
    chunks = _scene_text_chunks(text)
    scenes = []
    for number, body in enumerate(chunks, start=1):
        summary = re.sub(r"\s+", " ", body).strip()
        if len(summary) > 120:
            summary = summary[:117].rstrip("，,；;") + "..."
        title_source = summary[:18].strip("，,。；;：:“”\"' ")
        scenes.append(
            {
                "number": number,
                "sortOrder": number - 1,
                "title": f"第{number}场·{title_source or '故事展开'}",
                "location": _location_for(body),
                "time": _time_for(body),
                "characters": extract_characters(body, index),
                "conflict": f"第{number}场中，人物目标与当前阻碍形成冲突。",
                "summary": summary or f"第{number}场剧情展开。",
                "body": body,
                "confirmed": False,
            }
        )
    return scenes


def _fixture_scenes(
    index: dict[str, Any], scene_number: int | None = None
) -> list[dict[str, Any]]:
    scenes = []
    for scene in index.get("scenes", []):
        if scene_number is not None and scene.get("number") != scene_number:
            continue
        scenes.append(
            {
                "number": scene["number"],
                "sortOrder": scene["number"] - 1,
                "title": scene["title"],
                "location": scene["location"],
                "time": scene["time"],
                "characters": list(scene["characters"]),
                "conflict": scene["conflict"],
                "summary": scene["summary"],
                "body": scene["body"],
                "confirmed": False,
            }
        )
    return scenes


def _canonical_name(name: str, index: dict[str, Any]) -> str:
    for canonical, definition in _character_definitions(index).items():
        if name == canonical or name in definition.get("aliases", []):
            return canonical
    if name in {"主角", "我"}:
        return "我"
    if name in {"山彬加代子"}:
        return "加代子"
    if name == "执政官":
        return "最高执政官"
    return name


def _sync_characters(
    payload: dict[str, Any], index: dict[str, Any]
) -> list[dict[str, Any]]:
    raw_scenes = payload.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        text = input_text(payload)
        raw_scenes = _generic_scenes(text, index) if text else _fixture_scenes(index)

    merged: dict[str, dict[str, Any]] = {}
    existing_characters = [
        item
        for item in (payload.get("existingCharacters") or [])
        if isinstance(item, dict) and item.get("id") and item.get("name")
    ]
    for position, scene in enumerate(raw_scenes):
        if not isinstance(scene, dict):
            continue
        number = int(scene.get("number") or position + 1)
        scene_id = scene.get("id") or scene.get("sceneId")
        raw_names = scene.get("characters") or extract_characters(
            _as_text(scene.get("body") or scene.get("summary")), index
        )
        for raw_name in raw_names:
            if isinstance(raw_name, dict):
                raw_name = raw_name.get("name") or raw_name.get("id")
            name = _canonical_name(_as_text(raw_name), index)
            if not name:
                continue
            existing = next(
                (
                    item
                    for item in existing_characters
                    if name == item.get("name")
                    or name in (item.get("aliases") or [])
                ),
                None,
            )
            if existing is not None:
                name = str(existing["name"])
            item = merged.setdefault(
                name,
                {
                    "characterId": str(existing["id"]) if existing else None,
                    "name": name,
                    "aliases": [],
                    "description": "",
                    "appearanceOrder": len(merged),
                    "sceneNumbers": [],
                    "sceneIds": [],
                },
            )
            if number not in item["sceneNumbers"]:
                item["sceneNumbers"].append(number)
            if scene_id and scene_id not in item["sceneIds"]:
                item["sceneIds"].append(scene_id)

    definitions = _character_definitions(index)
    for name, item in merged.items():
        definition = definitions.get(name, {})
        item["aliases"] = list(definition.get("aliases", []))
        item["description"] = definition.get("description") or (
            f"{name}是剧本中归纳出的角色，共出现在{len(item['sceneNumbers'])}个场次。"
        )
        item["sceneNumbers"].sort()
        item["appearanceOrder"] = min(item["sceneNumbers"] or [1]) - 1
    return sorted(
        merged.values(), key=lambda item: (item["appearanceOrder"], item["name"])
    )


def _script_items(
    payload: dict[str, Any], params: dict[str, Any], index: dict[str, Any]
) -> list[dict[str, Any]]:
    scene = payload.get("scene") if isinstance(payload.get("scene"), dict) else {}
    scene_number = payload.get("sceneNumber") or scene.get("number")
    if scene_number is not None:
        try:
            scene_number = int(scene_number)
        except (TypeError, ValueError):
            scene_number = None
    fixture_scene = next(
        (
            item
            for item in index.get("scenes", [])
            if item.get("number") == scene_number
        ),
        None,
    )
    content = input_text(payload) or _as_text(scene.get("content"))
    if not content and fixture_scene:
        content = fixture_scene.get("body") or fixture_scene.get("summary", "")
    if not content:
        content = "人物进入场景，冲突在对话与动作中逐步升级。"

    try:
        count = max(1, int(params.get("scriptCount") or payload.get("scriptCount") or 1))
    except (TypeError, ValueError):
        count = 1
    try:
        target_duration = float(
            params.get("targetDuration")
            or payload.get("targetDuration")
            or scene.get("targetDuration")
            or 9.0
        )
    except (TypeError, ValueError):
        target_duration = 9.0
    if target_duration <= 0:
        target_duration = 9.0
    if target_duration > 30:
        count = min(6, max(count, math.ceil(target_duration / 15)))
    count = max(1, min(6, count))
    if target_duration > 30:
        per_script_duration = round(target_duration / count, 3)
        durations = [per_script_duration] * count
        difference = round(target_duration - sum(durations), 3)
        durations[-1] = round(durations[-1] + difference, 3)
    else:
        durations = [round(min(30.0, max(4.0, target_duration)), 3)] * count

    character_ids = payload.get("characterIds")
    if not isinstance(character_ids, list):
        character_ids = list(scene.get("characterIds") or [])
    style = params.get("style") or payload.get("style") or "写实、赛博朋克、电影感"
    items = []
    for position in range(count):
        items.append(
            {
                "number": position + 1,
                "sortOrder": position,
                "content": content,
                "style": style,
                "lighting": "低照度、层次分明的环境光",
                "colorTone": "冷蓝色调",
                "soundEffect": "环境声、人物呼吸与远处人群声",
                "negativePrompt": "画面变形、人物漂移、文字水印、低清晰度",
                "targetDuration": durations[position],
                "totalDuration": 0.0,
                "characterIds": character_ids,
            }
        )
    return items


def _normalize_subshot(
    raw: dict[str, Any], position: int, *, default_start: float = 0.0
) -> dict[str, Any]:
    duration = raw.get("duration")
    start = raw.get("start", default_start)
    end = raw.get("end")
    try:
        start = float(start)
        duration = float(duration if duration is not None else 3.0)
        end = float(end if end is not None else start + duration)
    except (TypeError, ValueError):
        start, duration, end = default_start, 3.0, default_start + 3.0
    if end <= start:
        end = start + max(duration, 0.1)
        duration = end - start
    else:
        duration = end - start
    description = _as_text(raw.get("description") or raw.get("imagePrompt")) or "连续镜头中的人物动作与环境细节。"
    image_prompt = _as_text(raw.get("imagePrompt")) or (
        f"{description}，写实电影画面，高细节，统一人物身份与冷蓝色调"
    )
    return {
        "number": int(raw.get("number") or position + 1),
        "sortOrder": int(raw.get("sortOrder") or position),
        "start": round(start, 3),
        "end": round(end, 3),
        "duration": round(duration, 3),
        "description": description,
        "dialogueType": raw.get("dialogueType") or "none",
        "dialogue": _as_text(raw.get("dialogue")),
        "characterIds": raw.get("characterIds"),
        "shotSize": raw.get("shotSize"),
        "cameraAngle": raw.get("cameraAngle"),
        "cameraMove": raw.get("cameraMove"),
        "shotType": raw.get("shotType"),
        "imagePrompt": image_prompt,
    }


def _subshot_items(
    payload: dict[str, Any], params: dict[str, Any], index: dict[str, Any]
) -> list[dict[str, Any]]:
    explicit = payload.get("subshots")
    if isinstance(explicit, list) and explicit:
        return [
            _normalize_subshot(raw, position)
            for position, raw in enumerate(explicit)
            if isinstance(raw, dict)
        ]
    if isinstance(payload.get("subshot"), dict):
        return [_normalize_subshot(payload["subshot"], 0)]

    # 指定原始 sY 时精确读取该镜头；否则按目标时长生成 3~6 个连续子分镜。
    scene_number = payload.get("sceneNumber")
    subshot_key = payload.get("subshotKey")
    if scene_number is not None and subshot_key:
        for scene in index.get("scenes", []):
            if scene.get("number") != scene_number:
                continue
            for raw in scene.get("subshots", []):
                if raw.get("key") == subshot_key:
                    return [_normalize_subshot(raw, 0)]

    script = payload.get("script") if isinstance(payload.get("script"), dict) else {}
    try:
        target = float(
            params.get("targetDuration")
            or payload.get("targetDuration")
            or script.get("targetDuration")
            or 9.0
        )
    except (TypeError, ValueError):
        target = 9.0
    if target <= 0:
        target = 9.0
    try:
        count = int(
            params.get("subshotCount") or payload.get("subshotCount") or 3
        )
    except (TypeError, ValueError):
        count = 3
    count = max(3, min(6, count))

    content = input_text(payload) or _as_text(script.get("content"))
    description_chunks = _balanced_chunks(content, count) if content else []
    shot_sizes = ("全景", "中景", "近景", "特写", "中景", "全景")
    camera_moves = ("静止", "缓慢推进", "侧面跟拍", "轻微上移", "缓慢拉远", "固定")
    items = []
    cursor = 0.0
    for position in range(count):
        start = cursor
        end = target if position == count - 1 else round(target * (position + 1) / count, 3)
        if end <= start:
            end = start + 0.1
        cursor = end
        base = (
            description_chunks[position]
            if position < len(description_chunks)
            else content or "人物在场景中行动，镜头交代空间与情绪"
        )
        description = f"{base}（镜头{position + 1}）"
        items.append(
            {
                "number": position + 1,
                "sortOrder": position,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "description": description,
                "dialogueType": "none",
                "dialogue": "",
                "characterIds": None,
                "shotSize": shot_sizes[position % len(shot_sizes)],
                "cameraAngle": "侧面镜头",
                "cameraMove": camera_moves[position % len(camera_moves)],
                "shotType": None,
                "imagePrompt": f"{description}，写实电影感，高细节，9:16 竖幅构图",
            }
        )
    return items


class MockTextProvider:
    provider_name = "mock"

    def __init__(self, index: dict[str, Any] | None = None) -> None:
        self._index = index

    def index(self) -> dict[str, Any]:
        if self._index is None:
            self._index = load_fixture_index()
        return self._index

    async def run(
        self,
        task: TextTask,
        payload: dict[str, Any],
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> TextResult:
        index = self.index()
        object_id = str(
            payload.get("objectId")
            or payload.get("targetId")
            or payload.get("sceneId")
            or payload.get("scriptId")
            or payload.get("projectId")
            or task.value
        )
        fault = resolve_fault(
            object_id=object_id,
            idempotency_key=idempotency_key,
            mock_fault=payload.get("mockFault"),
            fixture_paths=collect_fixture_paths(payload),
        )
        raise_for_fault(fault)

        if task == TextTask.scene_split:
            text = input_text(payload)
            scene_number = payload.get("sceneNumber")
            use_fixture = payload.get("useFixture") is True
            raw_path = index.get("rawTextPath")
            if text and raw_path and not use_fixture:
                raw_file = repository_root() / raw_path
                try:
                    use_fixture = raw_file.is_file() and text == raw_file.read_text(
                        encoding="utf-8"
                    ).strip()
                except OSError:
                    use_fixture = False
            if use_fixture or scene_number is not None:
                try:
                    number = int(scene_number) if scene_number is not None else None
                except (TypeError, ValueError):
                    number = None
                items = _fixture_scenes(index, number)
                if not items:
                    items = _generic_scenes(text, index)
            else:
                items = _generic_scenes(text, index)
        elif task == TextTask.character_sync:
            items = _sync_characters(payload, index)
        elif task == TextTask.script_generate:
            items = _script_items(payload, params, index)
        elif task == TextTask.subshot_split:
            items = _subshot_items(payload, params, index)
        elif task == TextTask.prompt_write:
            description = input_text(payload) or "人物站在场景中央，镜头缓慢推进"
            prompt = (
                f"{description}，统一角色身份，写实电影感，自然光影，"
                "高细节，竖幅构图，无文字水印"
            )
            items = [
                {
                    "prompt": prompt,
                    "imagePrompt": prompt,
                    "negativePrompt": "人物变形、面部漂移、多余手指、文字、水印",
                }
            ]
        elif task == TextTask.script_rewrite:
            content = input_text(payload) or "人物在冲突中作出选择，情节继续推进。"
            rewritten = f"{content}\n\n镜头节奏进一步收紧，动作与对话围绕当前冲突展开，并为下一镜留下衔接。"
            items = [{"content": rewritten}]
        else:  # pragma: no cover - Enum 已穷举，保留防御性错误。
            raise ValueError(f"不支持的文本任务: {task}")

        canonical = json.dumps(
            {"task": task.value, "items": items},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        requested_points = int(
            params.get("points")
            or params.get("estimatedPoints")
            or payload.get("estimatedPoints")
            or 1
        )
        warnings = payload.get("warnings")
        if not isinstance(warnings, list):
            warnings = []
        return TextResult(
            task=task,
            items=items,
            points=max(0, requested_points),
            estimated_points=max(0, requested_points),
            actual_points=max(0, requested_points),
            warnings=[str(item) for item in warnings],
            provider_response_digest=digest,
            raw_response_summary={
                "model": "mock-text-v1",
                "task": task.value,
                "itemCount": len(items),
                "deterministic": True,
            },
        )
