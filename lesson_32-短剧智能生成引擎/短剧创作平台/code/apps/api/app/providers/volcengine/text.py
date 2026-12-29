"""火山引擎文本 Provider：把结构化输出归一为与 Mock 完全同构的 TextResult。"""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import Settings
from app.domain.errors import DomainError
from app.domain.timeline import normalize_generated_timeline
from app.models.enums import ErrorCode
from app.providers.base import TextResult, TextTask
from app.providers.volcengine.client import VolcengineClient, response_digest
from app.providers.volcengine.prompts import (
    build_text_messages,
    temperature_for_task,
)


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value).strip()


def _float(value: Any, default: float) -> float:
    try:
        parsed = float(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


_PORTRAIT_REQUIREMENTS = ("纯色背景", "无阴影", "光线均匀", "全身正面", "构图一致")


def _portrait_description(description: str, name: str) -> str:
    text = description.strip() or f"{name}的角色形象"
    missing = [item for item in _PORTRAIT_REQUIREMENTS if item not in text]
    if missing:
        text = "，".join([text, *missing])
    if len(text) > 1000:
        text = text[:999].rstrip("，,。") + "。"
    return text


def _extract_json(content: str) -> Any:
    stripped = content.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        starts = [index for index in (stripped.find("{"), stripped.find("[")) if index >= 0]
        if not starts:
            raise
        start = min(starts)
        closing = "}" if stripped[start] == "{" else "]"
        end = stripped.rfind(closing)
        if end <= start:
            raise
        return json.loads(stripped[start : end + 1])


def _response_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎文本响应缺少 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            _text(item.get("text"))
            for item in content
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
        ]
        return "\n".join(part for part in parts if part)
    raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎文本响应缺少正文")


def _normalize_scenes(
    parsed: Any,
    payload: dict[str, Any],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    raw_items = parsed.get("scenes") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_items, list):
        raw_items = []
    fallback = _text(
        payload.get("input")
        or payload.get("text")
        or payload.get("originalText")
        or payload.get("original_text")
    )
    normalized: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        index = len(normalized)
        body = (
            _text(raw.get("body") or raw.get("content"))
            or fallback
            or f"第{index + 1}场"
        )
        normalized.append(
            {
                "number": max(1, _int(raw.get("number"), index + 1)),
                "sortOrder": _int(raw.get("sortOrder"), index),
                "title": _text(raw.get("title")) or f"第{index + 1}场",
                "location": _text(raw.get("location")) or "未明确地点",
                "time": _text(raw.get("time")) or "未明确时间",
                "characters": _string_list(raw.get("characters")) or ["叙述者"],
                "conflict": _text(raw.get("conflict")) or "人物目标与阻碍形成冲突",
                "summary": _text(raw.get("summary")) or body[:120],
                "body": body,
                "confirmed": False,
            }
        )
    if not normalized:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "模型未返回有效场次",
        )

    regenerating = bool(
        payload.get("regenerateSceneId") or params.get("sceneNumber")
    )
    if regenerating:
        scene = normalized[0]
        scene_number = max(
            1,
            _int(
                params.get("sceneNumber")
                or payload.get("sceneNumber")
                or scene["number"],
                1,
            ),
        )
        scene["number"] = scene_number
        scene["sortOrder"] = scene_number - 1
        normalized = [scene]
    else:
        for index, item in enumerate(normalized):
            item["number"] = index + 1
            item["sortOrder"] = index
        expected_count = _int(params.get("sceneCount"), 0)
        if expected_count > 0 and len(normalized) != expected_count:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "模型返回的场次数量不符合 sceneCount",
                details={
                    "expected": expected_count,
                    "actual": len(normalized),
                },
            )
    return normalized


