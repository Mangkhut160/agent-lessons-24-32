from enum import Enum


class ErrorCode(str, Enum):
    """对外稳定错误码；INTERNAL_ERROR 仅用于未预期的服务端异常。"""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    REVISION_CONFLICT = "REVISION_CONFLICT"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    TIMELINE_GAP = "TIMELINE_GAP"
    REFERENCE_INVALID = "REFERENCE_INVALID"
    INSUFFICIENT_POINTS = "INSUFFICIENT_POINTS"
    CONTENT_REJECTED = "CONTENT_REJECTED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AspectRatio(str, Enum):
    RATIO_9_16 = "9:16"
    RATIO_16_9 = "16:9"


class AssetKind(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"


class ReferenceRole(str, Enum):
    CHARACTER = "character"
    SCENE = "scene"
    STYLE = "style"
    KEYFRAME = "keyframe"
    MOTION = "motion"
    AUDIO = "audio"


class ReferenceModality(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"


class ReferenceTargetType(str, Enum):
    SCRIPT = "script"
    SUBSHOT = "subshot"


class DialogueType(str, Enum):
    NONE = "none"
    DIALOGUE = "dialogue"
    NARRATION = "narration"


class CharacterStatus(str, Enum):
    ACTIVE = "active"
    DISABLED = "disabled"


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


# 任务只有五种对外状态；取消请求是运行中任务的独立标记，不新增状态。
JOB_TERMINAL_STATES = {JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELED}
