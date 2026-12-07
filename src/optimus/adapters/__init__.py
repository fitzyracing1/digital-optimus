# Copyright (c) 2026 Joshua Almeida
"""Screen adapters: observe the display and execute desktop actions."""

from .base import CapturedFrame, ScreenAdapter
from .fake import FakeScreenAdapter

__all__ = ["CapturedFrame", "FakeScreenAdapter", "ScreenAdapter"]