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
    from optimus.actions import Action
    from optimus.adapters.fake import _minimal_png

    raw = _minimal_png()
    out = annotate_frame(raw, Action("tap", {"x": 0.5, "y": 0.5}))
    assert out != raw
    assert out[:8] == b"\x89PNG\r\n\x1a\n"

def test_click_alias_maps_to_tap() -> None:
    assert parse_action({"type": "click", "x": 0.1, "y": 0.2}).type == "tap"


@pytest.mark.parametrize(
    "obj",
    [
        {"type": "tap", "x": 640, "y": 300},  # pixels, not normalised
        {"type": "tap", "x": "abc", "y": 0.5},
        {"type": "tap", "x": float("nan"), "y": 0.5},
        {"type": "tap", "x": 0.5},
        {"type": "key", "name": ""},
        {"type": "scroll", "clicks": "lots"},
    ],
)
def test_parse_rejects_bad_values(obj) -> None:
    with pytest.raises(ActionParseError):
        parse_action(obj)


def test_wait_and_scroll_are_capped() -> None:
    assert parse_action({"type": "wait", "ms": 999_999}).get("ms") == 10_000
    assert parse_action({"type": "scroll", "clicks": -500}).get("clicks") == -50
