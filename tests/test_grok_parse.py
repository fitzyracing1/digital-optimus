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