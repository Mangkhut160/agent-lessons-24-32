from dataclasses import asdict, dataclass
from pydantic import Field
from typing import List, Optional


@dataclass
class RoleDTO:
    role: str
    description: str
    prompt: str

@dataclass
class StoryboardDTO:
    """分镜内容"""
    text: str       # 原文本
    title: str
    roles: List[str]
    content: str
    descriptions: List[str]
    narration: str


class StoryboardScriptDTO:
    """分镜脚本，用于视频生成"""
    shot_size: str      # 景别
    time: str           # 时长
    movement_type: str  # 运镜
    description: str    # 画面内容

