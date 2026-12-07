# Copyright (c) 2026 Joshua Almeida

from __future__ import annotations

import json
from pathlib import Path

import pytest
from offswitch import KilledError, OffSwitch

from optimus.actions import Action
from optimus.adapters.fake import FakeScreenAdapter
from optimus.loop import OptimusLoop, RunConfig
from optimus.log import StepLog
from optimus.vision.base import ModelDecision
from optimus.vision.fake import FakeVisionModel


def test_dry_run_never_calls_act(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel(
        [
            ModelDecision("tap the center", Action("tap", {"x": 0.5, "y": 0.5})),
            ModelDecision("type hello", Action("type_text", {"text": "hello"})),
            ModelDecision("finish", Action("done", {"reason": "ok"}), done=True),
        ]
    )
    log_path = tmp_path / "actions.jsonl"
    log = StepLog(log_path)
    kill = tmp_path / ".offswitch" / "KILLED"
    loop = OptimusLoop(
        adapter=adapter, model=model, log=log, switch=OffSwitch(kill_file=str(kill), audit_log=None)
    )
    reason = loop.run(
        RunConfig(
            goal="test goal",
            max_steps=10,
            step_delay_s=0,
            dry_run=True,
            run_dir=tmp_path / "frames",
        )
    )
    log.close()

    assert reason == "ok"
    assert adapter.capture_count == 3
    assert adapter.act_calls == [], "dry-run must never call the adapter act() / input path"

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    last = json.loads(lines[-1])
    assert last["mode"] == "dry-run"
    assert last["executed"] is False
    assert last["goal"] == "test goal"
    assert (tmp_path / "frames" / "step-001-annotated.png").is_file()


def test_live_mode_calls_act(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel(
        [
            ModelDecision("tap", Action("tap", {"x": 0.1, "y": 0.2})),
            ModelDecision("done", Action("done", {"reason": "finished"}), done=True),
        ]
    )
    kill = tmp_path / ".offswitch" / "KILLED"
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(
        adapter=adapter, model=model, log=log, switch=OffSwitch(kill_file=str(kill), audit_log=None)
    )
    loop.run(
        RunConfig(goal="live test", max_steps=5, step_delay_s=0, dry_run=False, run_dir=tmp_path)
    )
    log.close()
    assert len(adapter.act_calls) == 1
    assert adapter.act_calls[0].type == "tap"


def test_offswitch_stops_before_act(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OFFSWITCH_KILL", "1")
    adapter = FakeScreenAdapter()
    model = FakeVisionModel(
        [ModelDecision("tap", Action("tap", {"x": 0.5, "y": 0.5}))]
    )
    kill = tmp_path / ".offswitch" / "KILLED"
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(
        adapter=adapter,
        model=model,
        log=log,
        switch=OffSwitch(kill_file=str(kill), audit_log=None),
    )

    reason = loop.run(
        RunConfig(goal="kill test", max_steps=5, step_delay_s=0, dry_run=False, run_dir=tmp_path)
    )
    log.close()
    assert reason == "kill switch"
    assert adapter.act_calls == []
    assert adapter.capture_count == 0


def test_switch_check_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OFFSWITCH_KILL", "1")
    switch = OffSwitch(kill_file=str(tmp_path / "KILLED"), audit_log=None)
    with pytest.raises(KilledError):
        switch.check()