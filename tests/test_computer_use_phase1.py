"""Phase 1 tests for KIRAHT AI computer_use core package & API compatibility."""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from computer_use import (
    ActionExecutor,
    AssistantState,
    KillSwitch,
    OUR_TAG,
    SafetyGate,
    SafetyPolicy,
    StateBus,
    UserInputMonitor,
    load_safety_policy,
    normalize_absolute,
    redact_text,
    redact_value,
    save_safety_policy,
)
import web_server


class TestKillSwitch(unittest.TestCase):
    def test_double_escape_triggers_and_resets(self) -> None:
        ks = KillSwitch(window_s=1.0)
        self.assertFalse(ks.on_escape(10.0))
        self.assertFalse(ks.stopped)
        self.assertTrue(ks.on_escape(10.5))
        self.assertTrue(ks.stopped)
        self.assertEqual(ks.reason, "Esc pressed twice")
        ks.reset()
        self.assertFalse(ks.stopped)
        self.assertIsNone(ks.reason)

    def test_slow_escape_does_not_trigger(self) -> None:
        ks = KillSwitch(window_s=1.0)
        self.assertFalse(ks.on_escape(1.0))
        self.assertFalse(ks.on_escape(2.5))
        self.assertFalse(ks.stopped)


class TestRedact(unittest.TestCase):
    def test_redacts_api_keys_and_urls(self) -> None:
        sample = "Authorization: Bearer abc123SECRETtoken http://alice:pw99@example.com/x?key=mysecret123 AIzaSyFakeKeyValue1234567890123456"
        out = redact_text(sample)
        self.assertNotIn("abc123SECRETtoken", out)
        self.assertNotIn("pw99", out)
        self.assertNotIn("mysecret123", out)
        self.assertNotIn("AIzaSyFakeKeyValue1234567890123456", out)
        self.assertIn("[redacted]", out)

    def test_redact_value_preserves_structure(self) -> None:
        payload = {"msg": "Bearer supersecrettoken99", "count": 2, "items": ["ok", "sk-1234567890abcdef"]}
        out = redact_value(payload)
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["items"][0], "ok")
        self.assertIn("[redacted]", out["msg"])
        self.assertIn("[redacted]", out["items"][1])


class TestSafetyGate(unittest.TestCase):
    def test_only_send_message_requires_confirmation_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "cu.json")
            gate = SafetyGate(config_path=cfg)
            self.assertEqual(gate.check("open_app", text="chrome")[0], "allow")
            self.assertEqual(gate.check("click", target_label="Search")[0], "allow")
            self.assertEqual(gate.check("delete_file", text="notes.txt")[0], "allow")
            self.assertEqual(gate.check("send_message", is_send_message=True)[0], "confirm")
            self.assertEqual(gate.check("whatsapp_send")[0], "confirm")
            self.assertEqual(gate.check("click", target_label="Send")[0], "confirm")

            gate.set_confirm_send_messages(False)
            self.assertEqual(gate.check("send_message", is_send_message=True)[0], "allow")
            self.assertEqual(load_safety_policy(cfg).confirm_send_messages, False)

    def test_blocks_destructive_shell_pattern(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gate = SafetyGate(config_path=os.path.join(tmp, "cu.json"))
            decision, _ = gate.check("shell", text="rm -rf /")
            self.assertEqual(decision, "deny")


class TestWinHelpersAndMonitor(unittest.TestCase):
    def test_normalize_absolute(self) -> None:
        self.assertEqual(normalize_absolute(0, 0, 0, 0, 1920, 1080), (0, 0))
        self.assertEqual(normalize_absolute(1919, 1079, 0, 0, 1920, 1080), (65535, 65535))
        self.assertEqual(OUR_TAG, 0x05C7D1FE)

    def test_user_input_monitor_ignores_tagged_events(self) -> None:
        ks = KillSwitch(window_s=1.0)
        mon = UserInputMonitor(killswitch=ks)
        mon.handle("key_down", 0x1B, tagged=True)
        mon.handle("key_down", 0x1B, tagged=True)
        self.assertEqual(mon.user_events, 0)
        self.assertFalse(ks.stopped)

        mon.handle("key_down", 0x1B, tagged=False)
        mon.handle("key_down", 0x1B, tagged=False)
        self.assertEqual(mon.user_events, 2)
        self.assertTrue(ks.stopped)


class TestActionExecutorAndStateBus(unittest.TestCase):
    def test_executor_state_transitions_and_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bus = StateBus()
            seen: list[str] = []
            bus.subscribe(lambda snap: seen.append(snap.state))
            gate = SafetyGate(policy=SafetyPolicy(confirm_send_messages=True), config_path=os.path.join(tmp, "cu.json"))
            ks = KillSwitch()
            ex = ActionExecutor(killswitch=ks, safety_gate=gate, bus=bus)

            # Needs confirmation for send_message
            r1 = ex.execute("whatsapp_send", lambda: {"sent": True})
            self.assertEqual(r1.status, "NEEDS_CONFIRMATION")

            # Confirmed succeeds and verifies
            r2 = ex.execute("whatsapp_send", lambda: {"sent": True}, verify=lambda out: bool(out["sent"]), confirmed=True)
            self.assertEqual(r2.status, "COMPLETED")
            self.assertTrue(r2.verified)
            self.assertIn(AssistantState.ACTING.value, seen)
            self.assertIn(AssistantState.VERIFYING.value, seen)
            self.assertIn(AssistantState.COMPLETED.value, seen)

            # Failed verification reports FAILED honestly
            r3 = ex.execute("open_youtube", lambda: {"opened": False}, verify=lambda out: bool(out["opened"]))
            self.assertEqual(r3.status, "FAILED")
            self.assertFalse(r3.verified)

            # Kill switch stops immediately
            ks.trigger("test stop")
            r4 = ex.execute("click", lambda: True)
            self.assertEqual(r4.status, "STOPPED")


class TestWebComputerUseConfigAPI(unittest.TestCase):
    def test_config_get_and_post_roundtrip(self) -> None:
        client = TestClient(web_server.app)
        original = client.get("/api/computer-use/config")
        self.assertEqual(original.status_code, 200)
        orig_data = original.json()
        self.assertEqual(orig_data["status"], "success")
        self.assertIn("rust_backend_available", orig_data)
        self.assertIn("state", orig_data)

        prev_val = orig_data["confirm_send_messages"]
        try:
            res = client.post("/api/computer-use/config", json={"confirm_send_messages": False})
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["confirm_send_messages"])
            bad = client.post("/api/computer-use/config", json={"confirm_send_messages": "yes"})
            self.assertEqual(bad.json()["status"], "error")
        finally:
            save_safety_policy(SafetyPolicy(confirm_send_messages=prev_val))


if __name__ == "__main__":
    unittest.main()
