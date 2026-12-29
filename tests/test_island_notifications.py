import gc
import json
import os
import subprocess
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
        code = (
            "from unittest.mock import patch\n"
            "import floating_orb\n"
            "with patch.object(floating_orb.DynamicIslandApp, '_start_ipc_server', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_hotkey_listener', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_island_monitor', return_value=None):\n"
            "    app = floating_orb.DynamicIslandApp(start_expanded=False)\n"
            "    ev = {'id': 99, 'kind': 'notification', 'app': 'WhatsApp', 'sender': 'Sanju', 'message': 'Where are you?', 'icon': '💬', 'color': '#22c55e', 'can_reply': True}\n"
            "    app.show_island_event(ev)\n"
            "    assert app.island_mode == 'peek'\n"
            "    app._expand_active_event_context()\n"
            "    assert app.island_mode == 'context'\n"
            "    assert 'Where are you?' in app.ctx_msg_text.get('1.0', 'end')\n"
            "    app.dismiss_island_event()\n"
            "    assert app.island_mode == 'idle'\n"
            "    app.shutdown()\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=WORKSPACE, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)

    def test_fluid_cloud_media_timer_and_swipe_to_normal(self):
        code = (
            "from unittest.mock import patch\n"
            "import floating_orb\n"
            "with patch.object(floating_orb.DynamicIslandApp, '_start_ipc_server', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_hotkey_listener', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_island_monitor', return_value=None):\n"
            "    app = floating_orb.DynamicIslandApp(start_expanded=False)\n"
            "    app.show_fluid_cloud()\n"
            "    assert app.island_mode == 'fluid'\n"
            "    app.collapse_to_idle()\n"
            "    assert app.island_mode == 'idle'\n"
            "    app.start_fluid_timer(125, 'Focus')\n"
            "    assert app.island_mode == 'fluid'\n"
            "    assert '02:0' in app.fluid_text_lbl.cget('text')\n"
            "    app.stop_fluid_timer()\n"
            "    assert app.island_mode == 'idle'\n"
            "    app.shutdown()\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=WORKSPACE, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)

    def test_link_safety_guard_and_allowed_apps_config(self):
        # Suspicious URLs flagged cleanly
        self.assertIsNotNone(island_notifications.check_url_safety("Win now: http://bit.ly/free-gift"))
        self.assertIsNotNone(island_notifications.check_url_safety("Login at http://192.168.1.99/login-secure"))
        self.assertIsNotNone(island_notifications.check_url_safety("Check https://xn--pple-43d.com"))
        # Normal URLs pass cleanly
        self.assertIsNone(island_notifications.check_url_safety("See https://github.com/python/cpython"))
        self.assertIsNone(island_notifications.check_url_safety("Meet you at 5pm!"))

        with tempfile.TemporaryDirectory() as td:
            cfg = os.path.join(td, "island_config.json")
            saved = island_notifications.save_allowed_apps(["WhatsApp", "telegram"], config_path=cfg)
            self.assertEqual(saved, ["whatsapp", "telegram"])
            self.assertEqual(island_notifications.load_allowed_apps(config_path=cfg), ["whatsapp", "telegram"])

            from fastapi.testclient import TestClient
            import web_server
            client = TestClient(web_server.app)
            with patch.object(island_notifications, "ISLAND_CONFIG_FILE", cfg):
                r_post = client.post("/api/island/apps", json={"allowed_apps": ["whatsapp", "instagram"]}).json()
                self.assertEqual(r_post["status"], "success")
                r_get = client.get("/api/island/apps").json()
                self.assertEqual(r_get["allowed_apps"], ["whatsapp", "instagram"])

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
