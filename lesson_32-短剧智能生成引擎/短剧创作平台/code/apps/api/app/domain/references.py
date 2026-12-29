import re
from collections import Counter
from typing import Any, Iterable, Mapping, Sequence

from app.domain.errors import DomainError
from app.models.enums import AssetKind, ErrorCode, ReferenceModality

MODALITY_LABELS = {
    ReferenceModality.IMAGE.value: "图",
    ReferenceModality.VIDEO.value: "视频",
    ReferenceModality.AUDIO.value: "音频",
}
REFERENCE_LIMITS = {
    ReferenceModality.IMAGE.value: 30,
    ReferenceModality.VIDEO.value: 10,
    ReferenceModality.AUDIO.value: 10,
}
MENTION_PATTERN = re.compile(r"@(图|视频|音频)(\d+)")


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def modality_for_asset_kind(kind: AssetKind | str) -> str:
    value = _enum_value(kind)
    if value not in MODALITY_LABELS:
        raise DomainError(
            ErrorCode.REFERENCE_INVALID,
            "不支持的素材类型",
            details={"kind": value},
        )
    return value


def alias_for(modality: ReferenceModality | str, ref_no: int) -> str:
    modality_value = _enum_value(modality)
    if modality_value not in MODALITY_LABELS:
        raise DomainError(
            ErrorCode.REFERENCE_INVALID,
            "不支持的参考编号模态",
            details={"modality": modality_value},
        )
    if ref_no < 1:
        raise ValueError("参考编号必须从 1 开始")
    return f"@{MODALITY_LABELS[modality_value]}{ref_no}"


def next_reference_number(existing: Iterable[Any], modality: ReferenceModality | str) -> int:
    """返回下一个编号；existing 必须包含已软删除记录，编号才不会复用。"""

    modality_value = _enum_value(modality)
    used_numbers: set[int] = set()
    for item in existing:
        item_modality = _enum_value(_value(item, "modality"))
        if item_modality != modality_value:
            continue
        ref_no = _value(item, "ref_no")
        if isinstance(ref_no, int) and not isinstance(ref_no, bool):
            used_numbers.add(ref_no)
            continue
        alias = _value(item, "alias")
        if isinstance(alias, str):
            match = re.fullmatch(r"@(图|视频|音频)(\d+)", alias)
            if match and match.group(1) == MODALITY_LABELS[modality_value]:
                used_numbers.add(int(match.group(2)))
    return max(used_numbers, default=0) + 1


def allocate_reference_alias(
    existing: Iterable[Any], modality: ReferenceModality | str
) -> tuple[int, str]:
    ref_no = next_reference_number(existing, modality)
    return ref_no, alias_for(modality, ref_no)


def parse_reference_mentions(prompt: str) -> list[dict[str, Any]]:
    labels_to_modality = {label: value for value, label in MODALITY_LABELS.items()}
    return [
        {
            "alias": f"@{label}{number}",
            "modality": labels_to_modality[label],
            "number": int(number),
        }
        for label, number in MENTION_PATTERN.findall(prompt or "")
    ]


def validate_prompt_references(prompt: str, valid_aliases: Iterable[Any]) -> list[str]:
    """校验提示词中每个 @图N/@视频N/@音频N 都指向当前有效引用。"""

    valid: set[str] = set()
    for item in valid_aliases:
        alias = item if isinstance(item, str) else _value(item, "alias")
        if isinstance(alias, str):
            valid.add(alias)

    mentions = parse_reference_mentions(prompt)
    invalid = sorted({mention["alias"] for mention in mentions if mention["alias"] not in valid})
    if invalid:
        raise DomainError(
            ErrorCode.REFERENCE_INVALID,
            "提示词包含失效或未分配的参考编号",
            details={"invalidAliases": invalid, "validAliases": sorted(valid)},
        )
    # 返回去重后的有效编号，供生成快照保存。
    return list(dict.fromkeys(mention["alias"] for mention in mentions))


def validate_reference_limits(
    image_count: int | Mapping[Any, Any] | Sequence[Any] = 0,
    video_count: int = 0,
    audio_count: int = 0,
) -> dict[str, int]:
    """校验单次生成的模态上限。

    可直接传三个数量，也可传 ``{modality: count}`` 或参考对象序列。
    """

    counts = {
        ReferenceModality.IMAGE.value: image_count if isinstance(image_count, int) else 0,
        ReferenceModality.VIDEO.value: video_count,
        ReferenceModality.AUDIO.value: audio_count,
    }

    if isinstance(image_count, Mapping):
        counts = {
            _enum_value(key): int(value) for key, value in image_count.items()
        }
    elif isinstance(image_count, Sequence) and not isinstance(image_count, (str, bytes)):
        counts = {ReferenceModality.IMAGE.value: 0, ReferenceModality.VIDEO.value: 0, ReferenceModality.AUDIO.value: 0}
        for reference in image_count:
            modality = _enum_value(_value(reference, "modality"))
            if modality in counts:
                counts[modality] += 1

    exceeded = {
        modality: {"count": counts.get(modality, 0), "limit": limit}
        for modality, limit in REFERENCE_LIMITS.items()
        if counts.get(modality, 0) > limit
    }
    if exceeded:
        raise DomainError(
            ErrorCode.REFERENCE_INVALID,
            "参考素材超过单次生成上限",
            details={"reason": "LIMIT_EXCEEDED", "exceeded": exceeded},
        )
    return counts


def dedupe_effective_references(refs: Iterable[Any]) -> list[Any]:
    """按“目标对象 + 素材”去重，同一素材的多个版本在同一目标只计一次。"""

    seen: set[tuple[str, str, str]] = set()
    result: list[Any] = []
    for ref in refs:
        if _value(ref, "deleted_at") is not None:
            continue
        target_type = str(_enum_value(_value(ref, "target_type", "")))
        target_id = str(_value(ref, "target_id", ""))
        asset_id = str(_value(ref, "asset_id", ""))
        key = (target_type, target_id, asset_id)
        if key in seen:
            continue
        seen.add(key)
        result.append(ref)
    return result


def count_reference_usage(refs: Iterable[Any]) -> dict[str, int]:
    """返回每个素材被多少个不同目标有效引用；用于素材库与删除清单。"""

    counter: Counter[str] = Counter()
    for ref in dedupe_effective_references(refs):
        counter[str(_value(ref, "asset_id"))] += 1
    return dict(counter)


ensure_reference_limits = validate_reference_limits
