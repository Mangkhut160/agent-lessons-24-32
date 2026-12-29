"""Bundled project datasets and graph seeds."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any


def read_resource_text(name: str) -> str:
    return files(__package__).joinpath(name).read_text(encoding="utf-8")


def load_sample_cases() -> list[dict[str, Any]]:
    return json.loads(read_resource_text("sample_patients.json"))


def load_consultation_case() -> dict[str, Any]:
    return json.loads(read_resource_text("consultation_case.json"))


__all__ = ["load_consultation_case", "load_sample_cases", "read_resource_text"]
