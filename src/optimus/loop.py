# Copyright (c) 2026 Joshua Almeida
"""See-think-act loop: screenshot, vision model, action (dry-run or live)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from offswitch import KilledError, OffSwitch

from optimus.adapters.base import ScreenAdapter
from optimus.annotate import save_annotated
from optimus.log import StepLog
from optimus.vision.base import VisionModel

logger = logging.getLogger(__name__)


@dataclass
class RunConfig:
    goal: str
    max_steps: int = 50
    step_delay_s: float = 1.0
    dry_run: bool = True
    run_dir: Path | None = None

    def __post_init__(self) -> None:
        if self.max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        if self.step_delay_s < 0:
            raise ValueError("step_delay_s must be >= 0")


class OptimusLoop:
    def __init__(
        self,
        adapter: ScreenAdapter,
        model: VisionModel,
        log: StepLog,
        switch: OffSwitch | None = None,
    ) -> None:
        self.adapter = adapter
        self.model = model
        self.log = log
        self.switch = switch or OffSwitch()

    def run(self, config: RunConfig) -> str:
        """Run until done, kill switch, model error, or max_steps. Returns exit reason."""
        run_dir = config.run_dir or Path("optimus-runs") / _timestamp_dir()
        run_dir.mkdir(parents=True, exist_ok=True)
        mode = "dry-run" if config.dry_run else "live"
        recent: list[str] = []

        for step in range(1, config.max_steps + 1):
            step_start = time.monotonic()

            # 1. Kill switch, before anything else in the step.
            if self._killed():
                return self._log_killed(config, step, mode, None, None, None)

            # 2. See.
            frame = self.adapter.capture()
            shot_path = run_dir / f"step-{step:03d}.png"
            shot_path.write_bytes(frame.png_bytes)

            # 3. Think.
            try:
                decision = self.model.decide(
                    goal=config.goal,
                    step=step,
                    png_bytes=frame.png_bytes,
                    width=frame.width,
                    height=frame.height,
                    recent_summaries=recent,
                )
            except Exception as exc:  # noqa: BLE001 - log any model failure; KilledError is a BaseException, not swallowed
                self.log.append_step(
                    goal=config.goal,
                    step=step,
                    reasoning=None,
                    action={"type": "error"},
                    mode=mode,
                    executed=False,
                    screenshot_path=str(shot_path),
                    status="error",
                    error=str(exc),
                )
                logger.error("model decide failed at step %s: %s", step, exc)
                return f"model error: {exc}"

            action = decision.action
            is_done = decision.done or action.type == "done"

            annotated_path: str | None = None
            if not is_done:
                ann = run_dir / f"step-{step:03d}-annotated.png"
                prefix = "DRY-RUN would" if config.dry_run else "LIVE"
                save_annotated(ann, frame.png_bytes, action, prefix)
                annotated_path = str(ann)

            logger.info(
                "%s step %s %s: %s - %s",
                mode.upper(),
                step,
                "done" if is_done else "would" if config.dry_run else "will",
                action.to_json(),
                decision.reasoning,
            )

            if is_done:
                self.log.append_step(
                    goal=config.goal,
                    step=step,
                    reasoning=decision.reasoning,
                    action=action.to_json(),
                    mode=mode,
                    executed=False,
                    screenshot_path=str(shot_path),
                    annotated_path=annotated_path,
                    status="done",
                )
                return str(action.get("reason") or decision.reasoning or "done")

            # 4. Kill switch again, right before the act phase (the model call
            #    can take a long time, and a human may have killed meanwhile).
            if self._killed():
                return self._log_killed(
                    config, step, mode, decision.reasoning, action.to_json(), str(shot_path),
                    annotated_path,
                )

            # 5. Act (live only). Dry-run never reaches the adapter's act().
            executed = False
            status = "dry-run"
            err: str | None = None
            if not config.dry_run:
                status = "ok"
                try:
                    result = self.adapter.act(action)
                    executed = bool(result.accepted)
                    if not result.accepted:
                        status = "error"
                        err = result.error
                except Exception as exc:  # noqa: BLE001 - log any input failure; KilledError is a BaseException
                    status = "error"
                    err = str(exc)
                    logger.error("act failed at step %s: %s", step, exc)

            self.log.append_step(
                goal=config.goal,
                step=step,
                reasoning=decision.reasoning,
                action=action.to_json(),
                mode=mode,
                executed=executed,
                screenshot_path=str(shot_path),
                annotated_path=annotated_path,
                status=status,
                error=err,
            )
            recent.append(f"{action.type}: {decision.reasoning}")
            recent = recent[-5:]

            elapsed = time.monotonic() - step_start
            if config.step_delay_s > elapsed:
                time.sleep(config.step_delay_s - elapsed)

        return "max_steps"

    def _killed(self) -> bool:
        try:
            self.switch.check()
        except KilledError as exc:
            logger.warning("offswitch engaged: %s", exc)
            return True
        return False

    def _log_killed(
        self,
        config: RunConfig,
        step: int,
        mode: str,
        reasoning: str | None,
        action: dict | None,
        shot_path: str | None,
        annotated_path: str | None = None,
    ) -> str:
        self.log.append_step(
            goal=config.goal,
            step=step,
            reasoning=reasoning,
            action=action if action is not None else {"type": "none"},
            mode=mode,
            executed=False,
            screenshot_path=shot_path,
            annotated_path=annotated_path,
            status="killed",
        )
        return "kill switch"


def _timestamp_dir() -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime())
