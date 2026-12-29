"""KIRAHT AI unified assistant execution states for Web HUD & Dynamic Island."""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Callable


class AssistantState(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    ACTING = "ACTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class StateSnapshot:
    state: str
    detail: str = ""
    action: str = ""
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StateBus:
    """Thread-safe state publisher shared by core, Web HUD, and Dynamic Island."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current = StateSnapshot(state=AssistantState.IDLE.value, timestamp=time.time())
        self._listeners: list[Callable[[StateSnapshot], None]] = []

    def current(self) -> StateSnapshot:
        with self._lock:
            return StateSnapshot(
                state=self._current.state,
                detail=self._current.detail,
                action=self._current.action,
                timestamp=self._current.timestamp,
            )

    def set(self, state: AssistantState | str, detail: str = "", action: str = "") -> StateSnapshot:
        value = state.value if isinstance(state, AssistantState) else str(state).upper()
        snap = StateSnapshot(state=value, detail=detail, action=action, timestamp=time.time())
        with self._lock:
            self._current = snap
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(snap)
            except Exception:
                pass
        return snap

    def subscribe(self, fn: Callable[[StateSnapshot], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(fn)

        def _unsubscribe() -> None:
            with self._lock:
                if fn in self._listeners:
                    self._listeners.remove(fn)

        return _unsubscribe


state_bus = StateBus()
