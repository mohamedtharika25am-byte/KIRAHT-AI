"""KIRAHT AI Safety Gate & persistent policy.

User-configured rule:
- Only SENDING MESSAGES requires confirmation (toggleable from the Web HUD).
- Ordinary desktop actions (open app, open URL, search, click, type, scroll,
  close tab) proceed without confirmation prompts.
- Obviously destructive shell commands remain blocked as a safety backstop.

Policy concepts adapted from Freefall v0.4.0 (src/freefall/safety/gate.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from typing import Literal

Decision = Literal["allow", "confirm", "deny"]

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "computer_use_config.json")

_HARD_DENY_PATTERNS = (
    re.compile(r"\brm\s+-rf\s+/\s*($|[;&|])", re.I),
    re.compile(r"\bformat\s+[a-z]:", re.I),
    re.compile(r"\bdel\s+/[sqf]+\s+[a-z]:\\windows\b", re.I),
    re.compile(r"\brd\s+/s\s+/q\s+[a-z]:\\windows\b", re.I),
)

_SEND_ACTION_KINDS = frozenset({"send_message", "send_email", "send_dm", "whatsapp_send", "telegram_send"})
_SEND_LABEL_RE = re.compile(r"\b(send|submit message|reply|forward)\b", re.I)


@dataclass
class SafetyPolicy:
    """User-facing safety settings persisted to computer_use_config.json."""

    confirm_send_messages: bool = True

    def to_dict(self) -> dict[str, bool]:
        return asdict(self)


def load_safety_policy(path: str = CONFIG_PATH) -> SafetyPolicy:
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return SafetyPolicy(confirm_send_messages=bool(data.get("confirm_send_messages", True)))
    except Exception:
        pass
    return SafetyPolicy()


def save_safety_policy(policy: SafetyPolicy, path: str = CONFIG_PATH) -> SafetyPolicy:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(policy.to_dict(), fh, indent=2)
    os.replace(tmp, path)
    return policy


class SafetyGate:
    """Evaluates whether an action should be allowed, confirmed, or denied."""

    def __init__(self, policy: SafetyPolicy | None = None, config_path: str = CONFIG_PATH) -> None:
        self.config_path = config_path
        self._policy = policy if policy is not None else load_safety_policy(config_path)

    @property
    def policy(self) -> SafetyPolicy:
        return self._policy

    def reload(self) -> SafetyPolicy:
        self._policy = load_safety_policy(self.config_path)
        return self._policy

    def set_confirm_send_messages(self, enabled: bool) -> SafetyPolicy:
        self._policy = SafetyPolicy(confirm_send_messages=bool(enabled))
        return save_safety_policy(self._policy, self.config_path)

    def check(
        self,
        action: str,
        *,
        text: str = "",
        target_label: str = "",
        is_send_message: bool = False,
    ) -> tuple[Decision, str]:
        """Return (decision, reason) for the given action."""
        kind = (action or "").strip().lower()

        if text:
            for pattern in _HARD_DENY_PATTERNS:
                if pattern.search(text):
                    return "deny", "Blocked destructive command pattern."

        sends_message = is_send_message or kind in _SEND_ACTION_KINDS or (
            kind in {"click", "press"} and bool(_SEND_LABEL_RE.search(target_label))
        )

        if sends_message:
            if self._policy.confirm_send_messages:
                return "confirm", "Confirmation required before sending a message."
            return "allow", "Message send confirmation is toggled off."

        return "allow", "Allowed by KIRAHT safety policy."
