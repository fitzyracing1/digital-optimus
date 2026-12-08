# Copyright (c) 2026 Joshua Almeida
"""Desktop capture (mss) and input (pyautogui) for Windows and macOS.

Screenshots and input are loaded separately on purpose: a dry-run only needs
mss, and pyautogui is imported lazily, inside ``act()``, which the loop never
calls in dry-run. So a dry-run never even loads the input library.
"""

from __future__ import annotations

import io
import time
from typing import Any

from PIL import Image

from optimus.actions import Action, ActionResult, normalised_xy
from optimus.adapters.base import CapturedFrame

INSTALL_HINT = "Install with: pip install 'digital-optimus[desktop]'"


def _open_mss() -> Any:
    try:
        import mss
    except ImportError as exc:
        raise ImportError(f"Desktop screenshots need mss. {INSTALL_HINT}") from exc
    factory = getattr(mss, "MSS", None) or mss.mss
    return factory()


def _load_pyautogui() -> Any:
    try:
        import pyautogui
    except ImportError as exc:
        raise ImportError(f"Desktop input needs pyautogui. {INSTALL_HINT}") from exc
    except SystemExit as exc:
        # mouseinfo (a pyautogui dependency) calls sys.exit() when tkinter is missing.
        raise ImportError(f"pyautogui could not start: {exc}") from exc
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0
    return pyautogui


class DesktopScreenAdapter:
    """Captures the primary monitor and injects mouse/keyboard events (live only)."""

    def __init__(self, max_width: int = 768, monitor: int = 0) -> None:
        self._max_width = max_width
        self._monitor_index = monitor
        self._pyautogui: Any = None
        with _open_mss() as sct:
            mons = sct.monitors
            idx = monitor + 1 if 0 <= monitor + 1 < len(mons) else 1
            mon = mons[idx]
            self._monitor_index = idx - 1
            # mss reports sizes in the same units pyautogui uses to click on
            # Windows and Linux (physical pixels), but in points on macOS,
            # where the grabbed image is in physical (Retina) pixels.
            self._width = int(mon["width"])
            self._height = int(mon["height"])

    @property
    def screen_width(self) -> int:
        return self._width

    @property
    def screen_height(self) -> int:
        return self._height

    def _grab_png(self) -> tuple[bytes, int, int]:
        with _open_mss() as sct:
            mon = sct.monitors[self._monitor_index + 1]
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

    def _input(self) -> Any:
        if self._pyautogui is None:
            self._pyautogui = _load_pyautogui()
        return self._pyautogui

    def _to_input_coords(self, x: float, y: float) -> tuple[int, int]:
        """Map a normalised point on the screenshot to input coordinates.

        Normalised coordinates are resolution-independent, so mapping them onto
        the monitor size reported by mss lands on the same spot regardless of
        how far the screenshot was downscaled, and on macOS regardless of the
        Retina scale factor (mss monitor size and pyautogui clicks are both in points).
        """
        px = round(x * (self._width - 1))
        py = round(y * (self._height - 1))
        return px, py

    def act(
        self,
        action: Action,
        *,
        frame_width: int | None = None,
        frame_height: int | None = None,
    ) -> ActionResult:
        typ = action.type
        if typ == "done":
            return ActionResult(True, {"reason": action.get("reason")})
        if typ == "wait":
            ms = max(0, min(int(action.get("ms", 0)), 10_000))
            time.sleep(ms / 1000.0)
            return ActionResult(True, {"ms": ms})

        pag = self._input()
        if typ == "tap":
            x, y = normalised_xy(action)
            px, py = self._to_input_coords(x, y)
            button = str(action.get("button", "left"))
            pag.click(px, py, button=button)
            return ActionResult(True, {"pixel": [px, py]})
        if typ == "type_text":
            pag.write(str(action.get("text", "")), interval=0.02)
            return ActionResult(True)
        if typ == "key":
            name = str(action.get("name", ""))
            if "+" in name:
                parts = [p.strip().lower() for p in name.split("+") if p.strip()]
                pag.hotkey(*parts)
            else:
                pag.press(name.lower())
            return ActionResult(True, {"key": name})
        if typ == "scroll":
            x, y = normalised_xy(action)
            px, py = self._to_input_coords(x, y)
            pag.moveTo(px, py)
            pag.scroll(int(action.get("clicks", 0)))
            return ActionResult(True, {"clicks": action.get("clicks")})
        return ActionResult(False, error=f"unsupported {typ}")

    def close(self) -> None:
        return

