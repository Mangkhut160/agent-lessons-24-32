from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from app.domain.errors import DomainError, validation_error
from app.models.enums import ErrorCode

DEFAULT_TOLERANCE = 1e-6


@dataclass(frozen=True)
class TimelineIssue:
    """时间轴问题既用于保存时标黄，也用于生成前阻断。"""

    code: str
    message: str
    start: float | None = None
    end: float | None = None


@dataclass(frozen=True)
class TimelineReport:
    issues: tuple[TimelineIssue, ...] = field(default_factory=tuple)
    total_duration: float = 0.0
    duration_sum: float = 0.0

    @property
    def gaps(self) -> tuple[TimelineIssue, ...]:
        return tuple(issue for issue in self.issues if issue.code == "GAP")

    @property
    def overlaps(self) -> tuple[TimelineIssue, ...]:
        return tuple(issue for issue in self.issues if issue.code == "OVERLAP")

    @property
    def out_of_bounds(self) -> tuple[TimelineIssue, ...]:
        return tuple(issue for issue in self.issues if issue.code == "OUT_OF_BOUNDS")

    @property
    def is_continuous(self) -> bool:
        return not (self.gaps or self.overlaps or self.out_of_bounds)


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _number(item: Any, name: str) -> float:
    value = _value(item, name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise validation_error("子分镜时间区间必须是数字", field=name)
    return float(value)


def analyze_timeline(
    intervals: Sequence[Any],
    *,
    target_duration: float | None = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> TimelineReport:
    """计算区间问题，不在保存路径直接抛错。

    连续区间从 0 开始；gap/overlap/out_of_bounds 供前端标黄，
    生成视频前再由 ensure_generation_timeline 转为阻断错误。
    """

    issues: list[TimelineIssue] = []
    normalized: list[tuple[float, float, Any]] = []

    for item in intervals:
        start = _number(item, "start")
        end = _number(item, "end")
        if start < 0:
            issues.append(
                TimelineIssue(
                    "OUT_OF_BOUNDS", "开始时间不能小于 0", start=start, end=end
                )
            )
        if end <= start:
            raise validation_error(
                "子分镜结束时间必须大于开始时间", start=start, end=end
            )
        if target_duration is not None and end > target_duration + tolerance:
            issues.append(
                TimelineIssue(
                    "OUT_OF_BOUNDS",
                    "子分镜结束时间超出脚本目标时长",
                    start=start,
                    end=end,
                )
            )

        duration = _value(item, "duration")
        if duration is not None:
            if isinstance(duration, bool) or not isinstance(duration, (int, float)):
                raise validation_error("子分镜时长必须是数字", field="duration")
            if abs(float(duration) - (end - start)) > tolerance:
                issues.append(
                    TimelineIssue(
                        "DURATION_MISMATCH",
                        "子分镜时长与时间区间长度不一致",
                        start=start,
                        end=end,
                    )
                )
        normalized.append((start, end, item))

    normalized.sort(key=lambda row: (row[0], row[1]))
    previous_end = 0.0
    for start, end, _item in normalized:
        if start > previous_end + tolerance:
            issues.append(
                TimelineIssue(
                    "GAP",
                    "时间轴存在断档",
                    start=previous_end,
                    end=start,
                )
            )
        elif start < previous_end - tolerance:
            issues.append(
                TimelineIssue(
                    "OVERLAP",
                    "时间轴存在重叠",
                    start=start,
                    end=previous_end,
                )
            )
        previous_end = max(previous_end, end)

    if target_duration is not None and previous_end > target_duration + tolerance:
        # 每个越界子分镜已有明细，这里不重复追加脚本级问题。
        pass

    total_duration = round(previous_end, 6)
    duration_sum = round(sum(end - start for start, end, _ in normalized), 6)
    return TimelineReport(
        issues=tuple(issues),
        total_duration=total_duration,
        duration_sum=duration_sum,
    )


def recompute_script_total_duration(intervals: Sequence[Any]) -> float:
    """脚本总时长取时间轴终点；连续且从 0 开始时等于各段时长之和。"""

    return analyze_timeline(intervals).total_duration


def ensure_script_total_duration(
    stored_total: float,
    intervals: Sequence[Any],
    *,
    tolerance: float = DEFAULT_TOLERANCE,
) -> float:
    """校验存储的脚本总时长是否与区间重算值一致，返回应写入的新值。"""

    computed = recompute_script_total_duration(intervals)
    if abs(float(stored_total) - computed) > tolerance:
        raise validation_error(
            "脚本总时长与子分镜区间不一致",
            storedTotal=stored_total,
            computedTotal=computed,
        )
    return computed


def ensure_generation_timeline(
    intervals: Sequence[Any],
    *,
    target_duration: float | None = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> float:
    """视频生成前的硬校验：断档、重叠和越界阻断；时长字段偏差仅提示。"""

    report = analyze_timeline(
        intervals, target_duration=target_duration, tolerance=tolerance
    )
    blocking = report.gaps + report.overlaps + report.out_of_bounds
    if blocking:
        raise DomainError(
            ErrorCode.TIMELINE_GAP,
            "时间轴存在断档、重叠或越界，不能生成视频",
            details={
                "issues": [
                    {"code": issue.code, "message": issue.message, "start": issue.start, "end": issue.end}
                    for issue in blocking
                ],
                "totalDuration": report.total_duration,
            },
        )
    return report.total_duration


def normalize_generated_timeline(
    items: Sequence[Any],
    *,
    target_duration: float,
    min_duration: float = 0.1,
) -> list[dict[str, float]]:
    """把模型输出的时长意图规整为从 0 开始、连续且总长准确的区间。

    模型只负责判断每个镜头“相对需要多长”，后端负责保证时间轴契约不被破坏：
    保持镜头顺序，按原始时长比例缩放到目标总时长，再消除舍入误差。
    """

    if not items:
        return []
    count = len(items)
    target = max(float(target_duration), count * min_duration)
    fallback = target / count
    raw_durations: list[float] = []
    for item in items:
        start = _value(item, "start")
        end = _value(item, "end")
        duration = _value(item, "duration")
        candidate = 0.0
        if (
            isinstance(start, (int, float))
            and not isinstance(start, bool)
            and isinstance(end, (int, float))
            and not isinstance(end, bool)
            and float(end) > float(start)
        ):
            candidate = float(end) - float(start)
        elif (
            isinstance(duration, (int, float))
            and not isinstance(duration, bool)
            and float(duration) > 0
        ):
            candidate = float(duration)
        raw_durations.append(candidate if candidate > 0 else fallback)

    total = sum(raw_durations)
    weights = [raw / total if total > 0 else 1 / count for raw in raw_durations]
    scaled = [max(min_duration, weight * target) for weight in weights]
    short_indexes = {
        index for index, value in enumerate(scaled) if value <= min_duration
    }
    if short_indexes and len(short_indexes) < count:
        remaining_target = target - min_duration * len(short_indexes)
        remaining_weight = sum(
            weights[index]
            for index in range(count)
            if index not in short_indexes
        )
        scaled = [
            min_duration
            if index in short_indexes
            else (
                weights[index] / remaining_weight * remaining_target
                if remaining_weight > 0
                else remaining_target / (count - len(short_indexes))
            )
            for index in range(count)
        ]

    rounded = [round(value, 3) for value in scaled]
    difference = round(target - sum(rounded), 3)
    rounded[-1] = round(rounded[-1] + difference, 3)
    if rounded[-1] < min_duration:
        deficit = round(min_duration - rounded[-1], 3)
        rounded[-1] = min_duration
        for index in range(count - 1):
            available = max(0.0, rounded[index] - min_duration)
            transfer = min(deficit, available)
            if transfer > 0:
                rounded[index] = round(rounded[index] - transfer, 3)
                deficit = round(deficit - transfer, 3)
            if deficit <= 0:
                break

    cursor = 0.0
    normalized: list[dict[str, float]] = []
    for index, duration in enumerate(rounded):
        end_time = round(target, 3) if index == len(rounded) - 1 else round(cursor + duration, 3)
        if end_time <= cursor:
            end_time = round(cursor + min_duration, 3)
        normalized.append(
            {
                "start": round(cursor, 3),
                "end": end_time,
                "duration": round(end_time - cursor, 3),
            }
        )
        cursor = end_time
    return normalized


# 语义化别名，便于 M1 的保存与生成路由按场景调用。
validate_timeline = analyze_timeline
validate_subshot_intervals = analyze_timeline