def _normalize_characters(
    parsed: Any,
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    raw_items = parsed.get("characters") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_items, list):
        return []
    existing_items = [
        item
        for item in (payload.get("existingCharacters") or [])
        if isinstance(item, dict) and item.get("id") and item.get("name")
    ]
    by_id = {str(item["id"]): item for item in existing_items}
    by_token: dict[str, dict[str, Any]] = {}
    for item in existing_items:
        tokens = {str(item.get("name") or "")} | {
            str(alias) for alias in item.get("aliases", [])
        }
        for token in tokens:
            if token:
                by_token[token] = item

    result: list[dict[str, Any]] = []
    result_by_key: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            continue
        raw_name = _text(raw.get("name"))
        raw_aliases = _string_list(raw.get("aliases"))
        raw_id = _text(raw.get("characterId"))
        existing = by_id.get(raw_id) if raw_id else None
        if existing is None and raw_name:
            matches = {
                str(item["id"]): item
                for item in existing_items
                if raw_name == item.get("name")
                or raw_name in (item.get("aliases") or [])
                or bool(set(raw_aliases) & set(item.get("aliases") or []))
            }
            if len(matches) == 1:
                existing = next(iter(matches.values()))

        name = str(existing["name"]) if existing else raw_name
        if not name:
            continue
        aliases: list[str] = []
        if existing:
            aliases.extend(
                str(alias)
                for alias in existing.get("aliases", [])
                if str(alias).strip()
            )
        aliases.extend(alias for alias in raw_aliases if alias != name)
        if existing and raw_name and raw_name != name:
            aliases.append(raw_name)
        aliases = list(dict.fromkeys(alias for alias in aliases if alias and alias != name))
        scene_numbers = sorted(
            {
                _int(item, 0)
                for item in raw.get("sceneNumbers", [])
                if _int(item, 0) > 0
            }
        )
        description = (
            _text(raw.get("description"))
            or (_text(existing.get("description")) if existing else "")
            or f"{name}的角色形象，纯色背景，无阴影，光线均匀，全身正面，构图一致。"
        )
        description = _portrait_description(description, name)
        character_data = {
            "characterId": str(existing["id"]) if existing else None,
            "name": name,
            "aliases": aliases,
            "description": description,
            "appearanceOrder": _int(raw.get("appearanceOrder"), index),
            "sceneNumbers": scene_numbers,
        }
        dedupe_key = (
            f"id:{character_data['characterId']}"
            if character_data["characterId"]
            else f"name:{name}"
        )
        duplicate = result_by_key.get(dedupe_key)
        if duplicate is not None:
            duplicate["aliases"] = list(
                dict.fromkeys([*duplicate["aliases"], *aliases])
            )
            duplicate["sceneNumbers"] = sorted(
                set([*duplicate["sceneNumbers"], *scene_numbers])
            )
            if len(description) > len(duplicate["description"]):
                duplicate["description"] = description
            continue
        result_by_key[dedupe_key] = character_data
        result.append(character_data)

    result.sort(
        key=lambda item: (
            item["sceneNumbers"][0] if item["sceneNumbers"] else 10**6,
            item["appearanceOrder"],
            item["name"],
        )
    )
    for index, item in enumerate(result):
        item["appearanceOrder"] = index
    return result


def _normalize_scripts(
    parsed: Any,
    payload: dict[str, Any],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    raw_items = parsed.get("scripts") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_items, list):
        raw_items = []
    scene = payload.get("scene") if isinstance(payload.get("scene"), dict) else {}
    project = (
        payload.get("projectContext")
        if isinstance(payload.get("projectContext"), dict)
        else {}
    )
    available_ids = {
        str(item.get("id"))
        for item in (payload.get("availableCharacters") or [])
        if isinstance(item, dict) and item.get("id")
    }
    target_duration = _float(
        params.get("targetDuration")
        or payload.get("targetDuration")
        or scene.get("targetDuration"),
        9.0,
    )
    if target_duration < 4 or target_duration > 30:
        target_duration = 9.0
    default_style = _text(project.get("stylePreset")) or "写实电影感"
    result = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        content = _text(raw.get("content") or scene.get("summary") or scene.get("body"))
        if not content:
            continue
        raw_ids = [
            str(item)
            for item in raw.get("characterIds", [])
            if str(item) in available_ids
        ]
        duration = _float(raw.get("targetDuration"), target_duration)
        duration = min(30.0, max(4.0, duration))
        result.append(
            {
                "number": len(result) + 1,
                "sortOrder": len(result),
                "content": content,
                "style": _text(raw.get("style")) or default_style,
                "lighting": _text(raw.get("lighting")) or "自然层次光",
                "colorTone": _text(raw.get("colorTone")) or "冷暖对比",
                "soundEffect": _text(raw.get("soundEffect")) or "环境声与动作声",
                "negativePrompt": _text(raw.get("negativePrompt"))
                or "人物漂移、画面变形、文字水印、低清晰度",
                "targetDuration": round(duration, 3),
                "totalDuration": 0.0,
                "characterIds": list(dict.fromkeys(raw_ids)),
            }
        )
    if not result:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "模型未返回有效分镜脚本",
        )
    return result


