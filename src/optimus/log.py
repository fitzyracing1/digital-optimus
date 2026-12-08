# Copyright (c) 2026 Joshua Almeida
"""Append-only JSONL step log for the optimus loop."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_FIELD = 8000


def _clip(value: Any) -> Any:
    if value is None:
        return None
    text = json.dumps(value, default=str) if not isinstance(value, str) else value
    if len(text) <= MAX_FIELD:
        return value
    if isinstance(value, str):
        return value[:MAX_FIELD] + "...[truncated]"
    return {"truncated": True, "preview": text[:MAX_FIELD]}


class StepLog:
    """One JSONL line per loop step: goal, reasoning, action, mode, screenshot paths."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._seq = 0
        self._fp = self.path.open("a", encoding="utf-8")

    def append_step(
        self,
        *,
        goal: str,
        step: int,
        reasoning: str | None,
        action: dict[str, Any],
        mode: str,
        executed: bool,
        screenshot_path: str | None,
        annotated_path: str | None = None,
        status: str = "ok",
        error: str | None = None,
        seed: str | None = None,
    ) -> dict[str, Any]:
        self._seq += 1
        now = datetime.now(UTC)
        record = {
            "seq": self._seq,
            "time": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "epoch_ms": int(now.timestamp() * 1000),
            "goal": _clip(goal),
            "step": step,
            "reasoning": _clip(reasoning),
            "action": _clip(action),
            "mode": mode,
            "executed": executed,
            "screenshot_path": screenshot_path,
            "annotated_screenshot_path": annotated_path,
            "status": status,
            "error": error,
        }
        if seed is not None:
            record["seed"] = seed
        self._fp.write(json.dumps(record, separators=(",", ":"), default=str) + "\n")
        self._fp.flush()
        return record

    def close(self) -> None:
        self._fp.close()