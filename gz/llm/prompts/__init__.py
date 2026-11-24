"""Extraction prompts, one module per version. `[chat] prompt` in config/models.toml picks the one in use.

A version module provides VERSION, SYSTEM, FIELDS (the item fields in the order the model must write them),
and messages(outlet, title, text). A new version is a new file; old ones stay so a bench can compare them.
"""
from __future__ import annotations

from importlib import import_module
from types import ModuleType

from ...config import get_config


def get(version: str) -> ModuleType:
    try:
        return import_module(f"{__name__}.{version}")
    except ModuleNotFoundError as e:
        if e.name != f"{__name__}.{version}":
            raise
        raise ValueError(f"unknown prompt version {version!r}: no gz/llm/prompts/{version}.py") from None


def active() -> ModuleType:
    return get(get_config().chat.prompt)
