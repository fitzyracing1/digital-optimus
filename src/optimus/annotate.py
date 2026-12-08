# Copyright (c) 2026 Joshua Almeida
"""Draw planned actions on screenshots for dry-run review."""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from .actions import Action


def _action_point(action: Action) -> tuple[float, float] | None:
    if action.type in ("tap", "scroll"):
        from .actions import normalised_xy

        return normalised_xy(action)
    return None


def _label_font(width: int):
    size = max(12, width // 45)
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:  # pragma: no cover
        return ImageFont.load_default()


def annotate_frame(png_bytes: bytes, action: Action, label_prefix: str = "DRY-RUN would") -> bytes:
    """Return PNG bytes with a marker at the target point (if any) and an action label."""
    from .actions import describe_action

    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    font = _label_font(img.width)
    point = _action_point(action)
    if point is not None:
        x, y = point
        px = int(x * (img.width - 1))
        py = int(y * (img.height - 1))
        r = max(8, min(img.width, img.height) // 40)
        draw.ellipse((px - r, py - r, px + r, py + r), outline=(255, 60, 60, 255), width=3)
        draw.line((px - r * 2, py, px + r * 2, py), fill=(255, 60, 60, 255), width=2)
        draw.line((px, py - r * 2, px, py + r * 2), fill=(255, 60, 60, 255), width=2)

    label = f"{label_prefix}: {describe_action(action)}".strip(": ")
    try:
        box = draw.textbbox((0, 0), label, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
    except (AttributeError, ValueError):  # pragma: no cover - very old Pillow
        tw, th = len(label) * 6, 11
    pad = max(4, img.width // 150)
    draw.rectangle((0, 0, min(img.width, tw + 2 * pad), th + 2 * pad), fill=(0, 0, 0, 200))
    draw.text((pad, pad), label, fill=(255, 255, 255, 255), font=font)

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def save_annotated(
    path: Path, png_bytes: bytes, action: Action, label_prefix: str = "DRY-RUN would"
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(annotate_frame(png_bytes, action, label_prefix))
    return path
