# Copyright (c) 2026 Joshua Almeida
"""Record/export path and the collect-only guard, through the loop with fakes."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from offswitch import OffSwitch

from optimus import cli
from optimus.actions import Action, ActionParseError, parse_action
from optimus.adapters.fake import FakeScreenAdapter
from optimus.guard import CollectOnlyGuard
from optimus.log import StepLog
from optimus.loop import OptimusLoop, RunConfig
from optimus.results import ResultsRecorder
from optimus.vision.base import ModelDecision
from optimus.vision.fake import FakeVisionModel

JOB_FIELDS = ("title", "company", "location", "salary", "url", "date_posted")


def _switch(tmp_path: Path) -> OffSwitch:
    return OffSwitch(kill_file=str(tmp_path / ".offswitch" / "KILLED"), audit_log=None)


def _log_rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _job(title: str, company: str) -> Action:
    return Action("record", {"data": {
        "title": title, "company": company, "location": "Boston, MA",
        "salary": "$120k", "url": "https://example.com/job/1", "date_posted": "2 days ago",
    }})


# --- record parsing -------------------------------------------------------


def test_record_and_note_alias_parse() -> None:
    a = parse_action({"type": "record", "data": {"title": "Engineer"}})
    assert a.type == "record" and a.get("data") == {"title": "Engineer"}
    assert parse_action({"type": "note", "data": {"fact": "x"}}).type == "record"
    with pytest.raises(ActionParseError):
        parse_action({"type": "record", "data": {}})
    with pytest.raises(ActionParseError):
        parse_action({"type": "record"})


# --- results recorder -----------------------------------------------------


def test_results_export_json_and_csv(tmp_path: Path) -> None:
    rec = ResultsRecorder(tmp_path, JOB_FIELDS)
    assert rec.record({"title": "A", "company": "X", "extra": 1}, step=1)
    assert not rec.record({"company": "X", "title": "A", "extra": 1}, step=2)  # duplicate
    assert rec.record({"title": "B", "company": "Y"}, step=3)
    json_path, csv_path = rec.export()
    rows = json.loads(json_path.read_text())
    assert [r["title"] for r in rows] == ["A", "B"]
    with csv_path.open(newline="") as fp:
        reader = csv.DictReader(fp)
        assert reader.fieldnames == [*JOB_FIELDS, "extra"]
        assert [r["company"] for r in reader] == ["X", "Y"]
    lines = (tmp_path / "results.jsonl").read_text().splitlines()
    assert len(lines) == 2  # append-only, duplicate not written


# --- loop: record in dry-run ---------------------------------------------


def test_loop_records_findings_in_dry_run_without_input(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel([
        ModelDecision("first listing", _job("Engineer", "Acme")),
        ModelDecision("second listing", _job("Nurse", "General Hospital")),
        ModelDecision("done", Action("done", {"reason": "collected"}), done=True),
    ])
    log_path = tmp_path / "log.jsonl"
    log = StepLog(log_path)
    run_dir = tmp_path / "run"
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    reason = loop.run(RunConfig(
        goal="find jobs", max_steps=5, step_delay_s=0, dry_run=True, run_dir=run_dir,
        seed="find-jobs", collect_only=True, output_fields=JOB_FIELDS,
    ))
    log.close()
    assert reason == "collected"
    assert adapter.act_calls == []
    rows = json.loads((run_dir / "results.json").read_text())
    assert [r["title"] for r in rows] == ["Engineer", "Nurse"]
    assert (run_dir / "results.csv").is_file()
    statuses = [r["status"] for r in _log_rows(log_path)]
    assert statuses == ["recorded", "recorded", "done"]
    assert all(r["seed"] == "find-jobs" for r in _log_rows(log_path))


def test_loop_stops_when_max_results_reached(tmp_path: Path) -> None:
    model = FakeVisionModel([
        ModelDecision("a", _job("A", "X")),
        ModelDecision("b", _job("B", "Y")),
        ModelDecision("c", _job("C", "Z")),
    ])
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(adapter=FakeScreenAdapter(), model=model, log=log, switch=_switch(tmp_path))
    reason = loop.run(RunConfig(
        goal="g", max_steps=10, step_delay_s=0, dry_run=True, run_dir=tmp_path / "run",
        output_fields=JOB_FIELDS, max_results=2,
    ))
    log.close()
    assert reason == "collected 2 results"
    assert len(json.loads((tmp_path / "run" / "results.json").read_text())) == 2


# --- collect-only guard ---------------------------------------------------


@pytest.mark.parametrize(
    ("action", "reasoning", "target"),
    [
        ({"type": "tap", "x": 0.5, "y": 0.5}, "click the Easy Apply button", None),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "open it", "Apply now"),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "submit the application", None),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "click Sign in", None),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "log in to see more", None),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "message the recruiter", None),
        ({"type": "type_text", "text": "me@example.com"}, "type email", None),
        ({"type": "key", "name": "enter"}, "submit form", None),
    ],
)
def test_guard_refuses_apply_submit_signin(action, reasoning, target) -> None:
    assert CollectOnlyGuard().check(parse_action(action), reasoning, target) is not None


@pytest.mark.parametrize(
    ("action", "reasoning", "target"),
    [
        ({"type": "tap", "x": 0.5, "y": 0.5}, "click the job title to read details", "Senior Engineer"),
        ({"type": "tap", "x": 0.5, "y": 0.5}, "apply the remote filter", "Remote checkbox"),
        ({"type": "type_text", "text": "python developer"}, "type the search query", "search box"),
        ({"type": "key", "name": "enter"}, "submit the search", "search"),
        ({"type": "scroll", "clicks": -3}, "scroll past the Apply button", None),
        ({"type": "record", "data": {"title": "Apply now listed"}}, "record", None),
    ],
)
def test_guard_allows_collecting(action, reasoning, target) -> None:
    assert CollectOnlyGuard().check(parse_action(action), reasoning, target) is None


def test_loop_refuses_apply_click_in_collect_only_seed(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel([
        ModelDecision("click the Apply button to apply", Action("tap", {"x": 0.8, "y": 0.2})),
        ModelDecision("read the listing", _job("Engineer", "Acme")),
        ModelDecision("done", Action("done", {"reason": "done"}), done=True),
    ])
    log_path = tmp_path / "log.jsonl"
    log = StepLog(log_path)
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    loop.run(RunConfig(
        goal="g", max_steps=5, step_delay_s=0, dry_run=False, run_dir=tmp_path / "run",
        seed="find-jobs", collect_only=True, output_fields=JOB_FIELDS,
    ))
    log.close()
    assert adapter.act_calls == [], "a refused apply click must never reach the input path"
    rows = _log_rows(log_path)
    assert rows[0]["status"] == "refused"
    assert "apply" in rows[0]["error"].lower()
    assert rows[1]["status"] == "recorded"
    # the refusal is fed back to the model as a recent action
    assert any("REFUSED" in s for s in model.calls[1]["recent"])


def test_loop_uses_target_label_for_guard(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel([
        ModelDecision("click the blue button", Action("tap", {"x": 0.8, "y": 0.2}), target="Easy Apply"),
        ModelDecision("done", Action("done"), done=True),
    ])
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    loop.run(RunConfig(goal="g", max_steps=3, step_delay_s=0, dry_run=False, run_dir=tmp_path / "r",
                       collect_only=True))
    log.close()
    assert adapter.act_calls == []


def test_without_collect_only_no_guard(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel([
        ModelDecision("click apply", Action("tap", {"x": 0.8, "y": 0.2})),
        ModelDecision("done", Action("done"), done=True),
    ])
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    loop.run(RunConfig(goal="g", max_steps=3, step_delay_s=0, dry_run=False, run_dir=tmp_path / "r"))
    log.close()
    assert len(adapter.act_calls) == 1


def test_three_refusals_stop_the_run(tmp_path: Path) -> None:
    adapter = FakeScreenAdapter()
    model = FakeVisionModel([
        ModelDecision("click Apply", Action("tap", {"x": 0.8, "y": 0.2})) for _ in range(5)
    ])
    log = StepLog(tmp_path / "log.jsonl")
    loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=_switch(tmp_path))
    reason = loop.run(RunConfig(goal="g", max_steps=5, step_delay_s=0, dry_run=False,
                                run_dir=tmp_path / "r", collect_only=True))
    log.close()
    assert reason == "too many refused actions"
    assert adapter.act_calls == []
    assert len(model.calls) == 3


# --- CLI ------------------------------------------------------------------


def test_cli_run_seed_builds_collect_only_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    seen: dict = {}

    class FakeAdapter:
        def close(self):
            pass

    class FakeLoop:
        def __init__(self, **kw):
            pass

        def run(self, config):
            seen["config"] = config
            return "done"

    monkeypatch.setattr(cli, "DesktopScreenAdapter", FakeAdapter)
    monkeypatch.setattr(cli, "GrokVisionModel", lambda model=None: object())
    monkeypatch.setattr(cli, "OptimusLoop", FakeLoop)
    seeds_dir = Path(__file__).resolve().parents[1] / "seeds"
    rc = cli.main([
        "run", "--seed", "find-jobs", "--param", "role=nurse", "--param", "location=Boston",
        "--seeds-dir", str(seeds_dir), "--run-dir", str(tmp_path / "run"),
    ])
    assert rc == 0
    cfg = seen["config"]
    assert cfg.dry_run is True
    assert cfg.collect_only is True
    assert cfg.seed == "find-jobs"
    assert cfg.max_steps == 40  # from the seed's limits
    assert '"nurse" jobs in "Boston"' in cfg.goal
    assert "Never click Apply" in cfg.goal


def test_cli_run_requires_goal_or_seed(capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit):
        cli.main(["run"])
    with pytest.raises(SystemExit):
        cli.main(["run", "--goal", "g", "--seed", "find-jobs"])
