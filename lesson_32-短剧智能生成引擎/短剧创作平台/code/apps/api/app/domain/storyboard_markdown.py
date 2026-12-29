"""解析用户提供的分镜 Markdown，保留场景、分镜脚本与镜头三级结构。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

STYLE_PROMPT = "赛博朋克风格，画面高清无损，写实"
DEFAULT_SHOT_DURATION = 3.0

_SCENE_HEADER = re.compile(r"(?m)^#\s*场景\s*(\d+)\s*$")
_DETAIL_HEADER = re.compile(r"(?m)^##\s*分镜\s*(\d+)\s*$")
_MAIN_HEADER = re.compile(
    r"(?m)^\*\*\s*分镜\s*(\d+)\s*[：:]\s*(.*?)\s*\*\*\s*$"
)
_SUMMARY_HEADER = re.compile(r"^\*\*场次\s*(\d+)\s*[：:]\s*(.*?)\*\*\s*$")
_LABEL_LINE = re.compile(
    r"^\s*-\s*\*\*(?P<label>[^*]+?)\*\*\s*[：:]\s*(?P<value>.*)$"
)
_SHOT_LINE = re.compile(r"^镜头\s*(\d+)\s*[：:]\s*(.+?)\s*$")
_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*s\b", re.IGNORECASE)
_FENCE = re.compile(r"```(?:json)?\s*\n?(.*?)```", re.DOTALL)

_SHOT_SIZES = ("大远景", "中近景", "远景", "全景", "中景", "近景", "特写")
_CAMERA_ANGLES = ("正面镜头", "侧面镜头", "背面镜头", "俯视", "仰视", "平视", "侧视", "过肩")
_GENERIC_CHARACTER_NAMES = {"其他", "其他人", "众", "众人", "乘客", "乘客群体"}


def _parse_labeled_fields(block: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("```"):
            continue
        label_match = _LABEL_LINE.match(raw_line)
        if label_match:
            current = label_match.group("label").strip()
            value = label_match.group("value").strip()
            fields[current] = [value] if value else []
            continue
        if current and line.startswith("- "):
            value = line[2:].strip()
            if value:
                fields[current].append(value)
    return fields


def _first_value(fields: dict[str, list[str]], *labels: str) -> str:
    for label in labels:
        values = fields.get(label)
        if values:
            return " ".join(value for value in values if value).strip()
    return ""


def _split_names(raw: str) -> list[str]:
    names: list[str] = []
    for part in re.split(r"[、,，/]", raw):
        name = part.strip().strip("。")
        if name and name not in names:
            names.append(name)
    return names


def _parse_scene_summaries(text: str) -> dict[int, dict[str, Any]]:
    summaries: dict[int, dict[str, Any]] = {}
    for fenced in _FENCE.findall(text):
        try:
            payload = json.loads(fenced)
        except json.JSONDecodeError:
            continue
        data = payload.get("data") if isinstance(payload, dict) else None
        raw_scripts = data.get("scripts") if isinstance(data, dict) else None
        if not isinstance(raw_scripts, list):
            continue
        for raw_script in raw_scripts:
            if not isinstance(raw_script, str):
                continue
            lines = raw_script.strip().splitlines()
            if not lines:
                continue
            header = _SUMMARY_HEADER.match(lines[0].strip())
            if not header:
                continue
            number = int(header.group(1))
            fields = _parse_labeled_fields("\n".join(lines[1:]))
            summaries[number] = {
                "number": number,
                "title": header.group(2).strip(),
                "description": _first_value(fields, "场景描述"),
                "characters": _split_names(_first_value(fields, "角色出场")),
                "conflict": _first_value(fields, "核心冲突"),
                "process": _first_value(fields, "过程详述"),
                "mood": _first_value(fields, "情感基调"),
            }
        if summaries:
            break
    return summaries


def _normalize_shot_size(value: str | None) -> str | None:
    if not value:
        return None
    for size in _SHOT_SIZES:
        if size in value:
            return "远景" if size == "大远景" else size
    return None


def _normalize_camera_angle(value: str | None) -> str | None:
    if not value:
        return None
    for angle in _CAMERA_ANGLES:
        if angle not in value:
            continue
        if angle in {"俯视", "仰视", "平视"}:
            return angle
        if angle == "过肩":
            return angle
        return "平视" if angle == "正面镜头" else "斜侧"
    return None


def _normalize_camera_move(value: str | None) -> str | None:
    if not value:
        return None
    if any(token in value for token in ("静止", "固定")):
        return "固定"
    if any(token in value for token in ("上移", "下移", "升降")):
        return "升降"
    if "升降" in value:
        return "升降"
    if "推" in value:
        return "推"
    if "拉" in value:
        return "拉"
    if "摇" in value:
        return "摇"
    if "移" in value:
        return "移"
    if "跟" in value:
        return "跟"
    if "手持" in value:
        return "手持"
    return None


def _extract_technical_tokens(text: str) -> tuple[str | None, str | None, str | None]:
    shot_size = next((size for size in _SHOT_SIZES if size in text), None)
    angle = next((item for item in _CAMERA_ANGLES if item in text), None)
    move_match = re.search(
        r"(静止镜头|固定镜头|推镜头|拉镜头|摇镜头|移镜头|平移镜头|镜头上移|镜头下移|"
        r"上移|下移|跟镜头|手持|升降)",
        text,
    )
    return (
        _normalize_shot_size(shot_size),
        _normalize_camera_angle(angle),
        _normalize_camera_move(move_match.group(1) if move_match else None),
    )


def _is_technical_token(token: str) -> bool:
    if "镜头切换" in token:
        return True
    if _DURATION.fullmatch(token):
        return True
    if any(token == size for size in _SHOT_SIZES):
        return True
    if any(token == angle for angle in _CAMERA_ANGLES):
        return True
    return bool(
        re.fullmatch(
            r"(?:静止|固定|推|拉|摇|移|平移|跟|手持|升降|"
            r"镜头上移|镜头下移|镜头平移|上移|下移)(?:镜头)?",
            token,
        )
    )


def _parse_shot_line(
    raw_line: str,
    *,
    final_prompt: str,
    visual_summary: str,
) -> dict[str, Any]:
    cleaned = raw_line.strip().rstrip("；;")
    match = _DURATION.search(cleaned)
    duration = (
        float(match.group(1)) if match else DEFAULT_SHOT_DURATION
    )
    shot_size, camera_angle, camera_move = _extract_technical_tokens(cleaned)
    tokens = [token.strip() for token in re.split(r"[，,]", cleaned) if token.strip()]
    duration_index = next(
        (index for index, token in enumerate(tokens) if _DURATION.fullmatch(token)),
        None,
    )
    narrative_tokens = (
        tokens[duration_index + 1 :] if duration_index is not None else tokens
    )
    description = "，".join(
        token
        for token in narrative_tokens
        if token and not _is_technical_token(token)
    ).strip("，；; ")
    if not description:
        description = cleaned

    prompt_parts = [description]
    if final_prompt:
        prompt_parts.append(final_prompt)
    elif visual_summary:
        prompt_parts.extend([visual_summary, STYLE_PROMPT])
    else:
        prompt_parts.append(STYLE_PROMPT)

    return {
        "description": description,
        "duration": duration,
        "shot_size": shot_size,
        "camera_angle": camera_angle,
        "camera_move": camera_move,
        "shot_type": None,
        "image_prompt": "，".join(part for part in prompt_parts if part),
    }


def _parse_detail_shots(
    detail: str,
    *,
    visual_summary: str,
) -> list[dict[str, Any]]:
    blocks = _FENCE.findall(detail)
    shot_lines: list[str] = []
    for block in blocks:
        found: dict[int, str] = {}
        for raw_line in block.splitlines():
            match = _SHOT_LINE.match(raw_line.strip())
            if match:
                found.setdefault(int(match.group(1)), match.group(2).strip())
        if found:
            shot_lines = [found[key] for key in sorted(found)]
            break

    final_prompt = ""
    for block in reversed(blocks):
        stripped = block.strip()
        if not stripped:
            continue
        if any(_SHOT_LINE.match(line.strip()) for line in stripped.splitlines()):
            continue
        if "- **画面描述**" in stripped or "- **旁白内容**" in stripped:
            continue
        final_prompt = re.sub(r"\s+", " ", stripped).strip()
        break

    shots: list[dict[str, Any]] = []
    for line in shot_lines:
        shots.append(
            _parse_shot_line(
                line,
                final_prompt=final_prompt,
                visual_summary=visual_summary,
            )
        )
    return shots


def _fallback_shot(
    *,
    visuals: list[str],
    narration: str,
) -> dict[str, Any]:
    visual_summary = " ".join(visuals).strip()
    shot_size, camera_angle, camera_move = _extract_technical_tokens(visual_summary)
    description = visual_summary or "待补充画面描述"
    return {
        "description": description,
        "duration": DEFAULT_SHOT_DURATION,
        "shot_size": shot_size,
        "camera_angle": camera_angle,
        "camera_move": camera_move,
        "shot_type": None,
        "image_prompt": "，".join(
            part for part in (description, STYLE_PROMPT) if part
        ),
        "dialogue": narration,
    }


def _script_content(
    *,
    number: int,
    title: str,
    original: str,
    visuals: list[str],
    narration: str,
) -> str:
    lines = [f"分镜{number}：{title}"]
    if original:
        lines.append(f"原文：{original}")
    if visuals:
        lines.append(f"画面：{' '.join(visuals)}")
    if narration:
        lines.append(f"旁白：{narration}")
    return "\n".join(lines)


def parse_storyboard_markdown(path: Path) -> list[dict[str, Any]]:
    """读取分镜 Markdown，返回可直接写入 Scene/Script/Subshot 的结构。"""

    text = path.read_text(encoding="utf-8")
    summaries = _parse_scene_summaries(text)
    scene_matches = list(_SCENE_HEADER.finditer(text))
    scenes: list[dict[str, Any]] = []

    for index, scene_match in enumerate(scene_matches):
        number = int(scene_match.group(1))
        end = (
            scene_matches[index + 1].start()
            if index + 1 < len(scene_matches)
            else len(text)
        )
        section = text[scene_match.end() : end]
        detail_matches = list(_DETAIL_HEADER.finditer(section))
        intro = section[: detail_matches[0].start()] if detail_matches else section
        details: dict[int, str] = {}
        for detail_index, detail_match in enumerate(detail_matches):
            detail_end = (
                detail_matches[detail_index + 1].start()
                if detail_index + 1 < len(detail_matches)
                else len(section)
            )
            details[int(detail_match.group(1))] = section[
                detail_match.end() : detail_end
            ]

        main_matches = list(_MAIN_HEADER.finditer(intro))
        scripts: list[dict[str, Any]] = []
        discovered_characters: list[str] = []
        for script_index, main_match in enumerate(main_matches):
            script_number = int(main_match.group(1))
            block_end = (
                main_matches[script_index + 1].start()
                if script_index + 1 < len(main_matches)
                else len(intro)
            )
            block = intro[main_match.end() : block_end]
            fields = _parse_labeled_fields(block)
            title = main_match.group(2).strip()
            characters = _split_names(_first_value(fields, "主要人物"))
            for name in characters:
                if name not in discovered_characters:
                    discovered_characters.append(name)
            original = _first_value(fields, "原文段落")
            visuals = fields.get("画面描述", [])
            narration = _first_value(fields, "旁白内容")
            visual_summary = " ".join(visuals).strip()

            shots = _parse_detail_shots(
                details.get(script_number, ""),
                visual_summary=visual_summary,
            )
            if not shots:
                shots = [
                    _fallback_shot(
                        visuals=visuals,
                        narration=narration,
                    )
                ]

            cursor = 0.0
            normalized_shots: list[dict[str, Any]] = []
            for shot_index, shot in enumerate(shots):
                duration = round(max(float(shot.get("duration") or 3.0), 0.1), 3)
                start = round(cursor, 3)
                end_time = round(start + duration, 3)
                cursor = end_time
                dialogue = (
                    str(shot.get("dialogue") or "")
                    if "dialogue" in shot
                    else narration if shot_index == 0 else ""
                )
                normalized_shots.append(
                    {
                        **shot,
                        "number": shot_index + 1,
                        "start": start,
                        "end": end_time,
                        "duration": round(end_time - start, 3),
                        "dialogue_type": "narration" if dialogue else "none",
                        "dialogue": dialogue,
                    }
                )

            total_duration = round(cursor, 3)
            scripts.append(
                {
                    "number": script_number,
                    "title": title,
                    "characters": characters,
                    "original": original,
                    "visuals": visuals,
                    "narration": narration,
                    "content": _script_content(
                        number=script_number,
                        title=title,
                        original=original,
                        visuals=visuals,
                        narration=narration,
                    ),
                    "target_duration": total_duration,
                    "total_duration": total_duration,
                    "shots": normalized_shots,
                }
            )

        summary = summaries.get(number, {})
        summary_characters = list(summary.get("characters") or [])
        characters = (
            summary_characters
            or discovered_characters
            or ["我"]
        )
        scenes.append(
            {
                "number": number,
                "title": summary.get("title")
                or f"场景 {number}",
                "location": None,
                "characters": characters,
                "conflict": summary.get("conflict")
                or f"场景 {number} 的核心冲突",
                "summary": summary.get("description")
                or " ".join(script["title"] for script in scripts),
                "body": summary.get("process")
                or "\n".join(script["content"] for script in scripts),
                "scripts": scripts,
            }
        )

    return scenes
