# Copyright (c) 2026 Joshua Almeida

from __future__ import annotations

import pytest

from optimus.vision.grok import _extract_json


def test_extract_json_strips_fences() -> None:
    text = '```json\n{"reasoning":"hi","action":{"type":"done"},"done":true}\n```'
    data = _extract_json(text)
    assert data["done"] is True


def test_grok_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    from optimus.vision.grok import GrokVisionModel

    with pytest.raises(ValueError, match="XAI_API_KEY"):
        GrokVisionModel()

def test_extract_json_with_surrounding_prose() -> None:
    text = 'Here is my choice:\n```json\n{"reasoning":"x","action":{"type":"key","name":"enter"}}\n```\nDone.'
    data = _extract_json(text)
    assert data["action"]["name"] == "enter"


def test_extract_json_rejects_non_object() -> None:
    import json

    with pytest.raises(json.JSONDecodeError):
        _extract_json("[1, 2]")
