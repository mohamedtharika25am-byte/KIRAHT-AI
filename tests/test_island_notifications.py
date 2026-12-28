import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE not in sys.path:
    sys.path.insert(0, WORKSPACE)

import island_notifications
import floating_orb


class TestIslandNotifications(unittest.TestCase):
    def test_selective_app_filter_and_dedup(self):
        raw = [
            {"id": 1, "app": "WhatsApp", "sender": "Sanju", "message": "Hi bro!"},
            {"id": 2, "app": "Instagram", "sender": "insta_user", "message": "Liked your reel"},
            {"id": 3, "app": "Windows Defender", "sender": "Scan", "message": "No threats"},
        ]
        seen = set()
        fresh = island_notifications.filter_allowed_notifications(raw, seen_ids=seen)
        self.assertEqual(len(fresh), 2)
        self.assertTrue(fresh[0]["can_reply"])
        self.assertFalse(fresh[1]["can_reply"])
        self.assertEqual(fresh[0]["app"], "WhatsApp")
        self.assertEqual(fresh[1]["app"], "Instagram")

        # Duplicate poll must return empty
        again = island_notifications.filter_allowed_notifications(raw, seen_ids=seen)
        self.assertEqual(again, [])

    def test_health_alert_tracker_and_cooldown(self):
        tracker = island_notifications.IslandAlertTracker(cooldown_sec=180.0)
        a_temp = tracker.evaluate({"ram_pct": 50.0, "cpu_pct": 40.0, "temp_c": 86.0}, now_ts=1000.0)
        self.assertIsNotNone(a_temp)
        self.assertEqual(a_temp["app"], "Thermal")

        # Suppressed within cooldown
        self.assertIsNone(tracker.evaluate({"ram_pct": 50.0, "cpu_pct": 40.0, "temp_c": 88.0}, now_ts=1050.0))

        # High RAM alert triggers independently
        a_ram = tracker.evaluate({"ram_pct": 94.0, "cpu_pct": 30.0, "temp_c": None}, now_ts=1050.0)
        self.assertIsNotNone(a_ram)
        self.assertEqual(a_ram["app"], "Memory")

        # Normal reading triggers nothing
        self.assertIsNone(tracker.evaluate({"ram_pct": 45.0, "cpu_pct": 20.0, "temp_c": 52.0}, now_ts=1200.0))

    def test_due_reminder_detection(self):
        hhmm = time.strftime("%H:%M")
        with tempfile.TemporaryDirectory() as td:
            rfile = os.path.join(td, "reminders.json")
            with open(rfile, "w", encoding="utf-8") as f:
                json.dump({
                    "prayer_times": {},
                    "alarms": [{"id": "a1", "label": "Study", "time": hhmm, "enabled": True}],
                    "custom_reminders": [],
                }, f)
            seen = set()
            ev = island_notifications.check_due_island_reminder(seen, path=rfile)
            self.assertIsNotNone(ev)
            self.assertEqual(ev["sender"], "Study")
            self.assertIsNone(island_notifications.check_due_island_reminder(seen, path=rfile))

    def test_island_peek_context_and_dismiss_flow(self):
        with patch.object(floating_orb.DynamicIslandApp, "_start_ipc_server", return_value=None), \
             patch.object(floating_orb.DynamicIslandApp, "_start_hotkey_listener", return_value=None), \
             patch.object(floating_orb.DynamicIslandApp, "_start_island_monitor", return_value=None):
            app = floating_orb.DynamicIslandApp(start_expanded=False)
            ev = {
                "id": 99,
                "kind": "notification",
                "app": "WhatsApp",
                "sender": "Sanju",
                "message": "Where are you?",
                "icon": "💬",
                "color": "#22c55e",
                "can_reply": True,
            }
            app.show_island_event(ev)
            self.assertEqual(app.island_mode, "peek")
            app._expand_active_event_context()
            self.assertEqual(app.island_mode, "context")
            self.assertIn("Where are you?", app.ctx_msg_text.get("1.0", "end"))
            app.dismiss_island_event()
            self.assertEqual(app.island_mode, "idle")
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
