# Copyright (c) 2026 Joshua Almeida

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clear_offswitch_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OFFSWITCH_KILL", raising=False)


@pytest.fixture
def switch_path(tmp_path):
    """Isolated offswitch kill file per test."""
    return tmp_path / ".offswitch" / "KILLED"