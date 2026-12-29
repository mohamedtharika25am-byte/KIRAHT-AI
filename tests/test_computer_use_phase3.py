"""Phase 3 tests: DesktopActions (mouse/keyboard, apps, web search, message gating)."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from computer_use import (
    DesktopActions,
    KillSwitch,
    SafetyGate,
    SafetyPolicy,
    ScreenObservation,
    StateBus,
    build_site_search_url,
    frame_digest,
)


class _FakeBackend:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        self.calls.append(("click", x, y, button, count))

    def type_text(self, text: str) -> None:
        self.calls.append(("type", text))

    def press(self, keys: list[str]) -> None:
        self.calls.append(("press", tuple(keys)))

    def scroll(self, dy: int = 0, dx: int = 0) -> None:
        self.calls.append(("scroll", dy, dx))


class TestDesktopActionsPhase3(unittest.TestCase):
    def test_build_site_search_url(self) -> None:
        yt = build_site_search_url("YouTube", "Python tutorial")
        self.assertEqual(yt, "https://www.youtube.com/results?search_query=Python+tutorial")
        gh = build_site_search_url("github", "kiraht ai")
        self.assertEqual(gh, "https://github.com/search?q=kiraht+ai")

    def test_click_element_verifies_screen_change(self) -> None:
        obs_before = ScreenObservation(
            timestamp=1.0, hwnd=1, title="Home", screen_w=1920, screen_h=1080,
            frame_hash=frame_digest(b"a"),
            elements=[{"ref": "e1", "role": "button", "name": "Search", "x": 500, "y": 120}],
        )
        obs_after = ScreenObservation(
            timestamp=2.0, hwnd=1, title="Results", screen_w=1920, screen_h=1080,
            frame_hash=frame_digest(b"b"),
            elements=obs_before.elements,
        )
        seq = iter([obs_before, obs_before, obs_after])
        backend = _FakeBackend()
        with tempfile.TemporaryDirectory() as tmp:
            actions = DesktopActions(
                backend=backend,
                safety_gate=SafetyGate(config_path=os.path.join(tmp, "cu.json")),
                bus=StateBus(),
                observer=lambda: next(seq),
                settle_s=0.0,
            )
            res = actions.click_element("Search")
            self.assertEqual(res.status, "COMPLETED")
            self.assertTrue(res.verified)
            self.assertEqual(backend.calls[0], ("click", 500.0, 120.0, "left", 1))

    def test_click_element_fails_when_missing(self) -> None:
        obs = ScreenObservation(
            timestamp=1.0, hwnd=1, title="Empty", screen_w=1920, screen_h=1080,
            frame_hash=frame_digest(b"a"), elements=[],
        )
        with tempfile.TemporaryDirectory() as tmp:
            actions = DesktopActions(
                backend=_FakeBackend(),
                safety_gate=SafetyGate(config_path=os.path.join(tmp, "cu.json")),
                bus=StateBus(),
                observer=lambda: obs,
                settle_s=0.0,
            )
            res = actions.click_element("NonExistent")
            self.assertEqual(res.status, "FAILED")
            self.assertFalse(res.verified)

    def test_tanglish_search_site_and_send_message_gating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gate = SafetyGate(policy=SafetyPolicy(confirm_send_messages=True), config_path=os.path.join(tmp, "cu.json"))
            actions = DesktopActions(backend=_FakeBackend(), safety_gate=gate, bus=StateBus(), settle_s=0.0)

            with patch("computer_use.actions.webbrowser.open", return_value=True) as mock_open:
                res = actions.run_intent("YouTube la Python tutorial search pannu")
                self.assertEqual(res.status, "COMPLETED")
                self.assertTrue(res.verified)
                mock_open.assert_called_once_with(
                    "https://www.youtube.com/results?search_query=Python+tutorial",
                    new=2,
                )

            # Sending a message must pause for confirmation when toggle is ON
            res_unconfirmed = actions.run_intent("WhatsApp open pannitu Tharik ku message send pannu: vanakkam")
            self.assertEqual(res_unconfirmed.status, "NEEDS_CONFIRMATION")

            # With confirmation granted, it dispatches through KIRAHT's send_whatsapp_message
            with patch("system_tools.send_whatsapp_message", return_value="Sir, message sent to Tharik.") as mock_wa:
                res_confirmed = actions.run_intent(
                    "WhatsApp open pannitu Tharik ku message send pannu: vanakkam",
                    confirmed=True,
                )
                self.assertEqual(res_confirmed.status, "COMPLETED")
                self.assertTrue(res_confirmed.verified)
                mock_wa.assert_called_once()

    def test_killswitch_blocks_actions(self) -> None:
        ks = KillSwitch()
        ks.trigger("Esc pressed twice")
        with tempfile.TemporaryDirectory() as tmp:
            actions = DesktopActions(
                backend=_FakeBackend(),
                killswitch=ks,
                safety_gate=SafetyGate(config_path=os.path.join(tmp, "cu.json")),
                bus=StateBus(),
                settle_s=0.0,
            )
            res = actions.scroll(-3)
            self.assertEqual(res.status, "STOPPED")


if __name__ == "__main__":
    unittest.main()
