# Copyright (c) 2026 Joshua Almeida
"""Collect-only guard: refuse input that would apply, submit, sign in or message.

Seeds that set ``collect_only = true`` (all the job seeds do) get this guard in
code, on top of the rules in their prompt. It looks at a proposed tap, type or key
action together with the model's reasoning and the optional ``target`` label the
model gives for the element, and refuses the action when they mention a blocked
intent. ``record``, ``scroll``, ``wait`` and ``done`` are never refused.

It is a simple keyword guard. It is meant to fail closed (refuse when in doubt);
a refused step is logged and the model is told, then the loop moves on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from optimus.actions import Action

# Phrases that mean "act on someone's behalf". Matched case-insensitively on
# word boundaries.
DEFAULT_BLOCKED_TERMS: tuple[str, ...] = (
    "apply",
    "applying",
    "application",
    "easy apply",
    "quick apply",
    "submit",
    "sign in",
    "signin",
    "sign-in",
    "log in",
    "login",
    "log-in",
    "sign up",
    "signup",
    "register",
    "create account",
    "password",
    "message",
    "send",
    "contact recruiter",
    "upload resume",
    "upload cv",
    "attach resume",
    "checkout",
    "buy now",
    "add to cart",
    "place order",
    "pay",
)

# Harmless phrases that contain a blocked word, e.g. "apply the remote filter" or
# "submit the search". Removed before matching.
DEFAULT_ALLOWED_PATTERNS: tuple[str, ...] = (
    r"apply(?:ing)?\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){0,3}filters?(?![a-z])",
    r"filters?\s+applied(?![a-z])",
    r"submit(?:ting)?\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){0,2}(?:search|query)(?![a-z])",
    r"(?:search|query)\s+submit(?:ted)?(?![a-z])",
)

GUARDED_TYPES = frozenset({"tap", "type_text", "key"})

# Typing that looks like personal information is refused outright.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?:\+?\d[\s().-]*){9,}")


@dataclass
class CollectOnlyGuard:
    extra_terms: tuple[str, ...] = ()
    allowed_patterns: tuple[str, ...] = DEFAULT_ALLOWED_PATTERNS
    _pattern: re.Pattern[str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        terms = sorted({t.lower().strip() for t in (*DEFAULT_BLOCKED_TERMS, *self.extra_terms) if t.strip()},
                       key=len, reverse=True)
        alts = "|".join(re.escape(t).replace(r"\ ", r"[\s_-]*") for t in terms)
        self._pattern = re.compile(rf"(?<![a-z0-9])(?:{alts})(?![a-z0-9])", re.IGNORECASE)

        self._allowed = [re.compile(p, re.IGNORECASE) for p in self.allowed_patterns]

    def _strip_allowed(self, text: str) -> str:
        for pat in self._allowed:
            text = pat.sub(" ", text)
        return text

    def check(self, action: Action, reasoning: str | None, target: str | None = None) -> str | None:
        """Return a refusal reason, or None if the action is allowed."""
        if action.type not in GUARDED_TYPES:
            return None
        texts = [
            reasoning or "",
            target or "",
            str(action.get("target", "") or ""),
            str(action.get("label", "") or ""),
        ]
        if action.type == "type_text":
            typed = str(action.get("text", ""))
            if _EMAIL.search(typed) or _PHONE.search(typed):
                return "collect-only seed: refusing to type what looks like an email or phone number"
            texts.append(typed)
        for text in texts:
            m = self._pattern.search(self._strip_allowed(text))
            if m:
                return f"collect-only seed: refusing {action.type} that mentions {m.group(0)!r}"
        return None
