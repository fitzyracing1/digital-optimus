# Copyright (c) 2026 Joshua Almeida
"""xAI Grok vision model via an OpenAI-compatible chat completions API."""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from optimus.actions import ActionParseError, parse_action
from optimus.vision.base import ModelDecision

DEFAULT_BASE_URL = "https://api.x.ai/v1"
DEFAULT_MODEL = "grok-4.7"

SYSTEM_PROMPT = """You are a desktop computer-use agent. You see a screenshot and must choose exactly one next action to work toward the user's goal.

Coordinates x and y are normalised from 0 to 1 relative to the screenshot (0,0 is top-left).

Reply with ONLY a single JSON object (no markdown fences), with this shape:
{"reasoning":"one short sentence","action":{"type":"tap|type_text|key|scroll|wait|record|done",...},"target":"name of the button/link/field you act on","done":false}

Allowed action types:
- tap: x, y (required); optional button left|right|middle
- type_text: text
- key: name (e.g. enter, escape, or cmd+c style hotkeys with +)
- scroll: clicks (negative=down), optional x, y for pointer position
- wait: ms (milliseconds, max 5000)
- record: data (an object of facts you can read on the screen). Saves a finding to the run's results file. Not input to the desktop.
- done: optional reason (set done true when the goal is complete)

Return one action per turn. Do not invent types outside this list."""


def _extract_json(text: str) -> dict[str, Any]:
    """Parse the model's JSON reply, tolerating markdown fences and surrounding prose."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise json.JSONDecodeError("expected a JSON object", text, 0)
    return data


class GrokVisionModel:
    model_id: str

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
    ) -> None:
        key = api_key or os.environ.get("XAI_API_KEY")
        if not key:
            raise ValueError(
                "XAI_API_KEY is not set. Export it in your environment; never pass it on the command line."
            )
        self._api_key = key
        self.model_id = model or os.environ.get("OPTIMUS_MODEL", DEFAULT_MODEL)
        self._base_url = (base_url or os.environ.get("OPTIMUS_API_BASE", DEFAULT_BASE_URL)).rstrip("/")
        self._timeout = timeout

    def decide(
        self,
        *,
        goal: str,
        step: int,
        png_bytes: bytes,
        width: int,
        height: int,
        recent_summaries: list[str],
    ) -> ModelDecision:
        b64 = base64.standard_b64encode(png_bytes).decode("ascii")
        user_text = (
            f"Goal: {goal}\n"
            f"Step: {step}\n"
            f"Screenshot size: {width}x{height}\n"
            f"Recent actions: {recent_summaries or ['(none)']}\n"
            "What is the next action?"
        )
        body = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                },
            ],
            "temperature": 0.2,
        }
        req = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"vision API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"vision API request failed: {exc.reason}") from exc

        choices = payload.get("choices") or []
        if not choices:
            raise RuntimeError("vision API returned no choices")
        content = choices[0].get("message", {}).get("content") or ""
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text"
            )
        try:
            parsed = _extract_json(str(content))
            reasoning = str(parsed.get("reasoning", ""))
            done = bool(parsed.get("done", False))
            action_obj = parsed.get("action") or {"type": "done"}
            action = parse_action(action_obj)
            if action.type == "done":
                done = True
            target = parsed.get("target")
            if target is None and isinstance(action_obj, dict):
                target = action_obj.get("target")
            return ModelDecision(
                reasoning=reasoning,
                action=action,
                done=done,
                target=str(target) if target is not None else None,
            )
        except (json.JSONDecodeError, ActionParseError, KeyError, TypeError) as exc:
            raise RuntimeError(f"could not parse model JSON: {exc}; raw={content[:300]!r}") from exc