# Copyright (c) 2026 Joshua Almeida
"""Seeds: ready-made, parameterised goals the loop can run.

Layout follows universal-ai (github.com/fitzyracing1/universal-ai): one folder per
seed under ``seeds/``, holding a ``seed.toml`` (or ``seed.json``) with
``schema_version``, ``id``, ``name``, ``version``, ``capabilities`` and
``permissions``, and ``${param}`` placeholders that are filled in at run time.

Unlike universal-ai, a seed here never runs by itself. It only becomes a goal for
``optimus run --seed``, so dry-run, offswitch and the action log apply as usual.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
SEED_FILES = ("seed.toml", "seed.json")
PARAM_TYPES = {"str": str, "int": int, "float": float, "bool": bool}
_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class SeedError(ValueError):
    """A seed file is missing, malformed, or was given bad parameters."""


@dataclass(frozen=True)
class SeedParam:
    name: str
    type: str = "str"
    default: Any = None
    description: str = ""
    required: bool = False

    def coerce(self, raw: Any) -> Any:
        if self.type == "bool" and isinstance(raw, str):
            low = raw.strip().lower()
            if low in ("1", "true", "yes", "on"):
                return True
            if low in ("0", "false", "no", "off"):
                return False
            raise SeedError(f"param {self.name!r} must be true or false, got {raw!r}")
        try:
            return PARAM_TYPES[self.type](raw)
        except (TypeError, ValueError):
            raise SeedError(f"param {self.name!r} must be {self.type}, got {raw!r}") from None


@dataclass(frozen=True)
class Seed:
    slug: str
    id: str
    name: str
    version: str
    description: str
    goal: str
    params: dict[str, SeedParam]
    start_url: str | None = None
    start_app: str | None = None
    max_steps: int = 25
    step_delay_s: float = 1.0
    output_fields: tuple[str, ...] = ()
    max_results: int | None = None
    collect_only: bool = False
    stop_rules: tuple[str, ...] = ()
    blocked_terms: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    path: Path | None = field(default=None, compare=False)

    def resolve_params(self, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
        overrides = dict(overrides or {})
        unknown = sorted(set(overrides) - set(self.params))
        if unknown:
            raise SeedError(
                f"seed {self.slug!r} has no param(s) {', '.join(unknown)}; "
                f"known: {', '.join(sorted(self.params)) or '(none)'}"
            )
        values: dict[str, Any] = {}
        for name, p in self.params.items():
            if name in overrides:
                values[name] = p.coerce(overrides[name])
            elif p.default is not None:
                values[name] = p.coerce(p.default)
            elif p.required:
                raise SeedError(f"seed {self.slug!r} needs --param {name}=...")
            else:
                values[name] = ""
        return values

    def render(self, overrides: Mapping[str, Any] | None = None) -> RenderedSeed:
        values = self.resolve_params(overrides)
        goal = substitute(self.goal, values)
        start_url = substitute(self.start_url, values) if self.start_url else None
        start_app = substitute(self.start_app, values) if self.start_app else None
        max_results = self.max_results
        if "count" in values and isinstance(values["count"], int) and values["count"] > 0:
            max_results = values["count"]
        return RenderedSeed(
            seed=self,
            params=values,
            goal=goal,
            start_url=start_url,
            start_app=start_app,
            max_results=max_results,
        )


@dataclass(frozen=True)
class RenderedSeed:
    seed: Seed
    params: dict[str, Any]
    goal: str
    start_url: str | None
    start_app: str | None
    max_results: int | None

    def full_goal(self) -> str:
        """Goal text for the model: the goal plus start point, output spec and stop rules."""
        s = self.seed
        parts = [self.goal.strip()]
        if self.start_url:
            parts.append(f"Start at this URL in the web browser: {self.start_url}")
        if self.start_app:
            parts.append(f"Start in this app: {self.start_app}")
        if s.output_fields:
            limit = f" Stop after {self.max_results} results." if self.max_results else ""
            parts.append(
                "Record each finding with a `record` action whose `data` object has these "
                f"fields when shown: {', '.join(s.output_fields)}.{limit}"
            )
        if s.stop_rules:
            parts.append("Hard rules:\n" + "\n".join(f"- {r}" for r in s.stop_rules))
        if s.collect_only:
            parts.append(
                "This seed is COLLECT ONLY. For every tap, include a `target` field naming the "
                "button or link you are clicking. Clicks or typing aimed at applying, submitting, "
                "signing in, signing up, or messaging anyone will be refused."
            )
        return "\n\n".join(parts)


def substitute(template: str, values: Mapping[str, Any]) -> str:
    """Replace ``${name}`` placeholders. Unknown placeholders are an error."""

    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values:
            raise SeedError(f"template uses ${{{key}}} but the seed has no param {key!r}")
        return str(values[key])

    return _PLACEHOLDER.sub(repl, template)


def _as_str_tuple(value: Any, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SeedError(f"{where} must be a list of strings")
    return tuple(value)


def parse_seed(data: Mapping[str, Any], slug: str, path: Path | None = None) -> Seed:
    where = str(path or slug)
    if not isinstance(data, Mapping):
        raise SeedError(f"{where}: seed must be a table/object")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise SeedError(f"{where}: schema_version must be {SCHEMA_VERSION}")
    for key in ("id", "name", "goal"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise SeedError(f"{where}: missing or empty {key!r}")
    if not _SLUG.match(slug):
        raise SeedError(f"{where}: folder name {slug!r} must be lowercase letters, digits and dashes")

    params: dict[str, SeedParam] = {}
    raw_params = data.get("params") or {}
    if not isinstance(raw_params, Mapping):
        raise SeedError(f"{where}: params must be a table")
    for pname, spec in raw_params.items():
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", pname):
            raise SeedError(f"{where}: bad param name {pname!r}")
        if not isinstance(spec, Mapping):
            raise SeedError(f"{where}: params.{pname} must be a table")
        ptype = spec.get("type", "str")
        if ptype not in PARAM_TYPES:
            raise SeedError(f"{where}: params.{pname}.type must be one of {sorted(PARAM_TYPES)}")
        p = SeedParam(
            name=pname,
            type=ptype,
            default=spec.get("default"),
            description=str(spec.get("description", "")),
            required=bool(spec.get("required", False)),
        )
        if p.default is not None:
            p.coerce(p.default)  # validate the default's type now
        params[pname] = p

    start = data.get("start") or {}
    limits = data.get("limits") or {}
    output = data.get("output") or {}
    stop = data.get("stop") or {}
    for name, tbl in (("start", start), ("limits", limits), ("output", output), ("stop", stop)):
        if not isinstance(tbl, Mapping):
            raise SeedError(f"{where}: {name} must be a table")

    max_steps = limits.get("max_steps", 25)
    delay = limits.get("step_delay_s", 1.0)
    if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 1:
        raise SeedError(f"{where}: limits.max_steps must be a positive integer")
    if not isinstance(delay, (int, float)) or isinstance(delay, bool) or delay < 0:
        raise SeedError(f"{where}: limits.step_delay_s must be >= 0")
    max_results = output.get("max_results")
    if max_results is not None and (not isinstance(max_results, int) or max_results < 1):
        raise SeedError(f"{where}: output.max_results must be a positive integer")

    seed = Seed(
        slug=slug,
        id=data["id"].strip(),
        name=data["name"].strip(),
        version=str(data.get("version", "0.1.0")),
        description=str(data.get("description", "")).strip(),
        goal=data["goal"],
        params=params,
        start_url=start.get("url"),
        start_app=start.get("app"),
        max_steps=max_steps,
        step_delay_s=float(delay),
        output_fields=_as_str_tuple(output.get("fields"), f"{where}: output.fields"),
        max_results=max_results,
        collect_only=bool(stop.get("collect_only", False)),
        stop_rules=_as_str_tuple(stop.get("rules"), f"{where}: stop.rules"),
        blocked_terms=_as_str_tuple(stop.get("blocked_terms"), f"{where}: stop.blocked_terms"),
        capabilities=_as_str_tuple(data.get("capabilities"), f"{where}: capabilities"),
        permissions=_as_str_tuple(data.get("permissions"), f"{where}: permissions"),
        path=path,
    )
    # Every placeholder must resolve against declared params.
    names = {n: "" for n in params}
    for text in (seed.goal, seed.start_url or "", seed.start_app or ""):
        substitute(text, names)
    return seed


def load_seed_file(path: str | Path) -> Seed:
    path = Path(path)
    try:
        if path.suffix == ".toml":
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        elif path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise SeedError(f"{path}: seed files must be .toml or .json")
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as exc:
        raise SeedError(f"{path}: {exc}") from exc
    return parse_seed(data, path.parent.name, path)


def default_seed_dirs() -> list[Path]:
    """Where seeds are looked up: ./seeds, then the seeds that ship with the package."""
    here = Path(__file__).resolve().parent
    dirs = [Path.cwd() / "seeds", here / "_seeds", here.parent.parent / "seeds"]
    out: list[Path] = []
    for d in dirs:
        if d.is_dir() and d.resolve() not in [o.resolve() for o in out]:
            out.append(d)
    return out


def discover(dirs: list[Path] | None = None) -> dict[str, Seed]:
    """Load every seed folder. Earlier dirs win when two share a name."""
    seeds: dict[str, Seed] = {}
    for d in dirs if dirs is not None else default_seed_dirs():
        for folder in sorted(p for p in Path(d).iterdir() if p.is_dir()):
            for fname in SEED_FILES:
                f = folder / fname
                if f.is_file():
                    seed = load_seed_file(f)
                    seeds.setdefault(seed.slug, seed)
                    break
    return seeds


def find_seed(name: str, dirs: list[Path] | None = None) -> Seed:
    """Look a seed up by folder name or by id, or load it from a path to a seed file."""
    p = Path(name)
    if p.suffix in (".toml", ".json") and p.is_file():
        return load_seed_file(p)
    seeds = discover(dirs)
    if name in seeds:
        return seeds[name]
    for s in seeds.values():
        if s.id == name:
            return s
    raise SeedError(f"no seed named {name!r}; try `optimus seeds list`")


def parse_param_args(pairs: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise SeedError(f"--param expects key=value, got {pair!r}")
        key, value = pair.split("=", 1)
        key = key.strip()
        if not key:
            raise SeedError(f"--param expects key=value, got {pair!r}")
        out[key] = value
    return out
