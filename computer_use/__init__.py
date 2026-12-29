"""KIRAHT AI Computer-Use Core Package (Phase 1).

Integrates Windows SendInput tagging, listen-only user interrupt hooks,
double-Esc kill switch, secret redaction, message-send safety policy,
and unified assistant state bus (with KIRAHT branding throughout).
"""

from .executor import ActionExecutor, ActionResult, is_rust_backend_available
from .killswitch import KillSwitch
from .redact import redact_text, redact_value
from .safety_gate import (
    CONFIG_PATH,
    Decision,
    SafetyGate,
    SafetyPolicy,
    load_safety_policy,
    save_safety_policy,
)
from .state import AssistantState, StateBus, StateSnapshot, state_bus
from .win_input import OUR_TAG, WindowsInputBackend, normalize_absolute
from .win_interrupt import UserInputMonitor

__all__ = [
    "ActionExecutor",
    "ActionResult",
    "AssistantState",
    "CONFIG_PATH",
    "Decision",
    "KillSwitch",
    "OUR_TAG",
    "SafetyGate",
    "SafetyPolicy",
    "StateBus",
    "StateSnapshot",
    "UserInputMonitor",
    "WindowsInputBackend",
    "is_rust_backend_available",
    "load_safety_policy",
    "normalize_absolute",
    "redact_text",
    "redact_value",
    "save_safety_policy",
    "state_bus",
]
