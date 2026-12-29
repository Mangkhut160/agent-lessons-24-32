from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.domain.errors import DomainError
from app.domain.keyframes import (
    ensure_single_first_frame,
    plan_delete_first_frame,
    plan_set_first_frame,
)
from app.domain.references import (
    allocate_reference_alias,
    count_reference_usage,
    dedupe_effective_references,
    validate_prompt_references,
    validate_reference_limits,
)
from app.domain.timeline import (
    analyze_timeline,
    ensure_generation_timeline,
    ensure_script_total_duration,
    normalize_generated_timeline,
    recompute_script_total_duration,
)


def test_timeline_continuous_and_total_duration_recompute():
    intervals = [
        {"start": 0, "end": 3, "duration": 3},
        {"start": 3, "end": 7.5, "duration": 4.5},
        {"start": 7.5, "end": 10, "duration": 2.5},
    ]
    report = analyze_timeline(intervals)
    assert report.issues == ()
    assert report.total_duration == 10
    assert report.duration_sum == 10
    assert recompute_script_total_duration(intervals) == 10
    assert ensure_script_total_duration(10, intervals) == 10
    assert ensure_generation_timeline(intervals) == 10


def test_timeline_gap_overlap_out_of_bounds_and_duration_mismatch():
    gap = analyze_timeline([{"start": 0, "end": 2}, {"start": 3, "end": 5}])
    assert [issue.code for issue in gap.issues] == ["GAP"]
    with pytest.raises(DomainError) as exc:
        ensure_generation_timeline([{"start": 0, "end": 2}, {"start": 3, "end": 5}])
    assert exc.value.code.value == "TIMELINE_GAP"

    overlap = analyze_timeline([{"start": 0, "end": 3}, {"start": 2, "end": 5}])
    assert overlap.overlaps

    out_of_bounds = analyze_timeline(
        [{"start": 0, "end": 7}], target_duration=6
    )
    assert out_of_bounds.out_of_bounds

    mismatch = analyze_timeline([{"start": 0, "end": 3, "duration": 2}])
    assert any(issue.code == "DURATION_MISMATCH" for issue in mismatch.issues)

    with pytest.raises(DomainError):
        ensure_script_total_duration(9, [{"start": 0, "end": 10}])

    with pytest.raises(DomainError) as invalid:
        analyze_timeline([{"start": 2, "end": 2}])
    assert invalid.value.code.value == "VALIDATION_ERROR"


def test_generated_timeline_is_forced_to_exact_continuous_target():
    items = [
        {"start": 0, "end": 2, "duration": 2},
        {"start": 4, "end": 6, "duration": 2},
        {"start": 9, "end": 10, "duration": 1},
    ]

    normalized = normalize_generated_timeline(items, target_duration=9.0)

    assert normalized[0]["start"] == 0.0
    assert normalized[-1]["end"] == 9.0
    assert all(
        current["start"] == previous["end"]
        for previous, current in zip(normalized, normalized[1:])
    )
    assert all(item["duration"] > 0 for item in normalized)
    assert sum(item["duration"] for item in normalized) == pytest.approx(9.0)


def make_frame(frame_id: str, first: bool, created_at: datetime, ref_no: int):
    return SimpleNamespace(
        id=frame_id,
        role="keyframe",
        is_first=first,
        created_at=created_at,
        ref_no=ref_no,
        deleted_at=None,
        sort_order=None,
    )


def test_first_frame_delete_promotes_next_and_empty_returns_none():
    base = datetime(2026, 1, 1)
    frames = [
        make_frame("f1", True, base, 1),
        make_frame("f2", False, base + timedelta(seconds=1), 2),
        make_frame("f3", False, base + timedelta(seconds=2), 3),
    ]
    plan = plan_delete_first_frame(frames, "f1")
    assert plan.promoted_frame_id == "f2"
    assert plan.first_frame_id == "f2"
    assert plan.changed is True

    only = [frames[0]]
    empty_plan = plan_delete_first_frame(only, "f1")
    assert empty_plan.promoted_frame_id is None
    assert empty_plan.first_frame_id is None

    non_first = plan_delete_first_frame(frames, "f3")
    assert non_first.first_frame_id == "f1"
    assert non_first.changed is False


def test_first_frame_uniqueness_and_set_plan():
    base = datetime(2026, 1, 1)
    frames = [
        make_frame("f1", True, base, 1),
        make_frame("f2", False, base + timedelta(seconds=1), 2),
    ]
    plan = plan_set_first_frame(frames, "f2")
    assert plan.previous_first_frame_id == "f1"
    assert plan.first_frame_id == "f2"

    frames[1].is_first = True
    with pytest.raises(DomainError):
        ensure_single_first_frame(frames)


def test_reference_numbers_never_reuse_deleted_aliases():
    refs = [
        SimpleNamespace(modality="image", ref_no=1, alias="@图1", deleted_at=datetime.now()),
        SimpleNamespace(modality="image", ref_no=2, alias="@图2", deleted_at=None),
    ]
    ref_no, alias = allocate_reference_alias(refs, "image")
    assert ref_no == 3
    assert alias == "@图3"

    video_no, video_alias = allocate_reference_alias(refs, "video")
    assert video_no == 1
    assert video_alias == "@视频1"


def test_prompt_reference_validation_and_limits():
    valid = ["@图1", "@图2", "@视频1"]
    used = validate_prompt_references("使用 @图1 和 @视频1，再次 @图1", valid)
    assert used == ["@图1", "@视频1"]

    with pytest.raises(DomainError) as exc:
        validate_prompt_references("引用 @图9", valid)
    assert exc.value.code.value == "REFERENCE_INVALID"
    assert exc.value.details["invalidAliases"] == ["@图9"]

    assert validate_reference_limits(30, 10, 10)["image"] == 30
    with pytest.raises(DomainError) as limit_exc:
        validate_reference_limits(31, 0, 0)
    assert limit_exc.value.code.value == "REFERENCE_INVALID"
    assert limit_exc.value.details["reason"] == "LIMIT_EXCEEDED"


def test_effective_reference_dedupe_and_usage_count():
    refs = [
        SimpleNamespace(target_type="subshot", target_id="s1", asset_id="a1", deleted_at=None),
        SimpleNamespace(target_type="subshot", target_id="s1", asset_id="a1", deleted_at=None),
        SimpleNamespace(target_type="subshot", target_id="s2", asset_id="a1", deleted_at=None),
        SimpleNamespace(target_type="subshot", target_id="s1", asset_id="a2", deleted_at=None),
    ]
    deduped = dedupe_effective_references(refs)
    assert len(deduped) == 3
    assert count_reference_usage(refs) == {"a1": 2, "a2": 1}