_DIALOGUE_ALIASES = {
    "无": "none",
    "none": "none",
    "台词": "dialogue",
    "dialogue": "dialogue",
    "对白": "dialogue",
    "旁白": "narration",
    "narration": "narration",
}
_SHOT_SIZE_ALIASES = {
    "远景": "远景",
    "大远景": "远景",
    "全景": "全景",
    "中景": "中景",
    "中近景": "近景",
    "近景": "近景",
    "特写": "特写",
}
_CAMERA_ANGLE_ALIASES = {
    "平视": "平视",
    "正面": "平视",
    "正面镜头": "平视",
    "俯视": "俯视",
    "仰视": "仰视",
    "斜侧": "斜侧",
    "侧视": "斜侧",
    "侧面": "斜侧",
    "侧面镜头": "斜侧",
    "过肩": "过肩",
}
_CAMERA_MOVE_ALIASES = {
    "固定": "固定",
    "静止": "固定",
    "静止镜头": "固定",
    "固定镜头": "固定",
    "推": "推",
    "推进": "推",
    "推镜头": "推",
    "拉": "拉",
    "拉远": "拉",
    "拉镜头": "拉",
    "摇": "摇",
    "摇镜头": "摇",
    "移": "移",
    "平移": "移",
    "移镜头": "移",
    "跟": "跟",
    "跟拍": "跟",
    "跟镜头": "跟",
    "升降": "升降",
    "上移": "升降",
    "下移": "升降",
    "镜头上移": "升降",
    "镜头下移": "升降",
    "手持": "手持",
}
_SHOT_TYPE_ALIASES = {
    "单人": "单人",
    "双人": "双人",
    "群像": "群像",
    "空镜": "空镜",
    "主观": "主观",
}


def _normalized_enum(
    value: Any,
    aliases: dict[str, str],
    *,
    field: str,
    default: str | None = None,
) -> str:
    raw = _text(value)
    if not raw and default is not None:
        return default
    normalized = aliases.get(raw)
    if normalized is None:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            f"模型返回的 {field} 取值无效",
            details={"field": field, "value": raw},
        )
    return normalized


def _normalize_subshots(
    parsed: Any, payload: dict[str, Any], params: dict[str, Any]
) -> list[dict[str, Any]]:
    raw_items = parsed.get("subshots") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_items, list):
        raw_items = []
    valid_raw = [item for item in raw_items if isinstance(item, dict)]
    if not 3 <= len(valid_raw) <= 6:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "模型返回的子分镜数量不符合 3 到 6 段要求",
            details={"count": len(valid_raw)},
        )
    script = payload.get("script") if isinstance(payload.get("script"), dict) else {}
    project = (
        payload.get("projectContext")
        if isinstance(payload.get("projectContext"), dict)
        else {}
    )
    available_ids = {
        str(item.get("id"))
        for item in (payload.get("availableCharacters") or [])
        if isinstance(item, dict) and item.get("id")
    }
    target = _float(
        params.get("targetDuration")
        or payload.get("targetDuration")
        or script.get("targetDuration"),
        9.0,
    )
    timelines = normalize_generated_timeline(valid_raw, target_duration=target)
    result: list[dict[str, Any]] = []
    for index, (raw, timing) in enumerate(zip(valid_raw, timelines)):
        description = _text(raw.get("description"))
        if not description:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "模型返回的子分镜缺少画面描述",
                details={"index": index},
            )
        dialogue_type = _normalized_enum(
            raw.get("dialogueType"),
            _DIALOGUE_ALIASES,
            field="dialogueType",
            default="none",
        )
        dialogue = _text(raw.get("dialogue"))
        if dialogue_type == "none" and dialogue:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "dialogueType 为 none 时 dialogue 必须为空",
                details={"index": index},
            )
        if dialogue_type != "none" and not dialogue:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "存在台词或旁白时 dialogue 不能为空",
                details={"index": index},
            )
        raw_character_ids = raw.get("characterIds")
        if raw_character_ids is None:
            character_ids: list[str] | None = None
        elif isinstance(raw_character_ids, list):
            character_ids = list(
                dict.fromkeys(
                    str(item)
                    for item in raw_character_ids
                    if str(item) in available_ids
                )
            )
        else:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "characterIds 必须是数组或 null",
                details={"index": index},
            )

        shot_size = _normalized_enum(
            raw.get("shotSize"),
            _SHOT_SIZE_ALIASES,
            field="shotSize",
            default="中景",
        )
        camera_angle = _normalized_enum(
            raw.get("cameraAngle"),
            _CAMERA_ANGLE_ALIASES,
            field="cameraAngle",
            default="平视",
        )
        camera_move = _normalized_enum(
            raw.get("cameraMove"),
            _CAMERA_MOVE_ALIASES,
            field="cameraMove",
            default="固定",
        )
        inferred_shot_type = (
            "空镜"
            if character_ids == []
            else "双人"
            if character_ids and len(character_ids) == 2
            else "群像"
            if character_ids and len(character_ids) > 2
            else "单人"
        )
        shot_type = _normalized_enum(
            raw.get("shotType"),
            _SHOT_TYPE_ALIASES,
            field="shotType",
            default=inferred_shot_type,
        )
        style = _text(project.get("stylePreset")) or "写实电影感"
        image_prompt = _text(raw.get("imagePrompt")) or (
            f"{description}，{shot_size}，{camera_angle}，{style}，"
            "高细节，竖幅构图，无文字水印"
        )
        result.append(
            {
                "number": index + 1,
                "sortOrder": index,
                "start": timing["start"],
                "end": timing["end"],
                "duration": timing["duration"],
                "description": description,
                "dialogueType": dialogue_type,
                "dialogue": dialogue,
                "characterIds": character_ids,
                "shotSize": shot_size,
                "cameraAngle": camera_angle,
                "cameraMove": camera_move,
                "shotType": shot_type,
                "imagePrompt": image_prompt,
            }
        )
    return result


