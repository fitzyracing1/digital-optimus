# Copyright (c) 2026 Joshua Almeida
"""CLI entrypoint: optimus run --goal \"...\""""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from offswitch import KilledError, OffSwitch

from optimus.adapters.desktop import DesktopScreenAdapter
from optimus.log import StepLog
from optimus.loop import OptimusLoop, RunConfig
from optimus.seeds import RenderedSeed, SeedError, discover, find_seed, parse_param_args
from optimus.vision.grok import GrokVisionModel

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_CONFIRMED = 2
EXIT_KILLED = 3


def _confirm_live() -> bool:
    """Interactive confirmation for live mode. Refuses if stdin is not a terminal."""
    if not sys.stdin.isatty():
        print(
            "Live mode needs an interactive terminal to confirm (stdin is not a TTY). "
            "Refusing to send input.",
            file=sys.stderr,
        )
        return False
    print(
        "\n  LIVE mode will move your mouse and type on this computer.\n"
        "    Dry-run is the safe default. Type YES (all caps) to enable live input:\n"
    )
    try:
        answer = input("> ").strip()
    except EOFError:
        return False
    return answer == "YES"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="optimus",
        description="digital-optimus: desktop see-think-act agent (dry-run by default)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run the perception loop toward a goal")
    run.add_argument("--goal", default=None, help="What the agent should try to accomplish")
    run.add_argument("--seed", default=None, help="Run a seed by name (see `optimus seeds list`)")
    run.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Set a seed parameter (repeatable)",
    )
    run.add_argument(
        "--seeds-dir",
        type=Path,
        default=None,
        help="Folder of seed folders (default: ./seeds, then the bundled seeds)",
    )
    run.add_argument(
        "--live",
        action="store_true",
        help="Actually send mouse/keyboard input (needs an interactive terminal and typing YES)",
    )
    run.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="Stop after this many steps (default 10, or the seed's limits.max_steps)",
    )
    run.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Minimum seconds between steps (default 1.0)",
    )
    run.add_argument(
        "--log",
        type=Path,
        default=Path("optimus-runs/actions.jsonl"),
        help="Append-only JSONL step log path",
    )
    run.add_argument(
        "--run-dir",
        type=Path,
        default=None,
        help="Directory for screenshots (default: optimus-runs/<timestamp>)",
    )
    run.add_argument(
        "--model",
        default=None,
        help="Vision model name (default: grok-4.7 or OPTIMUS_MODEL)",
    )
    run.add_argument("-v", "--verbose", action="store_true", help="Debug logging")

    seeds = sub.add_parser("seeds", help="List or show seeds")
    seeds_sub = seeds.add_subparsers(dest="seeds_command", required=True)
    lst = seeds_sub.add_parser("list", help="List available seeds")
    show = seeds_sub.add_parser("show", help="Show one seed")
    show.add_argument("name", help="Seed name (folder), id, or path to a seed file")
    for sp in (lst, show):
        sp.add_argument("--seeds-dir", type=Path, default=None, help="Folder of seed folders")
    return parser


def _seed_dirs(seeds_dir: Path | None) -> list[Path] | None:
    return [seeds_dir] if seeds_dir else None


def _print_seed(seed) -> None:
    print(f"{seed.slug}: {seed.name} (v{seed.version})")
    print(f"  id: {seed.id}")
    if seed.description:
        print(f"  {seed.description}")
    print(f"  collect_only: {str(seed.collect_only).lower()}")
    print(f"  max_steps: {seed.max_steps}")
    try:
        rendered = seed.render({k: p.default for k, p in seed.params.items() if p.default is not None})
    except SeedError:
        rendered = None  # required params without defaults
    if seed.start_url:
        shown = rendered.start_url if rendered else seed.start_url
        print(f"  start url: {shown}")
    if seed.start_app:
        shown = rendered.start_app if rendered else seed.start_app
        print(f"  start app: {shown}")
    if seed.params:
        print("  params:")
        for p in seed.params.values():
            default = f" (default: {p.default})" if p.default is not None else (" (required)" if p.required else "")
            desc = f" - {p.description}" if p.description else ""
            print(f"    {p.name}: {p.type}{default}{desc}")
    if seed.output_fields:
        extra = f" (max {seed.max_results})" if seed.max_results else ""
        print(f"  output fields{extra}: {', '.join(seed.output_fields)}")
    print("  goal:")
    for line in seed.goal.strip().splitlines():
        print(f"    {line}")
    if seed.stop_rules:
        print("  stop rules:")
        for r in seed.stop_rules:
            print(f"    - {r}")


