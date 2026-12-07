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