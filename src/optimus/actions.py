# Copyright (c) 2026 Joshua Almeida
"""Desktop screen action schema (aligned with universal-adapter docs/IDEA.md section 8.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

# In-loop actions the vision model may return on a desktop.
LOOP_ACTION_TYPES = frozenset({
    "tap",
    "type_text",
    "key",
    "scroll",
    "wait",
    "done",
})

REQUIRED: dict[str, tuple[str, ...]] = {
    "tap": ("x", "y"),
    "type_text": ("text",),
    "key": ("name",),
    "scroll": ("clicks",),
    "wait": ("ms",),
}

DESKTOP_PLATFORM = "desktop_screen"


@dataclass(frozen=True)
class Action:
    type: str
    args: Mapping[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.args.get(key, default)

    def to_json(self) -> dict[str, Any]:
        return {"type": self.type, **dict(self.args)}


@dataclass
class ActionResult:
    accepted: bool
    payload: Any = None
    error: str | None = None


class ActionParseError(ValueError):
    pass


def parse_action(obj: Mapping[str, Any]) -> Action:
    if not isinstance(obj, Mapping) or "type" not in obj:
        raise ActionParseError("action must be an object with a type field")
    typ = str(obj["type"])
    if typ not in LOOP_ACTION_TYPES:
        raise ActionParseError(f"unknown action type {typ!r}")
    args = {k: v for k, v in obj.items() if k != "type"}
    for key in REQUIRED.get(typ, ()):
        if key not in args:
            raise ActionParseError(f"{typ} is missing {key}")
    if typ == "scroll":
        if "x" not in args:
            args = {**args, "x": 0.5, "y": args.get("y", 0.5)}
    return Action(typ, args)


def clip_unit(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def normalised_xy(action: Action, x_key: str = "x", y_key: str = "y") -> tuple[float, float]:
    return clip_unit(action.get(x_key, 0.0)), clip_unit(action.get(y_key, 0.0))