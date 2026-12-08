# Copyright (c) 2026 Joshua Almeida
"""Deterministic vision model for headless tests."""

from __future__ import annotations

from optimus.actions import Action
from optimus.vision.base import ModelDecision


class FakeVisionModel:
    """Returns queued decisions; never uses the network."""

    model_id = "fake"

    def __init__(self, decisions: list[ModelDecision] | None = None) -> None:
        self._queue = list(decisions or [])
        self.calls: list[dict] = []

    def decide(
        self,
        *,
        goal: str,
        step: int,
        png_bytes: bytes,
        width: int,
        height: int,
        recent_summaries: list[str],
    ) -> ModelDecision:
        self.calls.append(
            {
                "goal": goal,
                "step": step,
                "width": width,
                "height": height,
                "recent": list(recent_summaries),
                "png_len": len(png_bytes),
            }
        )
        if not self._queue:
            return ModelDecision(
                reasoning="no more planned steps",
                action=Action("done", {"reason": "test complete"}),
                done=True,
            )
        return self._queue.pop(0)