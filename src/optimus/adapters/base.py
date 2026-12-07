# Copyright (c) 2026 Joshua Almeida
"""Screen adapter protocol for Windows and macOS desktops."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from optimus.actions import DESKTOP_PLATFORM, LOOP_ACTION_TYPES, Action, ActionResult


@dataclass(frozen=True)
class CapturedFrame:
    png_bytes: bytes
    width: int
    height: int


@runtime_checkable
class ScreenAdapter(Protocol):
    """Observes the screen and performs pointer/keyboard actions."""

    @property
    def screen_width(self) -> int: ...

    @property
    def screen_height(self) -> int: ...

    def capabilities(self) -> frozenset[str]:
        return LOOP_ACTION_TYPES

    def platform(self) -> str:
        return DESKTOP_PLATFORM

    def capture(self) -> CapturedFrame:
        """Side-effect-free screenshot of the primary display (or test frame)."""
        ...

    def act(self, action: Action) -> ActionResult:
        """Execute one action on the real display (never called in dry-run tests)."""
        ...

    def close(self) -> None:
        ...