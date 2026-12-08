# Copyright (c) 2026 Joshua Almeida

from __future__ import annotations

import json
from pathlib import Path

import pytest

from optimus import cli
from optimus.seeds import SeedError, discover, find_seed, load_seed_file, parse_param_args

REPO_SEEDS = Path(__file__).resolve().parents[1] / "seeds"


def test_bundled_seeds_load_and_validate() -> None:
    seeds = discover([REPO_SEEDS])
    assert {"find-jobs", "company-careers", "remote-jobs", "web-research", "price-check"} <= set(seeds)
    for name in ("find-jobs", "company-careers", "remote-jobs"):
        seed = seeds[name]
        assert seed.collect_only, f"{name} must be collect-only"
        rules = " ".join(seed.stop_rules).lower()
        for phrase in ("apply", "sign in", "personal information", "recruiter"):
            assert phrase in rules, f"{name} stop rules must mention {phrase!r}"
    assert seeds["find-jobs"].output_fields == (
        "title", "company", "location", "salary", "url", "date_posted"
    )
    assert seeds["find-jobs"].id == "org.digitaloptimus.find-jobs"


def test_param_substitution_defaults_and_overrides() -> None:
    seed = find_seed("find-jobs", [REPO_SEEDS])
    r = seed.render()
    assert "software engineer" in r.goal and "remote" in r.goal
    assert r.start_url == "https://www.linkedin.com/jobs/"
    assert r.max_results == 10

    r = seed.render({"role": "nurse", "location": "Boston", "count": "5"})
    assert 'search LinkedIn Jobs for "nurse" jobs in "Boston"' in r.goal
    assert r.max_results == 5
    full = r.full_goal()
    assert "COLLECT ONLY" in full and "Never click Apply" in full


def test_required_params_and_unknown_params() -> None:
    seed = find_seed("company-careers", [REPO_SEEDS])
    with pytest.raises(SeedError, match="needs --param company"):
        seed.render()
    with pytest.raises(SeedError, match="no param"):
        seed.render({"company": "Acme", "careers_url": "https://acme.example/jobs", "colour": "red"})
    r = seed.render({"company": "Acme", "careers_url": "https://acme.example/jobs"})
    assert "careers page of Acme" in r.goal
    with pytest.raises(SeedError, match="must be int"):
        seed.render({"company": "Acme", "careers_url": "x", "count": "many"})


def test_parse_param_args() -> None:
    assert parse_param_args(["a=1", "b=x=y"]) == {"a": "1", "b": "x=y"}
    with pytest.raises(SeedError):
        parse_param_args(["novalue"])


def _write_seed(folder: Path, body: str, fname: str = "seed.toml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / fname
    p.write_text(body, encoding="utf-8")
    return p


def test_invalid_seeds_are_rejected(tmp_path: Path) -> None:
    bad_schema = _write_seed(tmp_path / "a", 'schema_version = 2\nid="x"\nname="x"\ngoal="g"\n')
    with pytest.raises(SeedError, match="schema_version"):
        load_seed_file(bad_schema)

    no_goal = _write_seed(tmp_path / "b", 'schema_version = 1\nid="x"\nname="x"\n')
    with pytest.raises(SeedError, match="goal"):
        load_seed_file(no_goal)

    unknown_placeholder = _write_seed(
        tmp_path / "c", 'schema_version = 1\nid="x"\nname="x"\ngoal="do ${missing}"\n'
    )
    with pytest.raises(SeedError, match="missing"):
        load_seed_file(unknown_placeholder)

    bad_type = _write_seed(
        tmp_path / "d",
        'schema_version = 1\nid="x"\nname="x"\ngoal="g"\n[params.n]\ntype="number"\n',
    )
    with pytest.raises(SeedError, match="type"):
        load_seed_file(bad_type)


def test_json_seed_like_universal_ai(tmp_path: Path) -> None:
    body = json.dumps({
        "schema_version": 1,
        "id": "org.digitaloptimus.example",
        "name": "Example",
        "version": "0.1.0",
        "goal": "Look at ${thing}",
        "params": {"thing": {"type": "str", "default": "the screen"}},
    })
    p = _write_seed(tmp_path / "example", body, "seed.json")
    seed = load_seed_file(p)
    assert seed.render().goal == "Look at the screen"


def test_cli_seeds_list_and_show(capsys: pytest.CaptureFixture) -> None:
    assert cli.main(["seeds", "list", "--seeds-dir", str(REPO_SEEDS)]) == 0
    out = capsys.readouterr().out
    for name in ("find-jobs", "company-careers", "remote-jobs", "web-research", "price-check"):
        assert name in out
    assert "[collect only]" in out

    assert cli.main(["seeds", "show", "find-jobs", "--seeds-dir", str(REPO_SEEDS)]) == 0
    out = capsys.readouterr().out
    assert "org.digitaloptimus.find-jobs" in out
    assert "Never click Apply" in out
    assert "location" in out

    assert cli.main(["seeds", "show", "nope", "--seeds-dir", str(REPO_SEEDS)]) == cli.EXIT_ERROR
