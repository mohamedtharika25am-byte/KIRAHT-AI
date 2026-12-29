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

    def test_fluid_cloud_media_timer_and_swipe_to_normal(self):
        with patch.object(floating_orb.DynamicIslandApp, "_start_ipc_server", return_value=None), \
             patch.object(floating_orb.DynamicIslandApp, "_start_hotkey_listener", return_value=None), \
             patch.object(floating_orb.DynamicIslandApp, "_start_island_monitor", return_value=None):
            app = floating_orb.DynamicIslandApp(start_expanded=False)
            app.show_fluid_cloud()
            self.assertEqual(app.island_mode, "fluid")
            app.collapse_to_idle()
            self.assertEqual(app.island_mode, "idle")

            app.start_fluid_timer(125, "Focus")
            self.assertEqual(app.island_mode, "fluid")
            self.assertIn("02:0", app.fluid_text_lbl.cget("text"))
            app.stop_fluid_timer()
            self.assertEqual(app.island_mode, "idle")
            app.shutdown()

    def test_ai_mind_space_remember_recall_forget(self):
        import mind_space
        with tempfile.TemporaryDirectory() as td:
            mfile = os.path.join(td, "memory.json")
            with open(mfile, "w", encoding="utf-8") as f:
                json.dump({"user_name": "Test"}, f)

            ok1, cat1, _, msg1 = mind_space.handle_mind_space_intent("remember that my viva is on May 12", path=mfile)
            self.assertTrue(ok1)
            self.assertEqual(cat1, "mind_space")
            self.assertIn("Event", msg1)

            ok2, _, _, msg2 = mind_space.handle_mind_space_intent("remember my bike number is TN 38 AB 1234", path=mfile)
            self.assertTrue(ok2)
            self.assertIn("Fact", msg2)

            ok_l, _, _, msg_l = mind_space.handle_mind_space_intent("what do you remember", path=mfile)
            self.assertTrue(ok_l)
            self.assertIn("viva", msg_l)
            self.assertIn("TN 38 AB 1234", msg_l)

            with open(mfile, encoding="utf-8") as rf:
                mem = json.load(rf)
            prompt_block = mind_space.format_mind_space_for_prompt(mem)
            self.assertIn("AI Mind Space", prompt_block)

            ok_f, _, _, msg_f = mind_space.handle_mind_space_intent("forget bike", path=mfile)
            self.assertTrue(ok_f)
            self.assertIn("Removed", msg_f)

            # REST API CRUD check using isolated temp file
            from fastapi.testclient import TestClient
            import web_server
            client = TestClient(web_server.app)
            with patch.object(mind_space, "MEMORY_FILE", mfile):
                r_post = client.post("/api/mindspace", json={"text": "Favorite IDE is VS Code"}).json()
                self.assertEqual(r_post["status"], "success")
                r_get = client.get("/api/mindspace").json()
                self.assertEqual(len(r_get["facts"]), 1)
                fid = r_get["facts"][0]["id"]
                r_del = client.delete(f"/api/mindspace/{fid}").json()
                self.assertEqual(r_del["status"], "success")
                self.assertEqual(r_del["facts"], [])


if __name__ == "__main__":
    unittest.main()
