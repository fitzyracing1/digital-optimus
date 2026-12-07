# Copyright (c) 2026 Joshua Almeida
"""Headless screen adapter for tests (no display, no input libraries)."""

from __future__ import annotations

import io
import struct
import zlib

from optimus.actions import Action, ActionResult, normalised_xy
from optimus.adapters.base import CapturedFrame, ScreenAdapter

# Minimal 64×48 RGB PNG (solid mid-gray).
_W, _H = 64, 48


def _minimal_png() -> bytes:
    raw = b"".join(b"\x00" + (b"\x80" * 3) * _W for _ in range(_H))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", _W, _H, 8, 2, 0, 0, 0)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


class FakeScreenAdapter:
    """Records every act() call so tests can prove dry-run never touches input."""

    def __init__(self, width: int = _W, height: int = _H) -> None:
        self._width = width
        self._height = height
        self.capture_count = 0
        self.act_calls: list[Action] = []
        self._png = _minimal_png()

    @property
    def screen_width(self) -> int:
        return self._width

    @property
    def screen_height(self) -> int:
        return self._height

    def capture(self) -> CapturedFrame:
        self.capture_count += 1
        return CapturedFrame(png_bytes=self._png, width=self._width, height=self._height)

    def act(self, action: Action) -> ActionResult:
        self.act_calls.append(action)
        if action.type == "tap":
            x, y = normalised_xy(action)
            px, py = int(x * (self._width - 1)), int(y * (self._height - 1))
            return ActionResult(True, {"pixel": [px, py]})
        if action.type == "type_text":
            return ActionResult(True, {"typed": action.get("text")})
        if action.type == "key":
            return ActionResult(True, {"key": action.get("name")})
        if action.type == "scroll":
            return ActionResult(True, {"clicks": action.get("clicks")})
        if action.type == "wait":
            return ActionResult(True, {"ms": action.get("ms")})
        if action.type == "done":
            return ActionResult(True, {"reason": action.get("reason")})
        return ActionResult(False, error=f"unsupported {action.type}")

    def close(self) -> None:
        return