# Copyright (c) 2026 Joshua Almeida
"""See-think-act loop: screenshot, vision model, action (dry-run or live)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from offswitch import KilledError, OffSwitch

from optimus.actions import Action
from optimus.adapters.base import ScreenAdapter
from optimus.adapters.desktop import DesktopScreenAdapter
from optimus.annotate import save_annotated
from optimus.log import StepLog
from optimus.vision.base import ModelDecision, VisionModel

logger = logging.getLogger(__name__)


@dataclass
class RunConfig:
    goal: str
    max_steps: int = 50
    step_delay_s: float = 1.0
    dry_run: bool = True
    run_dir: Path | None = None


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
        """Run until done, kill switch, or max_steps. Returns exit reason."""
        run_dir = config.run_dir or Path("optimus-runs") / _timestamp_dir()
        run_dir.mkdir(parents=True, exist_ok=True)
        mode = "dry-run" if config.dry_run else "live"
        recent: list[str] = []
        reason = "max_steps"

        for step in range(1, config.max_steps + 1):
            step_start = time.monotonic()
            try:
                self.switch.check()
            except KilledError:
                logger.warning("offswitch engaged; stopping before step %s", step)
                return "kill switch"

            frame = self.adapter.capture()
            shot_path = run_dir / f"step-{step:03d}.png"
            shot_path.write_bytes(frame.png_bytes)

            try:
                self.switch.check()
                decision = self.model.decide(
                    goal=config.goal,
                    step=step,
                    png_bytes=frame.png_bytes,
                    width=frame.width,
                    height=frame.height,
                    recent_summaries=recent,
                )
            except KilledError:
                return "kill switch"
            except Exception as exc:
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
                logger.exception("model decide failed at step %s", step)
                return f"model error: {exc}"

            annotated_path: str | None = None
            if config.dry_run and decision.action.type != "done":
                ann = run_dir / f"step-{step:03d}-annotated.png"
                save_annotated(ann, frame.png_bytes, decision.action)
                annotated_path = str(ann)

            if not config.dry_run:
                logger.info(
                    "LIVE step %s: %s — %s",
                    step,
                    decision.action.to_json(),
                    decision.reasoning,
                )
            else:
                logger.info(
                    "DRY-RUN step %s would: %s — %s",
                    step,
                    decision.action.to_json(),
                    decision.reasoning,
                )

            executed = False
            status = "ok"
            err: str | None = None

            if decision.done or decision.action.type == "done":
                self.log.append_step(
                    goal=config.goal,
                    step=step,
                    reasoning=decision.reasoning,
                    action=decision.action.to_json(),
                    mode=mode,
                    executed=False,
                    screenshot_path=str(shot_path),
                    annotated_path=annotated_path,
                    status="ok",
                )
                reason = decision.action.get("reason") or decision.reasoning or "done"
                return str(reason)

            if not config.dry_run:
                try:
                    self.switch.check()
                    result = self._execute(decision, frame.width, frame.height)
                    executed = result.accepted
                    if not result.accepted:
                        status = "error"
                        err = result.error
                except KilledError:
                    return "kill switch"
                except Exception as exc:
                    status = "error"
                    err = str(exc)
                    logger.exception("act failed at step %s", step)

            self.log.append_step(
                goal=config.goal,
                step=step,
                reasoning=decision.reasoning,
                action=decision.action.to_json(),
                mode=mode,
                executed=executed,
                screenshot_path=str(shot_path),
                annotated_path=annotated_path,
                status=status,
                error=err,
            )
            recent.append(f"{decision.action.type}: {decision.reasoning}")
            recent = recent[-5:]

            if decision.action.type == "wait" and config.dry_run:
                pass  # dry-run never sleeps on behalf of the model

            elapsed = time.monotonic() - step_start
            if config.step_delay_s > elapsed:
                time.sleep(config.step_delay_s - elapsed)

        return reason

    def _execute(self, decision: ModelDecision, frame_w: int, frame_h: int):
        action = decision.action
        if isinstance(self.adapter, DesktopScreenAdapter):
            return self.adapter.act(action, frame_width=frame_w, frame_height=frame_h)
        return self.adapter.act(action)


def _timestamp_dir() -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime())