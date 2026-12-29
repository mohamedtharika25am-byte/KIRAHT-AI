"""KIRAHT AI Computer-Use Core Package (Phase 1).

Integrates Windows SendInput tagging, listen-only user interrupt hooks,
double-Esc kill switch, secret redaction, message-send safety policy,
and unified assistant state bus (with KIRAHT branding throughout).
"""

from .actions import DesktopActions, SITE_SEARCH_URLS, build_site_search_url
from .executor import ActionExecutor, ActionResult, is_rust_backend_available
from .killswitch import KillSwitch
from .languages import (
    LANGUAGES,
    language_name,
    normalize_language,
    normalize_tanglish_command,
    whisper_language_hint,
)
from .redact import redact_text, redact_value
from .safety_gate import (
    CONFIG_PATH,
    Decision,
    SafetyGate,
    SafetyPolicy,
    load_safety_policy,
    save_safety_policy,
)
from .screen_observer import (
    SECRET_FIELD_NAME,
    ScreenObservation,
    filter_safe_elements,
    find_element,
    frame_digest,
    is_secret_element,
    observe_screen,
    screen_changed,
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
    "DesktopActions",
    "KillSwitch",
    "LANGUAGES",
    "OUR_TAG",
    "SECRET_FIELD_NAME",
    "SITE_SEARCH_URLS",
    "SafetyGate",
    "SafetyPolicy",
    "ScreenObservation",
    "StateBus",
    "StateSnapshot",
    "UserInputMonitor",
    "WindowsInputBackend",
    "build_site_search_url",
    "filter_safe_elements",
    "find_element",
    "frame_digest",
    "is_rust_backend_available",
    "is_secret_element",
    "language_name",
    "load_safety_policy",
    "normalize_absolute",
    "normalize_language",
    "normalize_tanglish_command",
    "observe_screen",
    "redact_text",
    "redact_value",
    "save_safety_policy",
    "screen_changed",
    "state_bus",
    "whisper_language_hint",
]