def _normalize_items(
    task: TextTask,
    parsed: Any,
    payload: dict[str, Any],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    if task == TextTask.scene_split:
        return _normalize_scenes(parsed, payload, params)
    if task == TextTask.character_sync:
        return _normalize_characters(parsed, payload)
    if task == TextTask.script_generate:
        return _normalize_scripts(parsed, payload, params)
    if task == TextTask.subshot_split:
        return _normalize_subshots(parsed, payload, params)
    if task == TextTask.prompt_write:
        if isinstance(parsed, dict) and parsed.get("prompt"):
            prompt = _text(parsed.get("prompt"))
            return [
                {
                    "prompt": prompt,
                    "imagePrompt": _text(parsed.get("imagePrompt")) or prompt,
                    "negativePrompt": _text(parsed.get("negativePrompt")),
                }
            ]
    if task == TextTask.script_rewrite:
        if isinstance(parsed, dict) and parsed.get("content"):
            return [{"content": _text(parsed.get("content"))}]
    raise DomainError(
        ErrorCode.PROVIDER_ERROR,
        f"火山引擎文本输出不符合 {task.value} 的结构要求",
    )


class VolcengineTextProvider:
    provider_name = "volcengine"

    def __init__(self, settings: Settings, *, client: VolcengineClient | None = None) -> None:
        self.settings = settings
        self.client = client or VolcengineClient(settings)

    def _prompt(self, task: TextTask, payload: dict[str, Any], params: dict[str, Any]) -> list[dict[str, str]]:
        return build_text_messages(task, payload, params)

    async def run(
        self,
        task: TextTask,
        payload: dict[str, Any],
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> TextResult:
        model = (self.settings.volc_text_model or "").strip()
        body: dict[str, Any] = {
            "model": model,
            "messages": self._prompt(task, payload, params),
            "temperature": float(
                params.get("temperature", temperature_for_task(task))
            ),
            "max_tokens": int(
                params.get("maxTokens")
                or params.get("max_tokens")
                or self.settings.volc_text_max_tokens
            ),
            "stream": False,
            "response_format": params.get("responseFormat") or {"type": "json_object"},
        }
        response = await self.client.request_json("POST", "/chat/completions", body)
        content = _response_text(response)
        try:
            parsed = _extract_json(content)
        except (json.JSONDecodeError, TypeError) as exc:
            raise DomainError(
                ErrorCode.PROVIDER_ERROR,
                "火山引擎文本返回不是有效 JSON",
            ) from exc
        items = _normalize_items(task, parsed, payload, params)
        points = max(
            0,
            _int(
                params.get("points")
                or params.get("estimatedPoints")
                or payload.get("estimatedPoints"),
                1,
            ),
        )
        warnings = payload.get("warnings")
        warning_list = (
            [str(item) for item in warnings] if isinstance(warnings, list) else []
        )
        usage = response.get("usage") if isinstance(response.get("usage"), dict) else {}
        return TextResult(
            task=task,
            items=items,
            points=points,
            estimated_points=points,
            actual_points=points,
            warnings=warning_list,
            provider="volcengine",
            provider_response_digest=response_digest(response, json.dumps(parsed, ensure_ascii=False)),
            raw_response_summary={
                "model": model,
                "task": task.value,
                "itemCount": len(items),
                "requestId": response.get("id") or response.get("request_id"),
                "usage": usage,
            },
        )
