"""把受控存储中的引用转换为火山引擎可接收的 URL 或 data URL。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

INLINE_MEDIA_MAX_BYTES = 20 * 1024 * 1024


def reference_url(reference: dict[str, Any], storage_dir: Path) -> str:
    direct = (
        reference.get("url")
        or reference.get("imageUrl")
        or reference.get("videoUrl")
        or reference.get("audioUrl")
    )
    if isinstance(direct, dict):
        direct = direct.get("url")
    if direct:
        return str(direct).strip()

    storage_key = str(reference.get("storageKey") or "").strip()
    if not storage_key:
        return ""
    root = storage_dir.resolve()
    path = (root / storage_key).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return ""
    if path.stat().st_size > INLINE_MEDIA_MAX_BYTES:
        return ""
    mime = str(reference.get("mimeType") or "application/octet-stream")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"
