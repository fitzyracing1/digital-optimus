# Copyright (c) 2026 Joshua Almeida
"""Draw planned actions on screenshots for dry-run review."""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from .actions import Action


def _action_point(action: Action) -> tuple[float, float] | None:
    if action.type in ("tap", "scroll"):
        from .actions import normalised_xy

        return normalised_xy(action)
    return None


def annotate_frame(png_bytes: bytes, action: Action) -> bytes:
    """Return PNG bytes with a marker at the target point, if any."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    point = _action_point(action)
    if point is not None:
        x, y = point
        px = int(x * (img.width - 1))
        py = int(y * (img.height - 1))
        draw = ImageDraw.Draw(img)
        r = max(8, min(img.width, img.height) // 40)
        draw.ellipse((px - r, py - r, px + r, py + r), outline=(255, 60, 60, 255), width=3)
        draw.line((px - r * 2, py, px + r * 2, py), fill=(255, 60, 60, 255), width=2)
        draw.line((px, py - r * 2, px, py + r * 2), fill=(255, 60, 60, 255), width=2)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def save_annotated(path: Path, png_bytes: bytes, action: Action) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(annotate_frame(png_bytes, action))
    return path