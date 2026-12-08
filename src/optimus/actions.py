# Copyright (c) 2026 Joshua Almeida
"""Desktop screen action schema (aligned with universal-adapter docs/IDEA.md section 8.1)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

# In-loop actions the vision model may return on a desktop.
LOOP_ACTION_TYPES = frozenset({
    "tap",
    "type_text",
    "key",
    "scroll",
    "wait",
    "record",
    "done",
})

# Actions that never touch the desktop. They are handled by the loop itself and
# are allowed in dry-run too.
NON_INPUT_ACTION_TYPES = frozenset({"record", "done"})

# The task brief says "click"; universal-adapter calls the same action "tap". Accept both.
ALIASES: dict[str, str] = {
    "click": "tap",
    "type": "type_text",
    "press": "key",
    "hotkey": "key",
    "note": "record",
}

REQUIRED: dict[str, tuple[str, ...]] = {
    "tap": ("x", "y"),
    "type_text": ("text",),
    "key": ("name",),
    "scroll": ("clicks",),
    "wait": ("ms",),
    "record": ("data",),
}

MAX_RECORD_FIELDS = 40
MAX_RECORD_VALUE = 2000

MAX_WAIT_MS = 10_000
MAX_SCROLL_CLICKS = 50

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


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ActionParseError(f"{name} must be a number, got {value!r}")
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise ActionParseError(f"{name} must be a number, got {value!r}") from None
    if not math.isfinite(out):
        raise ActionParseError(f"{name} must be finite, got {value!r}")
    return out


def _coord(value: Any, name: str) -> float:
    """Validate a normalised 0-1 coordinate.

    Values outside 0-1 are refused rather than clipped: a model that answers in
    pixels (for example x=640) would otherwise silently click the screen edge.
    A tiny overshoot (<= 0.01) is tolerated and clipped.
    """
    out = _number(value, name)
    if out < -0.01 or out > 1.01:
        raise ActionParseError(
            f"{name}={value!r} is outside the normalised 0-1 range "
            "(coordinates are fractions of the screenshot, not pixels)"
        )
    return clip_unit(out)


def parse_action(obj: Mapping[str, Any]) -> Action:
    if not isinstance(obj, Mapping) or "type" not in obj:
        raise ActionParseError("action must be an object with a type field")
    typ = str(obj["type"]).strip().lower()
    typ = ALIASES.get(typ, typ)
    if typ not in LOOP_ACTION_TYPES:
        raise ActionParseError(f"unknown action type {typ!r}")
    args = {k: v for k, v in obj.items() if k != "type"}
    for key in REQUIRED.get(typ, ()):
        if key not in args:
            raise ActionParseError(f"{typ} is missing {key}")

    if typ == "tap":
        args["x"] = _coord(args["x"], "x")
        args["y"] = _coord(args["y"], "y")
        button = str(args.get("button", "left")).lower()
        if button not in ("left", "right", "middle"):
            raise ActionParseError(f"tap button must be left, right or middle, got {button!r}")
        args["button"] = button
    elif typ == "scroll":
        clicks = _number(args["clicks"], "clicks")
        args["clicks"] = int(max(-MAX_SCROLL_CLICKS, min(MAX_SCROLL_CLICKS, clicks)))
        args["x"] = _coord(args.get("x", 0.5), "x")
        args["y"] = _coord(args.get("y", 0.5), "y")
    elif typ == "wait":
        ms = _number(args["ms"], "ms")
        args["ms"] = int(max(0, min(MAX_WAIT_MS, ms)))
    elif typ == "type_text":
        if not isinstance(args["text"], str):
            args["text"] = str(args["text"])
    elif typ == "record":
        data = args["data"]
        if not isinstance(data, Mapping) or not data:
            raise ActionParseError("record needs a non-empty data object")
        if len(data) > MAX_RECORD_FIELDS:
            raise ActionParseError(f"record data has more than {MAX_RECORD_FIELDS} fields")
        clean: dict[str, Any] = {}
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                v = str(v)
            if isinstance(v, str) and len(v) > MAX_RECORD_VALUE:
                v = v[:MAX_RECORD_VALUE]
            clean[str(k)] = v
        args["data"] = clean
    elif typ == "key":
        name = args["name"]
        if not isinstance(name, str) or not name.strip():
            raise ActionParseError("key name must be a non-empty string")
        args["name"] = name.strip()
    return Action(typ, args)


def clip_unit(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def normalised_xy(action: Action, x_key: str = "x", y_key: str = "y") -> tuple[float, float]:
    return clip_unit(action.get(x_key, 0.0)), clip_unit(action.get(y_key, 0.0))


def describe_action(action: Action) -> str:
    """Short human label for annotations, e.g. 'tap (0.50, 0.30)'."""
    t = action.type
    if t in ("tap", "scroll"):
        x, y = normalised_xy(action)
        extra = f" {action.get('clicks')}" if t == "scroll" else ""
        return f"{t}{extra} ({x:.2f}, {y:.2f})"
    if t == "type_text":
        text = str(action.get("text", ""))
        return f"type_text {text[:40]!r}" + ("..." if len(text) > 40 else "")
    if t == "key":
        return f"key {action.get('name')}"
    if t == "wait":
        return f"wait {action.get('ms')} ms"
    if t == "record":
        data = action.get("data") or {}
        first = next(iter(data.values()), "")
        return f"record {str(first)[:40]!r}"
    return t
