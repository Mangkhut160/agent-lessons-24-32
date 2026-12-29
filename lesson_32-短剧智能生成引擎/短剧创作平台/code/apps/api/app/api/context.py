from contextvars import ContextVar
from uuid import uuid4

_request_id: ContextVar[str] = ContextVar("request_id", default="")


def new_request_id() -> str:
    return f"req_{uuid4().hex}"


def set_request_id(value: str) -> str:
    _request_id.set(value)
    return value


def get_request_id() -> str:
    value = _request_id.get()
    if not value:
        value = new_request_id()
        _request_id.set(value)
    return value
