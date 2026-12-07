# Copyright (c) 2026 Joshua Almeida

from __future__ import annotations

import pytest

from optimus.actions import ActionParseError, parse_action
from optimus.annotate import annotate_frame


def test_parse_tap() -> None:
    act = parse_action({"type": "tap", "x": 0.5, "y": 0.3})
    assert act.type == "tap"
    assert act.get("x") == 0.5


def test_parse_rejects_unknown() -> None:
    with pytest.raises(ActionParseError):
        parse_action({"type": "fly_to_moon"})


def test_annotate_adds_marker() -> None:
    from optimus.adapters.fake import _minimal_png
    from optimus.actions import Action

    raw = _minimal_png()
    out = annotate_frame(raw, Action("tap", {"x": 0.5, "y": 0.5}))
    assert out != raw
    assert out[:8] == b"\x89PNG\r\n\x1a\n"