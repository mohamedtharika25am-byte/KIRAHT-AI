import os
import sys
import tempfile
import unittest
from unittest.mock import patch

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE not in sys.path:
    sys.path.insert(0, WORKSPACE)

from fastapi.testclient import TestClient
import core
import system_tools
import web_server


class TestPhase1Features(unittest.TestCase):
    def test_notes_rest_api_crud(self):
        client = TestClient(web_server.app)
        with tempfile.TemporaryDirectory() as td:
            temp_notes = os.path.join(td, "notes.json")
            with patch.object(system_tools, "NOTES_FILE", temp_notes):
                r_post = client.post("/api/notes", json={"title": "Lab Task", "content": "Finish OS lab record"})
                self.assertEqual(r_post.status_code, 200)
                body = r_post.json()
                self.assertEqual(body["status"], "success")
                note_id = body["note"]["id"]

                r_get = client.get("/api/notes").json()
                self.assertEqual(len(r_get["notes"]), 1)

                r_del = client.delete(f"/api/notes/{note_id}").json()
                self.assertEqual(r_del["status"], "success")
                self.assertEqual(r_del["notes"], [])

    def test_models_endpoint_and_engine_switch(self):
        client = TestClient(web_server.app)
        old_eng = os.environ.get("KIRAHT_ENGINE")
        old_mdl = os.environ.get("AI_MODEL")
        try:
            with patch("core.ensure_ollama_running", return_value=True):
                r_models = client.get("/api/models")
                self.assertEqual(r_models.status_code, 200)
                mdata = r_models.json()
                self.assertIn("ollama_models", mdata)
                self.assertIn("gemini_models", mdata)

                r_sw = client.post("/api/engine", json={"engine": "ollama", "model": "qwen2.5:3b"})
                self.assertEqual(r_sw.status_code, 200)
                self.assertEqual(r_sw.json()["data"]["engine"], "ollama")
                self.assertEqual(os.environ.get("KIRAHT_ENGINE"), "ollama")

                # Switching to ollama with a stale Gemini model name must never corrupt active_model
                r_guard = client.post("/api/engine", json={"engine": "ollama", "model": "gemini-3.1-flash-lite"})
                self.assertEqual(r_guard.status_code, 200)
                self.assertFalse(r_guard.json()["data"]["active_model"].startswith("gemini"))
                self.assertFalse(os.environ.get("AI_MODEL", "qwen2.5:3b").startswith("gemini"))

                handled, _, _, msg = core.check_deterministic_intent("/engine auto")
                self.assertTrue(handled)
                self.assertIn("AUTO", msg.upper())
        finally:
            if old_eng is None:
                os.environ.pop("KIRAHT_ENGINE", None)
            else:
                os.environ["KIRAHT_ENGINE"] = old_eng
            if old_mdl is None:
                os.environ.pop("AI_MODEL", None)
            else:
                os.environ["AI_MODEL"] = old_mdl

    def test_resource_guardian_threshold_and_cooldown(self):
        guardian = core.SystemResourceGuardian(threshold=90.0, consecutive_required=3, cooldown_seconds=600.0)
        with patch("core._get_top_resource_processes", return_value=[{"pid": 123, "name": "python.exe", "ram_mb": 420.0, "cpu_percent": 95.0}]):
            # 1st and 2nd spikes must not fire yet
            self.assertIsNone(guardian.evaluate_reading(95.0, 50.0, now_ts=1000.0))
            self.assertIsNone(guardian.evaluate_reading(92.0, 50.0, now_ts=1005.0))
            # Drop resets streak
            self.assertIsNone(guardian.evaluate_reading(40.0, 50.0, now_ts=1010.0))
            # 3 consecutive spikes fire alert
            self.assertIsNone(guardian.evaluate_reading(91.0, 50.0, now_ts=1015.0))
            self.assertIsNone(guardian.evaluate_reading(93.0, 50.0, now_ts=1020.0))
            alert = guardian.evaluate_reading(96.0, 50.0, now_ts=1025.0)
            self.assertIsNotNone(alert)
            self.assertEqual(alert["metric"], "CPU")
            self.assertEqual(len(alert["top_processes"]), 1)

            # Cooldown suppresses within 10 minutes
            self.assertIsNone(guardian.evaluate_reading(98.0, 50.0, now_ts=1030.0))
            # After 10 minutes, alert fires again
            alert2 = guardian.evaluate_reading(97.0, 50.0, now_ts=1700.0)
            self.assertIsNotNone(alert2)

    def test_floating_orb_helpers_and_api_endpoint(self):
        import floating_orb
        import global_hotkeys

        # Clamping and popup placement keep orb & bar within screen bounds
        x, y = floating_orb.clamp_orb_position(2500, -30, 1920, 1080, 204, 54)
        self.assertEqual((x, y), (1716, 0))
        px, py = floating_orb.compute_popup_position(1716, 900, 204, 54, 460, 140, 1920, 1080)
        self.assertGreaterEqual(px, 10)
        self.assertLessEqual(px + 460, 1920)
        self.assertLessEqual(py + 140, 1080)

        # Global Alt+Space hotkey registration constants exist
        self.assertEqual(global_hotkeys.VK_SPACE, 0x20)
        self.assertTrue(hasattr(global_hotkeys, "HK_ORB_ALT_SPACE"))

        # Verify FloatingOrbApp Tkinter widget construction succeeds cleanly (catches TclError)
        with patch.object(floating_orb.FloatingOrbApp, "_start_ipc_server", return_value=None), \
             patch.object(floating_orb.FloatingOrbApp, "_start_hotkey_listener", return_value=None), \
             patch.object(floating_orb.FloatingOrbApp, "_sync_model_status_async", return_value=None):
            orb = floating_orb.FloatingOrbApp(start_expanded=False)
            orb.set_state("vision")
            orb.shutdown()

        # /api/orb/ask integrates cleanly with core stream
        client = TestClient(web_server.app)

        async def _fake_stream(_prompt):
            yield {"type": "chunk", "text": "Orb operational, Sir."}
            yield {"type": "done", "full_text": "Orb operational, Sir.", "meta": {"engine": "test"}}

        with patch.object(web_server, "process_user_message_stream", _fake_stream):
            resp = client.post("/api/orb/ask", json={"message": "status"})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "success")
            self.assertEqual(data["reply"], "Orb operational, Sir.")

    def test_freefall_screen_vision_and_desktop_actions(self):
        with tempfile.TemporaryDirectory() as td:
            shot = os.path.join(td, "vision_test.png")
            with open(shot, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")

            fake_resp = type("Resp", (), {
                "text": '{"action":"click","x_norm":500,"y_norm":500,"label":"Submit","reply":"Clicking Submit button."}'
            })()

            class _FakeModels:
                def generate_content(self, **_kw):
                    return fake_resp

            fake_client = type("Client", (), {"models": _FakeModels()})()
            clicks = []

            with patch("system_tools.take_silent_screenshot", return_value=shot), \
                 patch("system_tools.get_active_window_info", return_value={"hwnd": 1, "title": "Chrome", "screen_w": 1920, "screen_h": 1080}), \
                 patch("system_tools.click_screen_coords", side_effect=lambda x, y, **kw: (clicks.append((x, y)), (True, f"Clicked ({x}, {y})"))[1]), \
                 patch("core.get_gemini_client", return_value=(fake_client, "gemini-3.1-flash-lite")), \
                 patch("core.is_online", return_value=True):
                res = core.analyze_screen_with_vision("click Submit button", execute_action=True)
                self.assertEqual(res["status"], "success")
                self.assertEqual(res["coords"], [960, 540])
                self.assertEqual(clicks, [(960, 540)])

                client = TestClient(web_server.app)
                r_vis = client.post("/api/vision/screen", json={"prompt": "What is on screen?"})
                self.assertEqual(r_vis.status_code, 200)
                self.assertEqual(r_vis.json()["status"], "success")


if __name__ == "__main__":
    unittest.main()