def _seeds_command(args) -> int:
    try:
        if args.seeds_command == "list":
            seeds = discover(_seed_dirs(args.seeds_dir))
            if not seeds:
                print("No seeds found.")
                return EXIT_OK
            width = max(len(s) for s in seeds)
            for slug in sorted(seeds):
                seed = seeds[slug]
                tag = " [collect only]" if seed.collect_only else ""
                print(f"{slug.ljust(width)}  {seed.description or seed.name}{tag}")
            return EXIT_OK
        seed = find_seed(args.name, _seed_dirs(args.seeds_dir))
    except SeedError as exc:
        print(exc, file=sys.stderr)
        return EXIT_ERROR
    _print_seed(seed)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    if args.command == "seeds":
        return _seeds_command(args)
    if args.command != "run":
        parser.error("unknown command")

    if bool(args.goal) == bool(args.seed):
        parser.error("give exactly one of --goal or --seed")
    if args.param and not args.seed:
        parser.error("--param only applies with --seed")

    rendered: RenderedSeed | None = None
    if args.seed:
        try:
            seed = find_seed(args.seed, _seed_dirs(args.seeds_dir))
            rendered = seed.render(parse_param_args(args.param))
        except SeedError as exc:
            print(exc, file=sys.stderr)
            return EXIT_ERROR
        goal = rendered.full_goal()
        seed_max_steps = seed.max_steps
    else:
        goal = args.goal
        seed_max_steps = 10

    max_steps = args.max_steps if args.max_steps is not None else seed_max_steps
    if max_steps < 1:
        parser.error("--max-steps must be at least 1")
    if args.delay < 0:
        parser.error("--delay must be >= 0")

    if rendered is not None:
        print(f"Seed: {rendered.seed.slug}  params: {rendered.params}")
        if rendered.seed.collect_only:
            print("Collect only: clicks/typing aimed at apply, submit, sign in or messaging are refused.")
        if rendered.start_url:
            print(f"Open this first in your browser: {rendered.start_url}")

    dry_run = not args.live
    if args.live and not _confirm_live():
        print("Live mode not confirmed; exiting.", file=sys.stderr)
        return EXIT_NOT_CONFIRMED

    switch = OffSwitch()
    try:
        switch.check()
    except KilledError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return EXIT_KILLED

    if rendered is not None and args.run_dir is None:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        args.run_dir = Path("optimus-runs") / f"{stamp}-{rendered.seed.slug}"

    adapter = None
    log = None
    try:
        try:
            adapter = DesktopScreenAdapter()
        except ImportError as exc:
            print(exc, file=sys.stderr)
            return EXIT_ERROR

        try:
            model = GrokVisionModel(model=args.model)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return EXIT_ERROR

        log = StepLog(args.log)
        loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=switch)
        reason = loop.run(
            RunConfig(
                goal=goal,
                max_steps=max_steps,
                step_delay_s=args.delay,
                dry_run=dry_run,
                run_dir=args.run_dir,
                seed=rendered.seed.slug if rendered else None,
                collect_only=rendered.seed.collect_only if rendered else False,
                blocked_terms=rendered.seed.blocked_terms if rendered else (),
                output_fields=rendered.seed.output_fields if rendered else (),
                max_results=rendered.max_results if rendered else None,
            )
        )
    except KilledError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return EXIT_KILLED
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    finally:
        if log is not None:
            log.close()
        if adapter is not None:
            adapter.close()

    mode = "dry-run" if dry_run else "live"
    print(f"Finished ({mode}): {reason}")
    print(f"Log: {args.log.resolve()}")
    if rendered is not None and args.run_dir is not None:
        for name in ("results.json", "results.csv"):
            p = args.run_dir / name
            if p.is_file():
                print(f"Results: {p.resolve()}")
    if reason == "kill switch":
        return EXIT_KILLED
    if reason.startswith("model error"):
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
