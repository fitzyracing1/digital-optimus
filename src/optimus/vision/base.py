# Copyright (c) 2026 Joshua Almeida
"""Vision model interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from optimus.actions import Action


@dataclass
class ModelDecision:
    reasoning: str
    action: Action
    done: bool = False
    # Optional element the model says it is acting on, e.g. "Apply now button".
    # Used by the collect-only guard. Not part of the action itself.
    target: str | None = None


@runtime_checkable
class VisionModel(Protocol):
    model_id: str

    def decide(
        self,
        *,
        goal: str,
        step: int,
        png_bytes: bytes,
        width: int,
        height: int,
        recent_summaries: list[str],
    ) -> ModelDecision: ...