"""Screen observer built on top of KIRAHT's existing screen_brain.py.

Adds secret-field filtering, content hashing for before/after verification,
element lookup by name/role, and AssistantState broadcasts.

Secret-field regex adapted from Freefall v0.4.0 (src/freefall/elements.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .state import AssistantState, StateBus, state_bus

# Fields whose name indicates sensitive credentials, payment details, or OTP codes.
SECRET_FIELD_NAME = re.compile(
    r"pass ?(?:word|code|phrase|wort)|passwd|\bpwd\b|\bpin\b|mot de passe|contrase|\bsenha|"
    r"\bcvv|\bcvc|\bcsc\b|security code|card ?(?:number|no\b|holder|details|code)|(?:credit|debit|bank) card|"
    r"\biban\b|one[- ]time|\botp\b|verification code|\b2fa\b",
    re.IGNORECASE,
)


def is_secret_element(elem: dict[str, Any]) -> bool:
    """True if a UIA element looks like a password/PIN/OTP/card field."""
    role = str(elem.get("role") or "").lower()
    if role in {"password", "password text", "axsecuretextfield"}:
        return True
    name = str(elem.get("name") or "")
    return bool(SECRET_FIELD_NAME.search(name))


def filter_safe_elements(elements: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Drop password, OTP, PIN, and payment-card controls from UIA element lists."""
    if not elements:
        return []
    return [el for el in elements if not is_secret_element(el)]


@dataclass
class ScreenObservation:
    timestamp: float
    hwnd: int
    title: str
    screen_w: int
    screen_h: int
    frame_hash: str
    elements: list[dict[str, Any]] = field(default_factory=list)
    uia_summary: str = ""
    png_bytes: bytes = b""

    def to_meta(self) -> dict[str, Any]:
        """Lightweight metadata dict safe to log or send to Web HUD."""
        return {
            "timestamp": self.timestamp,
            "hwnd": self.hwnd,
            "title": self.title,
            "screen_w": self.screen_w,
            "screen_h": self.screen_h,
            "frame_hash": self.frame_hash,
            "element_count": len(self.elements),
        }


def frame_digest(png_bytes: bytes) -> str:
    return hashlib.sha256(png_bytes or b"").hexdigest()[:16]


def screen_changed(before: ScreenObservation | None, after: ScreenObservation | None) -> bool:
    """True when window title, handle, or screenshot digest changed between frames."""
    if before is None or after is None:
        return False
    return (
        before.hwnd != after.hwnd
        or before.title != after.title
        or before.frame_hash != after.frame_hash
    )


def find_element(
    obs: ScreenObservation | None,
    query: str,
    *,
    role: str | None = None,
) -> dict[str, Any] | None:
    """Find the best matching safe UIA element by name substring (exact match preferred)."""
    if obs is None or not obs.elements:
        return None
    q = (query or "").strip().lower()
    if not q:
        return None
    want_role = (role or "").strip().lower() or None

    best: tuple[int, dict[str, Any]] | None = None
    for el in obs.elements:
        el_role = str(el.get("role") or "").lower()
        if want_role and el_role != want_role:
            continue
        name = str(el.get("name") or "").strip().lower()
        if not name:
            continue
        if name == q:
            score = 100
        elif name.startswith(q):
            score = 80
        elif q in name:
            score = 60
        else:
            continue
        if best is None or score > best[0]:
            best = (score, el)
    return best[1] if best else None


def observe_screen(*, bus: StateBus | None = None, include_png: bool = True) -> ScreenObservation | None:
    """Capture the live desktop using KIRAHT's existing screen_brain.py."""
    active_bus = bus or state_bus
    active_bus.set(AssistantState.THINKING, detail="Observing screen", action="observe_screen")
    from screen_brain import capture_current_frame

    frame = capture_current_frame()
    if frame is None:
        return None
    safe_elems = filter_safe_elements(frame.uia_elements)
    safe_summary = "\n".join(
        f"[{el.get('ref', '?')}] {el.get('role', '')} \"{el.get('name', '')}\" @({el.get('x', 0)},{el.get('y', 0)})"
        for el in safe_elems
    )
    return ScreenObservation(
        timestamp=frame.timestamp or time.time(),
        hwnd=frame.hwnd,
        title=frame.title,
        screen_w=frame.screen_w,
        screen_h=frame.screen_h,
        frame_hash=frame_digest(frame.png_bytes),
        elements=safe_elems,
        uia_summary=safe_summary,
        png_bytes=frame.png_bytes if include_png else b"",
    )
