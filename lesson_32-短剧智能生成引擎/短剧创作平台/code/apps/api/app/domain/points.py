"""生成任务的预估点数。

PRD 尚未给出正式计费公式，这里只统一任务创建时的预估值；实际消耗以执行器返回、
GenerationRecord.actual_points 落库的值为准。
"""

ESTIMATED_POINTS = {
    "scene.generate": 1,
    "character.sync": 1,
    "script.generate": 1,
    "script.split": 1,
    "portrait.generate": 4,
    "keyframe.generate": 1,
    "video.generate": 5,
}


def estimate_for(job_type: str, *, count: int = 1) -> int:
    base = ESTIMATED_POINTS.get(job_type, 1)
    if job_type == "keyframe.generate":
        return base * max(1, count)
    return base
