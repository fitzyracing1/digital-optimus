# Copyright (c) 2026 Joshua Almeida
"""Live desktop capture and input via mss + pyautogui."""

from __future__ import annotations

import io
import time
from typing import Any

from PIL import Image

from optimus.actions import Action, ActionResult, normalised_xy
from optimus.adapters.base import CapturedFrame


def _require_desktop_deps() -> tuple[Any, Any]:
    try:
        import mss
        import pyautogui
    except ImportError as exc:
        raise ImportError(
            "Desktop capture and input need optional dependencies. "
            "Install with: pip install 'digital-optimus[desktop]'"
        ) from exc
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0
    return mss, pyautogui


class DesktopScreenAdapter:
    """Captures the primary monitor and injects mouse/keyboard events."""

    def __init__(self, max_width: int = 768, monitor: int = 0) -> None:
        mss, pyautogui = _require_desktop_deps()
        self._mss = mss
        self._pyautogui = pyautogui
        self._max_width = max_width
        self._monitor = monitor
        with mss.mss() as sct:
            mon = sct.monitors[monitor + 1] if monitor < len(sct.monitors) - 1 else sct.monitors[1]
            self._width = int(mon["width"])
            self._height = int(mon["height"])

    @property
    def screen_width(self) -> int:
        return self._width

    @property
    def screen_height(self) -> int:
        return self._height

    def _grab_png(self) -> tuple[bytes, int, int]:
        with self._mss.mss() as sct:
            mon = sct.monitors[self._monitor + 1]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        w, h = img.size
        if w > self._max_width:
            ratio = self._max_width / w
            img = img.resize((self._max_width, int(h * ratio)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), img.width, img.height

    def capture(self) -> CapturedFrame:
        png, w, h = self._grab_png()
        return CapturedFrame(png_bytes=png, width=w, height=h)

    def _to_pixels(self, x: float, y: float, frame_w: int, frame_h: int) -> tuple[int, int]:
        """Map normalised coords on the captured frame to screen pixels."""
        scale_x = self._width / frame_w
        scale_y = self._height / frame_h
        px = int(x * (frame_w - 1) * scale_x)
        py = int(y * (frame_h - 1) * scale_y)
        return px, py

    def act(self, action: Action, *, frame_width: int | None = None, frame_height: int | None = None) -> ActionResult:
        pag = self._pyautogui
        fw = frame_width or self._width
        fh = frame_height or self._height
        typ = action.type
        if typ == "tap":
            x, y = normalised_xy(action)
            px, py = self._to_pixels(x, y, fw, fh)
            button = str(action.get("button", "left"))
            pag.click(px, py, button=button)
            return ActionResult(True, {"pixel": [px, py]})
        if typ == "type_text":
            pag.write(str(action.get("text", "")), interval=0.02)
            return ActionResult(True)
        if typ == "key":
            name = str(action.get("name", ""))
            if "+" in name:
                parts = [p.strip() for p in name.split("+")]
                pag.hotkey(*parts)
            else:
                pag.press(name)
            return ActionResult(True, {"key": name})
        if typ == "scroll":
            x, y = normalised_xy(action)
            px, py = self._to_pixels(x, y, fw, fh)
            pag.scroll(int(action.get("clicks", 0)), px, py)
            return ActionResult(True, {"clicks": action.get("clicks")})
        if typ == "wait":
            ms = max(0, min(int(action.get("ms", 0)), 10_000))
            time.sleep(ms / 1000.0)
            return ActionResult(True, {"ms": ms})
        if typ == "done":
            return ActionResult(True, {"reason": action.get("reason")})
        return ActionResult(False, error=f"unsupported {typ}")

    def close(self) -> None:
        return