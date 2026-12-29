"""Kill switch: pressing Esc twice within 1 second stops automation.

Adapted from Freefall v0.4.0 (src/freefall/safety/killswitch.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import threading
import time


class KillSwitch:
    def __init__(self, window_s: float = 1.0) -> None:
        self.window_s = window_s
        self._lock = threading.Lock()
        self._last_esc: float | None = None
        self._stopped = threading.Event()
        self.reason: str | None = None

    def on_escape(self, t: float | None = None) -> bool:
        """Feed an Esc key-down timestamp (seconds). Returns True if triggered."""
        now = time.monotonic() if t is None else t
        with self._lock:
            if self._last_esc is not None and 0 <= now - self._last_esc <= self.window_s:
                self._last_esc = None
                if not self._stopped.is_set():
                    self.reason = "Esc pressed twice"
                    self._stopped.set()
                return True
            self._last_esc = now
            return False

    def trigger(self, reason: str) -> None:
        with self._lock:
            if not self._stopped.is_set():
                self.reason = reason
                self._stopped.set()

    def reset(self) -> None:
        """Clear the stop flag before starting a new user-initiated task."""
        with self._lock:
            self._stopped.clear()
            self.reason = None
            self._last_esc = None

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()
