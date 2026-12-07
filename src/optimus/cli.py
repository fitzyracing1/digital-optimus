# Copyright (c) 2026 Joshua Almeida
"""CLI entrypoint: optimus run --goal \"...\""""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from offswitch import OffSwitch

from optimus.adapters.desktop import DesktopScreenAdapter
from optimus.loop import OptimusLoop, RunConfig
from optimus.log import StepLog
from optimus.vision.grok import GrokVisionModel


def _confirm_live() -> bool:
    print(
        "\n⚠️  LIVE mode will move your mouse and type on this computer.\n"
        "    Dry-run is the safe default. Type YES (all caps) to enable live input:\n"
    )
    answer = input("> ").strip()
    return answer == "YES"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="optimus",
        description="digital-optimus: desktop see-think-act agent (dry-run by default)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run the perception loop toward a goal")
    run.add_argument("--goal", required=True, help="What the agent should try to accomplish")
    run.add_argument(
        "--live",
        action="store_true",
        help="Actually send mouse/keyboard input (requires typing YES to confirm)",
    )
    run.add_argument("--max-steps", type=int, default=50, help="Stop after this many steps")
    run.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Minimum seconds between steps",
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
        help="Vision model name (default: grok-2-vision-1212 or OPTIMUS_MODEL)",
    )
    run.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    if args.command != "run":
        parser.error("unknown command")

    dry_run = not args.live
    if args.live and not _confirm_live():
        print("Live mode not confirmed; exiting.", file=sys.stderr)
        return 1

    switch = OffSwitch()
    switch.check()

    try:
        adapter = DesktopScreenAdapter()
    except ImportError as exc:
        print(exc, file=sys.stderr)
        return 1

    try:
        model = GrokVisionModel(model=args.model)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1

    log = StepLog(args.log)
    try:
        loop = OptimusLoop(adapter=adapter, model=model, log=log, switch=switch)
        reason = loop.run(
            RunConfig(
                goal=args.goal,
                max_steps=args.max_steps,
                step_delay_s=args.delay,
                dry_run=dry_run,
                run_dir=args.run_dir,
            )
        )
    finally:
        log.close()
        adapter.close()

    mode = "dry-run" if dry_run else "live"
    print(f"Finished ({mode}): {reason}")
    print(f"Log: {args.log.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())