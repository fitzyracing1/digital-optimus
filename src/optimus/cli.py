# Copyright (c) 2026 Joshua Almeida
"""CLI entrypoint: optimus run --goal \"...\""""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from offswitch import KilledError, OffSwitch

from optimus.adapters.desktop import DesktopScreenAdapter
from optimus.log import StepLog
from optimus.loop import OptimusLoop, RunConfig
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
    run.add_argument("--goal", required=True, help="What the agent should try to accomplish")
    run.add_argument(
        "--live",
        action="store_true",
        help="Actually send mouse/keyboard input (needs an interactive terminal and typing YES)",
    )
    run.add_argument("--max-steps", type=int, default=10, help="Stop after this many steps (default 10)")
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

    if args.max_steps < 1:
        parser.error("--max-steps must be at least 1")
    if args.delay < 0:
        parser.error("--delay must be >= 0")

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
                goal=args.goal,
                max_steps=args.max_steps,
                step_delay_s=args.delay,
                dry_run=dry_run,
                run_dir=args.run_dir,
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
    if reason == "kill switch":
        return EXIT_KILLED
    if reason.startswith("model error"):
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
