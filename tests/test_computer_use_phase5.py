"""Phase 5 verification: Tanglish edge cases, safety boundaries, perf smoke & HUD wiring."""

from __future__ import annotations

import os
import tempfile
import time
import unittest

from computer_use import (
    ActionExecutor,
    SafetyGate,
    SafetyPolicy,
    StateBus,
    filter_safe_elements,
    normalize_tanglish_command,
    redact_text,
)
from intent_planner import classify_user_intent


class TestPhase5TanglishAndSafety(unittest.TestCase):
    def test_tanglish_polite_and_punctuation_variants(self) -> None:
        self.assertEqual(
            normalize_tanglish_command("YOUTUBE la Python Flask tutorial search pannunga!"),
            "open YOUTUBE and search for Python Flask tutorial",
        )
        self.assertEqual(
            normalize_tanglish_command("notepad open panu."),
            "open notepad",
        )
        self.assertEqual(
            normalize_tanglish_command("chrome close pannunga"),
            "close chrome",
        )
        self.assertEqual(
            normalize_tanglish_command("WhatsApp open pannitu Karthik ku msg anuppu: reached home"),
            "open WhatsApp and send message to Karthik: reached home",
        )
        self.assertEqual(
            normalize_tanglish_command("screen paaru!"),
            "what is on the screen",
        )

    def test_redacts_secrets_in_executor_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = ActionExecutor(
                safety_gate=SafetyGate(config_path=os.path.join(tmp, "cu.json")),
                bus=StateBus(),
            )

            def _boom() -> None:
                raise RuntimeError("Gateway echoed Bearer superSECRETtoken9999 and ?key=AIzaSy123456789012345678901234")

            res = ex.execute("api_call", _boom)
            self.assertEqual(res.status, "FAILED")
            self.assertNotIn("superSECRETtoken9999", res.error or "")
            self.assertNotIn("AIzaSy123456789012345678901234", res.error or "")
            self.assertIn("[redacted]", res.error or "")

    def test_secret_controls_never_leak_to_automation(self) -> None:
        raw = [
            {"ref": "e1", "role": "field", "name": "Username"},
            {"ref": "e2", "role": "field", "name": "2FA verification code"},
            {"ref": "e3", "role": "field", "name": "CVV"},
            {"ref": "e4", "role": "field", "name": "Card Number"},
            {"ref": "e5", "role": "field", "name": "Bank PIN"},
            {"ref": "e6", "role": "button", "name": "Continue"},
        ]
        safe_names = [el["name"] for el in filter_safe_elements(raw)]
        self.assertEqual(safe_names, ["Username", "Continue"])

    def test_performance_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gate = SafetyGate(policy=SafetyPolicy(confirm_send_messages=True), config_path=os.path.join(tmp, "cu.json"))
            t0 = time.perf_counter()
            for _ in range(100):
                classify_user_intent("YouTube la Python tutorial search pannu")
                gate.check("send_message", is_send_message=True)
                redact_text("normal log message without secrets")
            elapsed_ms = (time.perf_counter() - t0) * 1000
            self.assertLess(elapsed_ms, 500.0, f"100 iterations took too long: {elapsed_ms:.1f}ms")

    def test_web_hud_phase4_markers_present(self) -> None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "static", "index.html"), "r", encoding="utf-8") as fh:
            html = fh.read()
        with open(os.path.join(root, "static", "js", "hud.js"), "r", encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('id="cu-state-pill"', html)
        self.assertIn('id="cu-confirm-send-toggle"', html)
        self.assertIn("initComputerUseHud", js)
        self.assertIn("window.setKirahtActionState", js)
        self.assertIn("case 'cu_state':", js)

    def test_core_live_brain_routes_computer_use_intents(self) -> None:
        from unittest.mock import patch
        import core
        from computer_use import ActionResult

        with patch("computer_use.DesktopActions.run_intent") as mock_run:
            mock_run.return_value = ActionResult(action="search_site", status="COMPLETED", verified=True)
            handled, cat, tool, msg = core.check_deterministic_intent("YouTube la Python tutorial search pannu", "Sir")
            self.assertTrue(handled)
            self.assertEqual(cat, "computer_use")
            self.assertEqual(tool, "search_site")
            self.assertIn("Python tutorial", msg)

            mock_run.return_value = ActionResult(
                action="send_message",
                status="NEEDS_CONFIRMATION",
                unconfirmed=True,
                error="Confirmation required before sending a message.",
            )
            handled2, cat2, tool2, msg2 = core.check_deterministic_intent(
                "WhatsApp open pannitu Tharik ku message send pannu: vanakkam",
                "Sir",
            )
            self.assertTrue(handled2)
            self.assertEqual(cat2, "computer_use")
            self.assertEqual(tool2, "send_app_message")
            self.assertIn("confirmation required", msg2.lower())

    def test_whatsapp_multi_match_disambiguation(self) -> None:
        from system_tools import resolve_whatsapp_disambiguation

        # Two partial matches ('Tharik (03/12/2026)' & 'Tharik Owner') -> MUST ask!
        matches = [
            {"name": "Tharik (03/12/2026)", "score": 80, "y": 240, "x": 220, "cy": 260},
            {"name": "Tharik Owner", "score": 80, "y": 340, "x": 220, "cy": 360},
        ]
        status, chosen, names = resolve_whatsapp_disambiguation("tharik", matches)
        self.assertEqual(status, "AMBIGUOUS")
        self.assertIsNone(chosen)
        self.assertEqual(names, ["Tharik (03/12/2026)", "Tharik Owner"])

        # Exact match ('Tharik Owner') -> UNIQUE
        status2, chosen2, _ = resolve_whatsapp_disambiguation("Tharik Owner", matches)
        self.assertEqual(status2, "UNIQUE")
        self.assertEqual(chosen2["name"], "Tharik Owner")

        # Empty list -> NONE
        self.assertEqual(resolve_whatsapp_disambiguation("nobody", []), ("NONE", None, []))


if __name__ == "__main__":
    unittest.main()
