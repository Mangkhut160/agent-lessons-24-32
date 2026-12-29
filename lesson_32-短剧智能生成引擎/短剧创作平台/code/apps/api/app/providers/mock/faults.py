"""Mock 故障的确定性解析与统一业务错误映射。"""

import hashlib
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.domain.errors import DomainError
from app.models.enums import ErrorCode

FAULT_TYPES = (
    "content_rejected",
    "timeout",
    "provider_error",
    "insufficient_points",
    "reference_invalid",
)

_FAULT_CODES = {
    "content_rejected": ErrorCode.CONTENT_REJECTED,
    "timeout": ErrorCode.PROVIDER_ERROR,
    "provider_error": ErrorCode.PROVIDER_ERROR,
    "insufficient_points": ErrorCode.INSUFFICIENT_POINTS,
    "reference_invalid": ErrorCode.REFERENCE_INVALID,
}

_FAULT_MESSAGES = {
    "content_rejected": "模拟内容审核未通过",
    "timeout": "模拟模型服务超时",
    "provider_error": "模拟模型服务异常",
    "insufficient_points": "模拟账户点数不足",
    "reference_invalid": "模拟引用已失效",
}


def normalize_fault(value: Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip().lower().replace("-", "_")
    if not normalized:
        return None
    if normalized not in FAULT_TYPES:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "不支持的 Mock 故障类型",
            details={"supported": list(FAULT_TYPES)},
        )
    return normalized


def fault_from_headers(headers: Mapping[str, str] | None) -> str | None:
    """兼容普通 dict 与 FastAPI Headers，供生成端点提交任务时提取请求头。"""

    if not headers:
        return None
    for key, value in headers.items():
        if str(key).lower() == "x-mock-fault":
            return normalize_fault(value)
    return None


def collect_fixture_paths(value: Any, depth: int = 0) -> list[str]:
    """从任务快照中收集素材路径，供 fault- 目录规则识别。"""

    if depth > 4:
        return []
    paths: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            normalized_key = str(key).lower()
            if isinstance(item, str) and (
                normalized_key.endswith("path")
                or normalized_key.endswith("paths")
                or normalized_key.endswith("dir")
                or normalized_key.endswith("directory")
            ):
                paths.append(item)
            elif isinstance(item, (Mapping, list, tuple)):
                paths.extend(collect_fixture_paths(item, depth + 1))
    elif isinstance(value, (list, tuple)):
        for item in value:
            paths.extend(collect_fixture_paths(item, depth + 1))
    return paths


def fault_from_paths(paths: Sequence[str | os.PathLike[str] | None]) -> str | None:
    """从素材或夹具路径中的 fault- 目录读取兜底故障标记。"""

    for raw_path in paths:
        if not raw_path:
            continue
        path = Path(raw_path)
        for part in path.parts:
            if not part.startswith("fault-"):
                continue
            suffix = part[len("fault-") :]
            if not suffix:
                return "provider_error"
            try:
                return normalize_fault(suffix)
            except DomainError:
                # 无法识别的 fault- 目录仍应稳定失败，不能静默当成正常素材。
                return "provider_error"
    return None


def _rate_hit(object_id: str, idempotency_key: str, rate: float) -> bool:
    digest = hashlib.sha256(f"{object_id}{idempotency_key}".encode("utf-8")).hexdigest()
    bucket = int(digest, 16) % 10_000
    return bucket < round(rate * 10_000)


def resolve_fault(
    *,
    object_id: str,
    idempotency_key: str,
    mock_fault: Any = None,
    headers: Mapping[str, str] | None = None,
    fixture_paths: Sequence[str | os.PathLike[str] | None] = (),
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """按 payload/请求头、环境概率、fault- 目录的顺序解析。

    概率只由对象 ID 与幂等键决定，因此重试与重复执行会得到相同结果；默认 0
    保证演示不会随机失败。未命中概率时仍允许目录标记作为最后兜底。
    """

    explicit = normalize_fault(mock_fault)
    if explicit:
        return explicit
    header_fault = fault_from_headers(headers)
    if header_fault:
        return header_fault

    env = os.environ if environ is None else environ
    raw_rate = env.get("MOCK_FAULT_RATE", "0").strip() or "0"
    try:
        rate = float(raw_rate)
    except ValueError as exc:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR, "MOCK_FAULT_RATE 必须是 0 到 1 之间的数字"
        ) from exc
    if not 0 <= rate <= 1:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR, "MOCK_FAULT_RATE 必须是 0 到 1 之间的数字"
        )

    if rate > 0 and _rate_hit(object_id, idempotency_key, rate):
        return normalize_fault(env.get("MOCK_FAULT_TYPE", "provider_error"))

    return fault_from_paths(fixture_paths)


def raise_for_fault(fault: str | None) -> None:
    if fault is None:
        return
    normalized = normalize_fault(fault) or "provider_error"
    raise DomainError(
        _FAULT_CODES[normalized],
        _FAULT_MESSAGES[normalized],
        details={"mockFault": normalized},
    )
