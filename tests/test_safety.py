# Copyright (c) 2026 Joshua Almeida
"""Safety tests: dry-run never sends input, offswitch is checked every step,
live mode needs an interactive confirmation."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import ClassVar

import pytest
from offswitch import OffSwitch

from optimus import cli
from optimus.actions import Action
from optimus.adapters import desktop
from optimus.adapters.fake import FakeScreenAdapter
from optimus.log import StepLog
from optimus.loop import OptimusLoop, RunConfig
from optimus.vision.base import ModelDecision
from optimus.vision.fake import FakeVisionModel

INPUT_FUNCS = ("click", "write", "press", "hotkey", "scroll", "moveTo", "typewrite", "keyDown", "mouseDown")


class SpyPyAutoGUI:
    """Stands in for pyautogui and records every input call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.FAILSAFE = True
        self.PAUSE = 0

    def __getattr__(self, name: str):
        if name in INPUT_FUNCS:
            def record(*a, **k):
                self.calls.append((name, a, k))
            return record
        raise AttributeError(name)


@pytest.fixture
def spy_input(monkeypatch: pytest.MonkeyPatch) -> SpyPyAutoGUI:
    spy = SpyPyAutoGUI()
    monkeypatch.setitem(sys.modules, "pyautogui", spy)
    return spy


def _switch(tmp_path: Path) -> OffSwitch:
    return OffSwitch(kill_file=str(tmp_path / ".offswitch" / "KILLED"), audit_log=None)


def _decisions() -> list[ModelDecision]:
    return [
        ModelDecision("tap the button", Action("tap", {"x": 0.25, "y": 0.75})),
        ModelDecision("type hello", Action("type_text", {"text": "hello"})),
        ModelDecision("press enter", Action("key", {"name": "enter"})),
        ModelDecision("scroll down", Action("scroll", {"clicks": -3})),
        ModelDecision("wait", Action("wait", {"ms": 10})),
        ModelDecision("finish", Action("done", {"reason": "done"}), done=True),
    ]


class _FakeMSS:
    monitors: ClassVar[list[dict]] = [
        {"left": 0, "top": 0, "width": 1920, "height": 1080},
        {"left": 0, "top": 0, "width": 1920, "height": 1080},
    ]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _stub_desktop_adapter(monkeypatch: pytest.MonkeyPatch) -> desktop.DesktopScreenAdapter:
    """Real DesktopScreenAdapter built through __init__, with mss and capture stubbed."""
    monkeypatch.setattr(desktop, "_open_mss", lambda: _FakeMSS())
    adapter = desktop.DesktopScreenAdapter()
    monkeypatch.setattr(adapter, "capture", FakeScreenAdapter().capture)
    return adapter


