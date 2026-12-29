"""Closed-loop ActionExecutor for KIRAHT AI desktop actions.

Runs every action through KillSwitch -> SafetyGate -> Execute -> Verify,
while broadcasting live AssistantState updates to Web HUD & Dynamic Island.

Adapted from Freefall v0.4.0 (src/freefall/act/executor.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .killswitch import KillSwitch
from .redact import redact_text
from .safety_gate import SafetyGate
from .state import AssistantState, StateBus, state_bus


@dataclass
class ActionResult:
    action: str
    status: str  # COMPLETED | FAILED | NEEDS_CONFIRMATION | BLOCKED | STOPPED
    verified: bool = False
    unconfirmed: bool = False
    error: str | None = None
    observed: dict[str, Any] = field(default_factory=dict)
    copied_text: str | None = None
    dry_run: bool = False
    started_at: float = 0.0
    finished_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "status": self.status,
            "verified": self.verified,
            "unconfirmed": self.unconfirmed,
            "error": redact_text(self.error) if self.error else None,
            "observed": self.observed,
            "dry_run": self.dry_run,
            "duration_ms": round((self.finished_at - self.started_at) * 1000, 1) if self.finished_at else 0.0,
        }


def is_rust_backend_available() -> bool:
    """True when a Rust toolchain (cargo + rustc) is present on PATH."""
    return bool(shutil.which("cargo") and shutil.which("rustc"))


class ActionExecutor:
    """Executes desktop actions safely with state transitions and verification."""

    def __init__(
        self,
        *,
        killswitch: KillSwitch | None = None,
        safety_gate: SafetyGate | None = None,
        bus: StateBus | None = None,
        dry_run: bool = False,
    ) -> None:
        self.killswitch = killswitch or KillSwitch()
        self.safety_gate = safety_gate or SafetyGate()
        self.bus = bus or state_bus
        self.dry_run = dry_run

    def execute(
        self,
        action: str,
        fn: Callable[[], Any] | None = None,
        *,
        verify: Callable[[Any], bool] | None = None,
        text: str = "",
        target_label: str = "",
        is_send_message: bool = False,
        confirmed: bool = False,
        detail: str = "",
    ) -> ActionResult:
        started = time.time()
        res = ActionResult(action=action, status="FAILED", dry_run=self.dry_run, started_at=started)

        if self.killswitch.stopped:
            res.status = "STOPPED"
            res.error = self.killswitch.reason or "Stopped by kill switch."
            res.finished_at = time.time()
            self.bus.set(AssistantState.FAILED, detail=res.error, action=action)
            return res

        decision, reason = self.safety_gate.check(
            action,
            text=text,
            target_label=target_label,
            is_send_message=is_send_message,
        )
        if decision == "deny":
            res.status = "BLOCKED"
            res.error = reason
            res.finished_at = time.time()
            self.bus.set(AssistantState.FAILED, detail=reason, action=action)
            return res

        if decision == "confirm" and not confirmed:
            res.status = "NEEDS_CONFIRMATION"
            res.unconfirmed = True
            res.error = reason
            res.finished_at = time.time()
            self.bus.set(AssistantState.IDLE, detail=reason, action=action)
            return res

        self.bus.set(AssistantState.ACTING, detail=detail or action, action=action)
        output: Any = None
        try:
            if not self.dry_run and fn is not None:
                output = fn()
                if isinstance(output, dict):
                    res.observed = output
        except Exception as exc:
            res.status = "FAILED"
            res.error = redact_text(f"{type(exc).__name__}: {exc}")
            res.finished_at = time.time()
            self.bus.set(AssistantState.FAILED, detail=res.error, action=action)
            return res

        self.bus.set(AssistantState.VERIFYING, detail=f"Verifying {action}", action=action)
        if verify is not None and not self.dry_run:
            try:
                ok = bool(verify(output))
            except Exception as exc:
                res.status = "FAILED"
                res.verified = False
                res.error = redact_text(f"Verification error: {exc}")
                res.finished_at = time.time()
                self.bus.set(AssistantState.FAILED, detail=res.error, action=action)
                return res
            if not ok:
                res.status = "FAILED"
                res.verified = False
                res.error = f"Action '{action}' could not be verified on screen."
                res.finished_at = time.time()
                self.bus.set(AssistantState.FAILED, detail=res.error, action=action)
                return res
            res.verified = True
        else:
            res.verified = self.dry_run or verify is None

        res.status = "COMPLETED"
        res.finished_at = time.time()
        self.bus.set(AssistantState.COMPLETED, detail=detail or f"{action} done", action=action)
        return res
