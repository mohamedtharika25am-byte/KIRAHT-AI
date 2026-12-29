"""Phase 2 tests: Voice/Language (EN/TA/Tanglish) + Screen Observer."""

from __future__ import annotations

import unittest

from computer_use import (
    ScreenObservation,
    filter_safe_elements,
    find_element,
    frame_digest,
    is_secret_element,
    language_name,
    normalize_language,
    normalize_tanglish_command,
    screen_changed,
    whisper_language_hint,
)
from intent_planner import classify_user_intent


class TestLanguagesAndTanglish(unittest.TestCase):
    def test_language_normalization(self) -> None:
        self.assertEqual(normalize_language("ta-IN"), "ta")
        self.assertEqual(normalize_language("EN+TA"), "ta-en")
        self.assertEqual(normalize_language("tanglish"), "ta-en")
        self.assertEqual(normalize_language("auto"), "")
        self.assertEqual(language_name("ta"), "Tamil")
        self.assertIn("Tanglish", language_name("en+ta"))
        self.assertIsNone(whisper_language_hint("en+ta"))
        self.assertEqual(whisper_language_hint("ta-IN"), "ta")

    def test_tanglish_commands_normalize_cleanly(self) -> None:
        self.assertEqual(normalize_tanglish_command("Chrome open pannu"), "open Chrome")
        self.assertEqual(
            normalize_tanglish_command("YouTube la Python tutorial search pannu"),
            "open YouTube and search for Python tutorial",
        )
        self.assertEqual(
            normalize_tanglish_command("WhatsApp open pannitu Tharik ku message type pannu"),
            "open WhatsApp and type message to Tharik",
        )
        self.assertEqual(
            normalize_tanglish_command("WhatsApp open pannitu Tharik ku message send pannu: hi bro"),
            "open WhatsApp and send message to Tharik: hi bro",
        )
        self.assertEqual(
            normalize_tanglish_command("indha screen la enna iruku"),
            "what is on the screen",
        )

    def test_intent_planner_understands_tanglish(self) -> None:
        p1 = classify_user_intent("Chrome open pannu")
        self.assertEqual(p1.intent, "launch_app")
        self.assertEqual(p1.app, "google chrome")

        p2 = classify_user_intent("YouTube la Python tutorial search pannu")
        self.assertEqual(p2.intent, "search_site")
        self.assertEqual(p2.app, "youtube")
        self.assertEqual(p2.payload, "Python tutorial")

        p3 = classify_user_intent("WhatsApp open pannitu Tharik ku message type pannu")
        self.assertEqual(p3.intent, "type_app_message")
        self.assertEqual(p3.app, "whatsapp")
        self.assertEqual(p3.target, "Tharik")

        p4 = classify_user_intent("WhatsApp open pannitu Tharik ku message send pannu: vanakkam")
        self.assertEqual(p4.intent, "send_app_message")
        self.assertEqual(p4.target, "Tharik")
        self.assertEqual(p4.payload, "vanakkam")


class TestScreenObserverHelpers(unittest.TestCase):
    def test_secret_field_filtering(self) -> None:
        elems = [
            {"ref": "e1", "role": "button", "name": "Search", "x": 100, "y": 50},
            {"ref": "e2", "role": "field", "name": "Password", "x": 100, "y": 100},
            {"ref": "e3", "role": "field", "name": "Enter OTP code", "x": 100, "y": 150},
            {"ref": "e4", "role": "password", "name": "Secret", "x": 100, "y": 200},
            {"ref": "e5", "role": "field", "name": "Credit Card Number", "x": 100, "y": 250},
        ]
        safe = filter_safe_elements(elems)
        self.assertEqual([e["name"] for e in safe], ["Search"])
        self.assertTrue(is_secret_element(elems[2]))

    def test_find_element_and_screen_changed(self) -> None:
        obs1 = ScreenObservation(
            timestamp=1.0,
            hwnd=100,
            title="YouTube - Chrome",
            screen_w=1920,
            screen_h=1080,
            frame_hash=frame_digest(b"frame-a"),
            elements=[
                {"ref": "e1", "role": "field", "name": "Search YouTube", "x": 500, "y": 80},
                {"ref": "e2", "role": "button", "name": "Search", "x": 800, "y": 80},
            ],
        )
        obs2 = ScreenObservation(
            timestamp=2.0,
            hwnd=100,
            title="YouTube - Chrome",
            screen_w=1920,
            screen_h=1080,
            frame_hash=frame_digest(b"frame-a"),
            elements=obs1.elements,
        )
        obs3 = ScreenObservation(
            timestamp=3.0,
            hwnd=100,
            title="Python tutorial - YouTube - Chrome",
            screen_w=1920,
            screen_h=1080,
            frame_hash=frame_digest(b"frame-b"),
            elements=obs1.elements,
        )
        self.assertEqual(find_element(obs1, "Search")["ref"], "e2")
        self.assertEqual(find_element(obs1, "Search", role="field")["ref"], "e1")
        self.assertFalse(screen_changed(obs1, obs2))
        self.assertTrue(screen_changed(obs1, obs3))


if __name__ == "__main__":
    unittest.main()