def _read_log(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_dry_run_never_sends_input_through_desktop_adapter(
    tmp_path: Path, spy_input: SpyPyAutoGUI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use the real DesktopScreenAdapter with capture stubbed and pyautogui replaced by a spy."""
    adapter = _stub_desktop_adapter(monkeypatch)

    log_path = tmp_path / "actions.jsonl"
    log = StepLog(log_path)
    loop = OptimusLoop(adapter=adapter, model=FakeVisionModel(_decisions()), log=log, switch=_switch(tmp_path))
    reason = loop.run(RunConfig(goal="g", max_steps=10, step_delay_s=0, dry_run=True, run_dir=tmp_path / "f"))
    log.close()

    assert reason == "done"
    assert spy_input.calls == [], "dry-run must not call any pyautogui input function"
    assert adapter._pyautogui is None, "dry-run must not even load the input library"
    records = _read_log(log_path)
    assert len(records) == 6
    assert all(r["mode"] == "dry-run" and r["executed"] is False for r in records)
    assert (tmp_path / "f" / "step-001-annotated.png").is_file()


def test_live_mode_sends_input_only_after_checks(
    tmp_path: Path, spy_input: SpyPyAutoGUI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Control: the same harness in live mode does reach the input functions."""
    adapter = _stub_desktop_adapter(monkeypatch)

    log = StepLog(tmp_path / "actions.jsonl")
    loop = OptimusLoop(adapter=adapter, model=FakeVisionModel(_decisions()), log=log, switch=_switch(tmp_path))
    loop.run(RunConfig(goal="g", max_steps=10, step_delay_s=0, dry_run=False, run_dir=tmp_path / "f"))
    log.close()
    names = [c[0] for c in spy_input.calls]
    assert "click" in names and "write" in names and "hotkey" not in names
    assert "press" in names and "moveTo" in names and "scroll" in names
    click = next(c for c in spy_input.calls if c[0] == "click")
    assert click[1][:2] == (round(0.25 * 1919), round(0.75 * 1079))


class KillingModel(FakeVisionModel):
    """Engages the kill file while the model is 'thinking'."""

    def __init__(self, kill_file: Path, decisions):
        super().__init__(decisions)
        self.kill_file = kill_file

    def decide(self, **kw):
        self.kill_file.parent.mkdir(parents=True, exist_ok=True)
        self.kill_file.write_text("killed")
        return super().decide(**kw)


def test_kill_during_model_call_blocks_live_act(tmp_path: Path) -> None:
    kill = tmp_path / ".offswitch" / "KILLED"
    adapter = FakeScreenAdapter()
    model = KillingModel(kill, [ModelDecision("tap", Action("tap", {"x": 0.5, "y": 0.5}))])
    log_path = tmp_path / "log.jsonl"
    log = StepLog(log_path)
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    reason = loop.run(RunConfig(goal="g", max_steps=3, step_delay_s=0, dry_run=False, run_dir=tmp_path))
    log.close()
    assert reason == "kill switch"
    assert adapter.act_calls == []
    records = _read_log(log_path)
    assert records[-1]["status"] == "killed"
    assert records[-1]["executed"] is False


def test_offswitch_checked_at_start_of_every_step(tmp_path: Path) -> None:
    class CountingSwitch(OffSwitch):
        checks = 0

        def check(self) -> None:
            type(self).checks += 1
            super().check()

    adapter = FakeScreenAdapter()
    model = FakeVisionModel(_decisions()[:3])
    log = StepLog(tmp_path / "log.jsonl")
    switch = CountingSwitch(kill_file=str(tmp_path / "KILLED"), audit_log=None)
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=switch)
    loop.run(RunConfig(goal="g", max_steps=3, step_delay_s=0, dry_run=True, run_dir=tmp_path))
    log.close()
    # 3 steps that each propose an action: start-of-step check + pre-act check each.
    assert CountingSwitch.checks >= 3
    assert adapter.capture_count == 3


def test_kill_between_steps_stops_before_next_capture(tmp_path: Path) -> None:
    kill = tmp_path / ".offswitch" / "KILLED"

    class KillAfterFirstCapture(FakeScreenAdapter):
        def capture(self):
            frame = super().capture()
            if self.capture_count == 1:
                kill.parent.mkdir(parents=True, exist_ok=True)
                kill.write_text("killed")
            return frame

    adapter = KillAfterFirstCapture()
    log_path = tmp_path / "log.jsonl"
    log = StepLog(log_path)
    loop = OptimusLoop(
        adapter=adapter,
        model=FakeVisionModel(_decisions()),
        log=log,
        switch=_switch(tmp_path),
    )
    reason = loop.run(RunConfig(goal="g", max_steps=5, step_delay_s=0, dry_run=False, run_dir=tmp_path))
    log.close()
    assert reason == "kill switch"
    assert adapter.capture_count == 1
    assert adapter.act_calls == []


def test_live_refuses_without_tty(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("YES\n"))
    assert cli._confirm_live() is False


def test_cli_live_piped_yes_does_not_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO("YES\n"))

    def boom(*a, **k):
        raise AssertionError("desktop adapter must not be created when live is unconfirmed")

    monkeypatch.setattr(cli, "DesktopScreenAdapter", boom)
    assert cli.main(["run", "--goal", "g", "--live"]) == cli.EXIT_NOT_CONFIRMED


def test_cli_killed_exits_cleanly(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OFFSWITCH_KILL", "1")
    assert cli.main(["run", "--goal", "g"]) == cli.EXIT_KILLED
