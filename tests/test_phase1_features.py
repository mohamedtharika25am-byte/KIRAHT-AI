import gc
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

        # Clamping and top-center popup placement keep slim VoiceOS pill within screen bounds
        x, y = floating_orb.clamp_orb_position(2500, -30, 1920, 1200, 280, 46)
        self.assertEqual((x, y), (1640, 0))
        px, py = floating_orb.compute_popup_position(820, 8, 280, 46, 540, 58, 1920, 1200)
        self.assertGreaterEqual(px, 12)
        self.assertLessEqual(px + 540, 1920)
        self.assertLessEqual(py + 58, 1200)

        # Hardware Mic Auto-Selector skips Virtual Mic (AudioRelay) and picks Realtek Array
        fake_devs = [
            {"index": 0, "name": "Microsoft Sound Mapper - Input", "maxInputChannels": 2},
            {"index": 1, "name": "Virtual Mic (Virtual Mic for AudioRelay)", "maxInputChannels": 2},
            {"index": 2, "name": "Microphone Array (Realtek(R) Audio)", "maxInputChannels": 2},
        ]
        self.assertEqual(floating_orb.select_best_pyaudio_input_index(fake_devs), 2)

        # Global Alt+Space hotkey registration constants exist
        self.assertEqual(global_hotkeys.VK_SPACE, 0x20)
        self.assertTrue(hasattr(global_hotkeys, "HK_ORB_ALT_SPACE"))

        # Verify slim DPI-aware DynamicIslandApp builds, morphs & debounces in an isolated Tk process
        import subprocess
        tk_code = (
            "from unittest.mock import patch\n"
            "import floating_orb\n"
            "with patch.object(floating_orb.DynamicIslandApp, '_start_ipc_server', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_hotkey_listener', return_value=None), "
            "patch.object(floating_orb.DynamicIslandApp, '_start_island_monitor', return_value=None):\n"
            "    island = floating_orb.DynamicIslandApp(start_expanded=False)\n"
            "    assert island.IDLE_WIDTH == 160\n"
            "    assert island.IDLE_HEIGHT == 42\n"
            "    assert island.BAR_WIDTH == 540\n"
            "    assert island.idle_sub_id is None\n"
            "    assert not hasattr(island, 'screen_btn')\n"
            "    assert island.request_toggle()\n"
            "    assert island.is_expanded\n"
            "    assert not island.request_toggle()\n"
            "    assert island.is_expanded\n"
            "    island._show_reply_tray('Ready.', query='test question')\n"
            "    rendered = island.reply_text_widget.get('1.0', 'end')\n"
            "    assert 'You: test question' in rendered and 'Ready.' in rendered\n"
            "    island.set_expanded(False)\n"
            "    island.shutdown()\n"
        )
        res = subprocess.run([sys.executable, "-c", tk_code], cwd=WORKSPACE, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)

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

    def test_qr_question_guard_and_recent_file_open(self):
        import tools
        # Question about past QR generation must NOT generate a fake QR code for "file"
        ok, _ = tools.generate_qr_code("the last did you created the qr file")
        self.assertFalse(ok)

        # Explicit "open the file" resolves most recently generated QR/file from chat_history.json
        with tempfile.TemporaryDirectory() as td:
            gen_dir = os.path.join(td, "static", "generated")
            os.makedirs(gen_dir, exist_ok=True)
            qr_file = os.path.join(gen_dir, "qr_123456.png")
            with open(qr_file, "wb") as f:
                f.write(b"\x89PNG")
            chat_path = os.path.join(td, "chat_history.json")
            with open(chat_path, "w", encoding="utf-8") as f:
                json.dump([{"role": "assistant", "content": "Saved to: /static/generated/qr_123456.png"}], f)

            opened = []
            with patch.object(tools, "WORKSPACE_DIR", td), \
                 patch.object(tools, "open_system_item", side_effect=lambda p, call_me="Sir": (opened.append(p), f"Opened {p}")[1]):
                handled, msg = tools.execute_system_command("open the file")
                self.assertTrue(handled)
                self.assertEqual(opened, [qr_file])
                self.assertIn("qr_123456.png", msg)

                # When multiple different files exist in recent discussion, suggest options & open on confirmation ('2')
                notes_file = os.path.join(td, "meeting_notes.txt")
                code_file = os.path.join(td, "script.py")
                with open(notes_file, "w", encoding="utf-8") as f:
                    f.write("notes")
                with open(code_file, "w", encoding="utf-8") as f:
                    f.write("print(1)")
                with open(chat_path, "w", encoding="utf-8") as f:
                    json.dump([
                        {"role": "assistant", "content": "I updated script.py for you."},
                        {"role": "assistant", "content": "Saved notes in meeting_notes.txt."},
                    ], f)

                opened.clear()
                handled_q, _, _, suggest_msg = core.check_deterministic_intent("open the file")
                self.assertTrue(handled_q)
                self.assertIn("did you mean", suggest_msg.lower())
                self.assertIn("meeting_notes.txt", suggest_msg)
                self.assertIn("script.py", suggest_msg)
                self.assertEqual(opened, [])

                handled_pick, _, _, pick_msg = core.check_deterministic_intent("2")
                self.assertTrue(handled_pick)
                self.assertEqual(opened, [code_file])
                self.assertIn("script.py", pick_msg)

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

            import screen_brain
            fake_frame = screen_brain.ScreenFrame(time.time(), 1, "Chrome", 1920, 1080, b"\x89PNG", '[e1] button "Submit" @(960,540)', [{"ref": "e1", "x": 960, "y": 540}])
            with patch("screen_brain.capture_current_frame", return_value=fake_frame), \
                 patch("screen_brain.save_frame_preview", return_value=shot), \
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

    def test_keo_mcp_client_and_routing(self):
        import keo_tools

        mock_rpc_result = {
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "total": 1,
                    "results": [{
                        "id": "systematic-debugging",
                        "title": "systematic-debugging",
                        "shelf": "ai-skills",
                        "creator": "Jesse Vincent",
                        "description": "Root cause investigation",
                        "page": "https://keolibrary.store/library/systematic-debugging",
                    }]
                })
            }]
        }
        with patch.object(keo_tools, "_keo_mcp_rpc", return_value=(True, mock_rpc_result)):
            handled, cat, tool_name, reply = core.check_deterministic_intent("/keo systematic debugging")
            self.assertTrue(handled)
            self.assertEqual(cat, "keo_mcp")
            self.assertEqual(tool_name, "search_keo_library")
            self.assertIn("systematic-debugging", reply)
            self.assertIn("Jesse Vincent", reply)

    def test_circle_to_search_crop_and_vision_api(self):
        import base64
        import circle_search

        pts = [(200, 150), (320, 280), (210, 270)]
        x1, y1, x2, y2 = circle_search.compute_circle_crop_box(pts, 1920, 1200, pad=20)
        self.assertEqual((x1, y1, x2, y2), (180, 130, 340, 300))

        # Web search guard never sends error strings to Google Search
        err_msg = "Sir, Circle-to-Search Vision requires online Gemini access."
        self.assertTrue(circle_search.is_error_reply(err_msg))
        self.assertEqual(circle_search.build_web_search_query("", err_msg), "")
        self.assertEqual(circle_search.build_web_search_query("Albert Einstein", err_msg), "Albert Einstein")
        self.assertEqual(circle_search.build_web_search_query("", "Ada Lovelace"), "Ada Lovelace")

        # Assistant preamble stripping ("Sir, the verbatim text is: ans" -> "ans")
        self.assertEqual(circle_search.strip_assistant_preamble("Sir, the verbatim text is: ans"), "ans")
        self.assertEqual(
            circle_search.build_web_search_query(
                "Extract and transcribe ONLY the exact verbatim text inside the cropped image.",
                "Sir, the verbatim text is: ans",
            ),
            "ans",
        )
        # Photo vs Text intent detection for Google Lens vs Google Search in Chrome
        self.assertTrue(circle_search.is_photo_search_intent("who is this?", "This photo shows a portrait."))
        self.assertFalse(circle_search.is_photo_search_intent("ocr text", "Sir, the verbatim text is: ans"))

        # Save cropped PNG helper writes valid PNG file
        with tempfile.TemporaryDirectory() as td:
            saved_p = circle_search.save_crop_png_to_file(b"\x89PNG\r\n\x1a\n", dest_dir=td)
            self.assertTrue(os.path.exists(saved_p))
            with open(saved_p, "rb") as rf:
                self.assertEqual(rf.read(), b"\x89PNG\r\n\x1a\n")

        fake_resp = type("Resp", (), {"text": "This photo shows Ada Lovelace."})()
        fake_client = type("Client", (), {"models": type("M", (), {"generate_content": staticmethod(lambda **_kw: fake_resp)})()})()

        client = TestClient(web_server.app)
        with patch("core.get_gemini_client", return_value=(fake_client, "gemini-3.5-flash-lite")), \
             patch("core.is_online", return_value=True):
            r = client.post("/api/vision/circle", json={
                "crop_b64": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii"),
                "context_b64": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii"),
                "prompt": "Who is in this photo?"
            })
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["status"], "success")
            self.assertIn("Ada Lovelace", r.json()["reply"])


if __name__ == "__main__":
    unittest.main()
